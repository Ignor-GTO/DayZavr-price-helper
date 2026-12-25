"""Экспорт всего мира DayZ для 3D-просмотрщика (3d.html): библиотека моделей с ближним и дальним LOD,
текстуры, объекты по чанкам, рельеф (DEM) и спутник по чанкам.

py -3 export_3d.py [карта]          — по умолчанию chernarus; повторный запуск дописывает только новое
Результат: map/data/3d/<карта>/ (world.json, models.json, textures.json, models/, chunks/, sat/, dem.bin)
"""
import json
import os
import struct
import sys
import tempfile
import time
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from build_map import GAME, MAPS, Geo, Source, wrp_name
from dzfiles import Pbo, lzo1x_decompress, read_paa
from objects import model_index, read_world
from sprites import export_meshes, paa_avg, proc_color

ROOT = Path(__file__).resolve().parent.parent / "data" / "3d"
CHUNK = 240                 # метров в чанке (кратно шагу рельефа 7.5 м)
SAT_PX = 256                # пикселей спутника на чанк
MID_FACES = 1500            # потолок треугольников среднего LOD
FAR_FACES = 600             # потолок треугольников дальнего LOD
MAX_TEX = 512
BATCH = 120                 # моделей на один запуск p3dmesh
SKIP = ("clutter", "grass_", "proxy")
# запись объекта в чанке (28 байт): модель u16, x и z i16 (×128 от центра чанка), y f32, поворот 3×3 i16 (×4096)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def kind_of(name):
    if "\\plants\\tree\\" in name or "\\plants_bliss\\tree\\" in name:
        return "tree"
    if "\\plants\\bush\\" in name or "\\plants_bliss\\bush\\" in name:
        return "bush"
    if "\\roads\\decals\\" in name:
        return "decal"
    if "\\roads\\" in name and not any(s in name for s in ("\\bridges\\", "\\tunnels\\", "stairs")):
        return "road"
    if "\\water\\" in name:
        return "water"
    return "other"


# ---------------- рельеф ----------------

def read_dem(wrp):
    """Сетка высот 2048×2048 (float32) из OPRW: LZO1X-поток после блоков Geo, Sound, Peaks и RvmatIdx."""
    def skip_ab(data, pos):
        flag = data[pos]
        pos += 1
        if flag == 0:
            return pos + 4

        def rec(p):
            mask = struct.unpack_from("<H", data, p)[0]
            p += 2
            for b in range(16):
                p = rec(p) if (mask >> b) & 1 else p + 4
            return p
        return rec(pos)

    pos = skip_ab(wrp, skip_ab(wrp, 37))
    pos += 4 + struct.unpack_from("<I", wrp, pos)[0] * 12
    pos = skip_ab(wrp, pos)
    end = wrp.find(b".rvmat", pos)
    cur = pos
    while True:
        i = wrp.find(b"\x11\x00\x00", cur, end)
        if i < 0:
            break
        try:
            out = lzo1x_decompress(wrp[i + 3:end], 2048 * 2048 * 4)
            if len(out) == 2048 * 2048 * 4:
                return np.frombuffer(out, dtype="<f4").reshape(2048, 2048)
        except Exception:
            pass
        cur = i + 1
    raise ValueError("не удалось распаковать сетку высот из WRP")


# ---------------- текстуры (параллельно) ----------------

_paa = None


def _tex_init():
    global _paa
    _paa = model_index(GAME, ".paa")


def _tex_job(args):
    path, out_file = args
    ref = _paa.get(path)
    if not ref:
        return path, None
    data = ref[0].read(ref[1])
    img = None
    for lvl in (0, 1, 2, 3):
        try:
            im = read_paa(data, lvl)
        except Exception:
            continue
        img = im
        if im.width <= MAX_TEX and im.height <= MAX_TEX:
            break
    if img is None:
        c = paa_avg(data)
        return path, {"c": list(c)} if c else None
    img = img.convert("RGBA")
    if img.width > MAX_TEX or img.height > MAX_TEX:
        img = img.resize((min(img.width, MAX_TEX), min(img.height, MAX_TEX)), Image.LANCZOS)
    img.save(out_file, "WEBP", quality=85, method=4)
    return path, {"f": Path(out_file).name}


