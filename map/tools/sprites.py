"""Вид сверху на модели зданий: геометрия из p3d (через p3dmesh.exe), цвет — средний цвет текстур."""
import json
import math
import re
import struct
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from dzfiles import read_paa
from objects import model_index

TOOL = Path(__file__).resolve().parent / "p3dmesh" / "target" / "release" / "p3dmesh.exe"
PX = 4                      # пикселей спрайта на метр (= пикселей холста на метр на верхнем уровне)
LIGHT = np.array([-0.45, 1.0, 0.55]) / np.linalg.norm([-0.45, 1.0, 0.55])
GREY = (128, 128, 124)


def paa_avg(d):
    """Средний цвет текстуры из тега AVGC заголовка PAA."""
    i = 2
    while d[i:i + 4] == b"GGAT":
        name = d[i + 4:i + 8]
        size = struct.unpack_from("<I", d, i + 8)[0]
        if name == b"CGVA" and size >= 4:
            b, g, r, a = d[i + 12:i + 16]
            return (r, g, b, a)
        i += 12 + size
    return None


def proc_color(tex):
    m = re.search(r"color\(([\d.]+),([\d.]+),([\d.]+)", tex)
    return tuple(int(float(v) * 255) for v in m.groups()) + (255,) if m else None


class Textures:
    def __init__(self, game):
        self.idx = model_index(game, ".paa")
        self.cache = {}
        self.images = {}

    def image(self, tex):
        """Уменьшенная текстура (64×64, float RGBA) — цвета атласа по UV; None, если не прочесть."""
        tex = tex.lower()
        if tex not in self.images:
            img = None
            ref = None if tex.startswith("#") else self.idx.get(tex)
            if ref:
                data = ref[0].read(ref[1])
                for lvl in (3, 2, 1, 0):
                    try:
                        img = read_paa(data, lvl)
                        break
                    except Exception:
                        continue
            if img is not None:
                img = np.asarray(img.convert("RGBA").resize((64, 64), Image.BOX), dtype="f4")
            self.images[tex] = img
        return self.images[tex]

    def color(self, tex):
        tex = tex.lower()
        if tex not in self.cache:
            c = proc_color(tex) if tex.startswith("#") else None
            if c is None:
                ref = self.idx.get(tex)
                if ref:
                    try:
                        c = paa_avg(ref[0].read(ref[1]))
                    except Exception:
                        c = None
            self.cache[tex] = c
        return self.cache[tex]