# ---------------- модели ----------------

def pack_lod(mesh, name, buf, need_tex):
    """Меш одного LOD → описание (смещения в общем буфере модели) + список нужных текстур."""
    pos = np.asarray(mesh["pos"], dtype="<f4").reshape(-1, 3).copy()
    uv = np.asarray(mesh["uv"], dtype="<f4").reshape(-1, 2).copy()
    tri = np.asarray(mesh["tri"], dtype="<u4").reshape(-1, 3).copy()
    if not len(pos) or not len(tri):
        return None
    uv1 = np.asarray(mesh.get("uv1") or [], dtype="<f4").reshape(-1, 2).copy()
    if len(uv1) != len(uv):
        uv1 = uv.copy()
    if len(uv) != len(pos):
        uv = np.zeros((len(pos), 2), "<f4")
        uv1 = uv
    # DayZ (x, y, z) → Three.js (x, y, -z) с разворотом обхода; UV как в игре (flipY = false в просмотрщике)
    pos[:, 2] = -pos[:, 2]
    tri = tri[:, [0, 2, 1]].copy()

    def push(a):
        off = sum(len(b) for b in buf)
        buf.append(a.tobytes())
        return [off, a.nbytes]

    out = {"pos": push(pos), "uv": push(uv), "uv1": push(uv1), "idx": push(tri), "sec": []}
    textures, mats = mesh.get("textures") or [], mesh.get("mats") or []
    water = "\\water\\" in name

    def tex(p):
        p = (p or "").lower()
        if p:
            need_tex.add(p)
        return p

    for first, count, ti, mi in mesh["sec"]:
        if count <= 0 or (ti < 0 and mi < 0):
            continue
        sec = {"first": int(first) * 3, "count": int(count) * 3}
        mat = mats[mi] if 0 <= mi < len(mats) else None
        st = mat["stages"] if mat else []
        if water:
            sec["col"] = [42, 102, 142, 215]
        elif mat and mat["shader"] == 103 and len(st) > 4 and st[4][0]:
            mc = st[9][0] if len(st) > 9 and st[9][0] and not st[9][0].startswith("#") else ""
            sec["multi"] = {
                "layers": [{"tex": tex(st[j][0]),
                            "t": [round(st[j][2][0], 4), round(st[j][3][0], 4), round(st[j][4][0], 4),
                                  round(st[j][2][1], 4), round(st[j][3][1], 4), round(st[j][4][1], 4)]}
                           for j in range(4)],
                "mask": tex(st[4][0]),
                "mc": tex(mc) if mc else "",
            }
        else:
            t = textures[ti] if 0 <= ti < len(textures) else next(
                (s[0] for s in st if s[0] and s[0].lower().endswith(("_co.paa", "_ca.paa"))), "")
            tl = (t or "").lower()
            if "fresnel" in tl or tl.endswith(("_nohq.paa", "_smdi.paa", "_as.paa")):
                tl = ""
            sec["tex"] = tex(tl)
            sec["ca"] = tl.endswith("_ca.paa")
        out["sec"].append(sec)
    return out if out["sec"] else None


def build_models(names, idx, out_dir, old):
    """Экспорт моделей (ближний и дальний LOD) в models/<хэш>.bin; old — прошлый models.json по имени."""
    mdir = out_dir / "models"
    mdir.mkdir(exist_ok=True)
    entries, need_tex = {}, set()
    todo = []
    for n in names:
        e = old.get(n)
        if e and len(e["l"]) == 3 and (mdir / e["f"]).exists():
            entries[n] = e
            for lod in e["l"]:
                for s in (lod or {}).get("sec", []):
                    for p in ([s.get("tex")] + ([l["tex"] for l in s["multi"]["layers"]] + [s["multi"]["mask"], s["multi"]["mc"]]
                                                if "multi" in s else [])):
                        if p:
                            need_tex.add(p)
        else:
            todo.append(n)
    log(f"модели: {len(entries)} уже готовы, экспортирую {len(todo)}")
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]

    def run(batch):
        with tempfile.TemporaryDirectory(prefix="dz3d_") as t:
            near = export_meshes(batch, idx, Path(t) / "n")
            mid = export_meshes(batch, idx, Path(t) / "m", MID_FACES)
            far = export_meshes(batch, idx, Path(t) / "f", FAR_FACES)
        return batch, near, mid, far

    done = 0
    with ThreadPoolExecutor(max_workers=max(1, min(4, (os.cpu_count() or 4) // 2))) as ex:
        for batch, near, mid, far in ex.map(run, batches):
            for n in batch:
                if n not in near:
                    continue
                buf = []
                l0 = pack_lod(near[n], n, buf, need_tex)
                if l0 is None:
                    continue
                lods, res = [l0], near[n]["res"]
                for src in (mid, far):
                    if n in src and src[n]["res"] != res:
                        lods.append(pack_lod(src[n], n, buf, need_tex))
                        res = src[n]["res"]
                    else:
                        lods.append(None)
                f = f"m{zlib.crc32(n.encode()):08x}.bin"
                (mdir / f).write_bytes(b"".join(buf))
                entries[n] = {"n": n, "k": kind_of(n), "f": f, "l": lods}
            done += len(batch)
            log(f"  модели {done}/{len(todo)}")
    return entries, need_tex


def build_textures(need, out_dir):
    tdir = out_dir / "tex"
    tdir.mkdir(exist_ok=True)
    tfile = out_dir / "textures.json"
    known = json.loads(tfile.read_text(encoding="utf-8")) if tfile.exists() else {}
    known = {p: v for p, v in known.items() if v is None or "c" in v or (tdir / v["f"]).exists()}
    jobs = []
    for p in sorted(need):
        if p in known:
            continue
        if p.startswith("#"):
            c = proc_color(p)
            known[p] = {"c": list(c)} if c else None
            continue
        jobs.append((p, str(tdir / f"t{zlib.crc32(p.encode()):08x}.webp")))
    log(f"текстуры: {len(known)} готовы, конвертирую {len(jobs)}")
    if jobs:
        with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 4) - 1), initializer=_tex_init) as ex:
            for k, (p, v) in enumerate(ex.map(_tex_job, jobs, chunksize=16)):
                known[p] = v
                if (k + 1) % 500 == 0:
                    log(f"  текстуры {k + 1}/{len(jobs)}")
    tfile.write_text(json.dumps(known, separators=(",", ":")), encoding="utf-8")


# ---------------- чанки, рельеф, спутник ----------------