def export_meshes(models, idx, workdir, max_faces=None):
    """models: имена p3d → {имя: меш}; max_faces — потолок треугольников LOD (по умолчанию самый подробный ≤ 8000)."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    lines = []
    for k, name in enumerate(models):
        ref = idx.get(name)
        if not ref:
            continue
        f = workdir / f"m{k}.p3d"
        f.write_bytes(ref[0].read(ref[1]))
        lines.append(f"{name}\t{f}")
    lst, out = workdir / "list.tsv", workdir / "meshes.jsonl"
    lst.write_text("\n".join(lines), encoding="utf-8")
    subprocess.run([str(TOOL), str(lst), str(out)] + ([str(max_faces)] if max_faces else []), check=True)
    meshes = {}
    for line in out.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        if "error" not in d:
            meshes[d["key"]] = d
    return meshes


def build(models, idx, game, cache):
    """Спрайты для моделей (с кэшем PNG на диске) → {имя: (RGBA, x0, z1)}."""
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    meta_file = cache / "meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
    todo = [m for m in models if m not in meta]
    if todo:
        print(f"  спрайты зданий: {len(todo)} новых моделей из {len(models)}", flush=True)
        textures = Textures(game)
        meshes = export_meshes(todo, idx, cache / "work")
        for k, name in enumerate(todo):
            r = render(meshes[name], textures, name) if name in meshes else None
            if r is None:
                meta[name] = None
                continue
            fn = f"s{len(meta)}.png"
            r[0].save(cache / fn)
            meta[name] = [fn, float(r[1][0]), float(r[1][1])]
        meta_file.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    out = {}
    for name in models:
        m = meta.get(name)
        if m:
            out[name] = (Image.open(cache / m[0]).convert("RGBA"), m[1], m[2])
    return out


def render(mesh, textures, name=""):
    """→ (RGBA спрайт, (x0, z1) — координаты модели в левом верхнем углу) или None."""
    nl = name.lower()
    is_plant = "\\plants" in nl
    is_road = "\\roads\\" in nl or "\\rail\\" in nl
    is_wall = "\\walls\\" in nl
    keep_alpha = is_plant or is_road or is_wall
    pos = np.array(mesh["pos"], dtype="f4").reshape(-1, 3)
    tri = np.array(mesh["tri"], dtype="i4").reshape(-1, 3)
    if not len(tri):
        return None
    uvs = {1: np.array(mesh.get("uv") or [], dtype="f4").reshape(-1, 2),
           5: np.array(mesh.get("uv1") or [], dtype="f4").reshape(-1, 2)}
    mats = mesh.get("mats") or []
    col = np.full((len(tri), 3), GREY, dtype="f4")
    alp = np.full(len(tri), 255.0, dtype="f4")
    use = np.ones(len(tri), dtype=bool)

    def sample(img, uv, t):
        """Среднее текстуры по треугольникам t: центр и точки на полпути к вершинам."""
        c = uv[t].mean(axis=1)
        acc = 0
        for s in [c] + [(uv[t[:, j]] + c) / 2 for j in range(3)]:
            px = (np.mod(s, 1.0) * 64).astype(int).clip(0, 63)
            acc = acc + img[px[:, 1], px[:, 0]]
        return acc / 4

    for first, count, ti, mt in mesh["sec"]:
        sl = slice(first, first + count)
        t = tri[sl]
        mat = mats[mt] if 0 <= mt < len(mats) else None
        stages = [s[0] for s in mat["stages"]] if mat else []
        if mat and mat["shader"] == 103 and len(stages) > 4 and stages[4]:
            # мульти-материал: 4 слоя, маска (чёрный — слой 0, R/G/B — слои 1–3)
            layers = np.array([(textures.color(s) or GREY)[:3] if s else (0, 0, 0) for s in stages[:4]], "f4")
            mask = textures.image(stages[4])
            uv = uvs.get(mat["stages"][4][1], uvs[1])
            if mask is not None and len(uv) == len(pos):
                w = sample(mask, uv, t)[:, :3] / 255.0
                w = np.concatenate([np.clip(1 - w.sum(1, keepdims=True), 0, 1), w], axis=1)
                col[sl] = (w @ layers) / np.maximum(w.sum(1, keepdims=True), 1e-6)
            else:
                col[sl] = layers[0]
            continue
        tex = mesh["textures"][ti] if 0 <= ti < len(mesh["textures"]) else next(
            (s for s in stages if s.lower().endswith(("_co.paa", "_ca.paa"))), "")
        tl = tex.lower()
        # полупрозрачные накладки на зданиях (окна, плющ, грязь, стекло) сверху не видны;
        # для листвы, дорог и рельсов _ca.paa — это основная текстура
        if not keep_alpha and (tl.endswith("_ca.paa") or any(k in tl for k in ("alpha", "window", "glass", "decal"))):
            use[sl] = False
            continue
        if not tex:
            continue
        tc = textures.color(tex) or (GREY + (255,))
        col[sl] = tc[:3]
        if keep_alpha and len(tc) > 3:
            alp[sl] = tc[3]
        img = textures.image(tex)
        if img is not None and len(uvs[1]) == len(pos):
            smp = sample(img, uvs[1], t)
            col[sl] = smp[:, :3]
            if keep_alpha:
                alp[sl] = smp[:, 3]
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n, axis=1)
    ok = use & (ln > 1e-6) & (alp > 25)
    n = n[ok] / ln[ok, None]
    n[n[:, 1] < 0] *= -1
    min_ny = 0.05 if (is_plant or is_wall) else 0.2
    flat = n[:, 1] > min_ny
    a, b, c, col, alp, n = a[ok][flat], b[ok][flat], c[ok][flat], col[ok][flat], alp[ok][flat], n[flat]
    if not len(a):
        return None
    shade = 0.62 + 0.5 * np.clip(n @ LIGHT, 0, 1)
    # текстуры темнее, чем выглядят под солнцем в игре
    col = 255 * (np.clip(col, 0, 255) / 255) ** 0.75
    col = np.clip(col * shade[:, None], 0, 255).astype(int)
    alp = np.clip(alp, 0, 255).astype(int)
    top = np.maximum(np.maximum(a[:, 1], b[:, 1]), c[:, 1])
    order = np.argsort(top, kind="stable")
    x0 = min(a[:, 0].min(), b[:, 0].min(), c[:, 0].min()) - 0.5
    x1 = max(a[:, 0].max(), b[:, 0].max(), c[:, 0].max()) + 0.5
    z0 = min(a[:, 2].min(), b[:, 2].min(), c[:, 2].min()) - 0.5
    z1 = max(a[:, 2].max(), b[:, 2].max(), c[:, 2].max()) + 0.5
    w, h = int(math.ceil((x1 - x0) * PX)), int(math.ceil((z1 - z0) * PX))
    if w * h > 4000 * 4000:
        return None
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for k in order:
        pts = [((p[0] - x0) * PX, (z1 - p[2]) * PX) for p in (a[k], b[k], c[k])]
        cc = tuple(col[k]) + (int(alp[k]),)
        d.polygon(pts, fill=cc, outline=cc)
    if not is_road and not is_plant:
        # тёмный контур по краю силуэта (для зданий, камней, пирсов)
        alpha = im.getchannel("A")
        inner = alpha.filter(ImageFilter.MinFilter(3))
        ring = np.clip(np.asarray(alpha, "i2") - np.asarray(inner, "i2"), 0, 255) * 3 // 5
        im.paste((40, 38, 34, 255), (0, 0), Image.fromarray(ring.astype("u1")))
    return im, (x0, z1)