def build_chunks(names, mi, rot, pos, entries, size, out_dir):
    cdir = out_dir / "chunks"
    cdir.mkdir(exist_ok=True)
    for f in cdir.glob("*.bin"):
        f.unlink()
    order = sorted(entries)
    mid = {n: i for i, n in enumerate(order)}
    lut = np.array([mid.get(n, 65535) for n in names], dtype=np.int64)
    m = lut[mi]
    keep = m < 65535
    m, r, p = m[keep], rot[keep], pos[keep]
    n_ch = int(np.ceil(size / CHUNK))
    cx = np.clip((p[:, 0] // CHUNK).astype(int), 0, n_ch - 1)
    cz = np.clip((p[:, 2] // CHUNK).astype(int), 0, n_ch - 1)
    lx = np.round((p[:, 0] - (cx + 0.5) * CHUNK) * 128).clip(-32768, 32767).astype("<i2")
    lz = np.round((p[:, 2] - (cz + 0.5) * CHUNK) * 128).clip(-32768, 32767).astype("<i2")
    rq = np.round(r * 4096).clip(-32768, 32767).astype("<i2")
    if np.abs(r).max() * 4096 > 32767:
        log("  внимание: масштаб некоторых объектов больше 8 — обрезан")
    rec = np.zeros(len(m), dtype=np.dtype([("m", "<u2"), ("x", "<i2"), ("z", "<i2"), ("y", "<f4"), ("r", "<i2", 9)]))
    rec["m"], rec["x"], rec["z"], rec["y"], rec["r"] = m, lx, lz, p[:, 1], rq
    key = cz * n_ch + cx
    o = np.argsort(key, kind="stable")
    key, rec = key[o], rec[o]
    counts = np.bincount(key, minlength=n_ch * n_ch)
    starts = np.concatenate([[0], np.cumsum(counts)])
    for k in np.nonzero(counts)[0]:
        (cdir / f"{k % n_ch}_{k // n_ch}.bin").write_bytes(rec[starts[k]:starts[k + 1]].tobytes())
    log(f"чанки: {n_ch}×{n_ch}, непустых {int((counts > 0).sum())}, объектов {len(rec)}")
    return order, n_ch, counts.reshape(n_ch, n_ch)


def build_sat(spec, size, n_ch, out_dir):
    sdir = out_dir / "sat"
    sdir.mkdir(exist_ok=True)
    ov_file = out_dir / "sat_overview.webp"
    if ov_file.exists() and len(list(sdir.glob("*.webp"))) >= n_ch * n_ch:
        log("спутник: уже нарезан")
        return
    g = Geo(spec)
    src = Source(spec["sat"], "sat", g, g.mosaic)
    k = g.mosaic / size
    ov_px = 32
    overview = Image.new("RGB", (n_ch * ov_px, n_ch * ov_px))
    for row in range(n_ch):                       # с севера на юг — так кэш строк Source работает
        cz = n_ch - 1 - row
        y0 = int(round((size - (cz + 1) * CHUNK) * k))
        w = int(round(CHUNK * k))
        for cx in range(n_ch):
            im = src.crop(int(round(cx * CHUNK * k)), max(0, y0), w)
            if im.size != (SAT_PX, SAT_PX):
                im = im.resize((SAT_PX, SAT_PX), Image.BICUBIC)
            im.save(sdir / f"{cx}_{cz}.webp", "WEBP", quality=82, method=4)
            overview.paste(im.resize((ov_px, ov_px), Image.LANCZOS), (cx * ov_px, row * ov_px))
        if row % 8 == 7:
            log(f"  спутник: строка {row + 1}/{n_ch}")
    overview.save(ov_file, "WEBP", quality=85)


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else "chernarus"
    spec = MAPS[key]
    size = spec["size"]
    out_dir = ROOT / key
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    log(f"{key}: читаю мир")
    wrp = Pbo(GAME / spec["config"][0]).read(wrp_name(spec))
    dem = read_dem(wrp)
    names, mi, rot, pos = read_world(wrp, size)
    del wrp
    lo, hi = float(dem.min()), float(dem.max())
    q = np.round((dem - lo) / (hi - lo) * 65535).astype("<u2")
    (out_dir / "dem.bin").write_bytes(q.tobytes())

    idx = model_index(GAME)
    used = sorted({names[k] for k in np.unique(mi)})
    used = [n for n in used if n in idx and not any(s in n for s in SKIP)]
    mfile = out_dir / "models.json"
    old = {e["n"]: e for e in json.loads(mfile.read_text(encoding="utf-8"))} if mfile.exists() else {}
    entries, need_tex = build_models(used, idx, out_dir, old)
    build_textures(need_tex, out_dir)

    order, n_ch, counts = build_chunks(names, mi, rot, pos, entries, size, out_dir)
    mfile.write_text(json.dumps([entries[n] for n in order], separators=(",", ":")), encoding="utf-8")
    build_sat(spec, size, n_ch, out_dir)

    world = {
        "key": key, "title": spec.get("title", key), "size": size, "chunk": CHUNK, "n": n_ch,
        "dem": {"file": "dem.bin", "n": 2048, "step": size / 2048, "min": lo, "max": hi},
        "counts": counts.tolist(),
    }
    (out_dir / "world.json").write_text(json.dumps(world, separators=(",", ":")), encoding="utf-8")
    log(f"готово за {(time.time() - t0) / 60:.1f} мин: моделей {len(order)}")


if __name__ == "__main__":
    main()
