"""Поиск карт в установленной игре и модах: всё, что нужно сборщику, определяется по файлам.

Карта = класс в CfgWorlds (config.bin) + файл мира .wrp. По путям текстур внутри .wrp
находится архив со спутниковыми тайлами (…\\layers\\s_XXX_YYY_lco.paa), рядом — бумажная
карта (usermap). Размер мира, сетка тайлов и их перекрытие тоже читаются из файлов.
"""
import glob
import json
import re
import struct
import sys
from pathlib import Path

import numpy as np

from dzfiles import Pbo, read_config, read_paa

TILE_RE = re.compile(r"s_(\d{3})_(\d{3})_lco\.paa$")
ALIASES = {"chernarusplus": "chernarus", "enoch": "livonia"}


def all_pbos(game):
    game = Path(game)
    found = glob.glob(str(game / "Addons" / "*.pbo")) + glob.glob(str(game / "*" / "Addons" / "*.pbo"))
    return sorted(set(found), key=str.lower)


def _open(path, cache):
    if path not in cache:
        try:
            cache[path] = Pbo(path)
        except Exception:
            cache[path] = None
    return cache[path]


def _prefix(p):
    return p.props.get("prefix", "").lower().strip("\\")


def tile_sets(pbos):
    """Все наборы тайлов (layers / usermap): {папка с префиксом: (pbo, папка внутри pbo, сетка)}."""
    out = {}
    for p in pbos:
        groups = {}
        for n in p.files:
            m = TILE_RE.search(n)
            if m:
                d = n[:m.start()]
                g = groups.setdefault(d, [0, 0])
                g[0] = max(g[0], int(m.group(1)))
                g[1] = max(g[1], int(m.group(2)))
        for d, (mx, my) in groups.items():
            full = (_prefix(p) + "\\" + d) if _prefix(p) else d
            out[full.lower()] = (p, d, max(mx, my) + 1)
    return out


def tile_geometry(p, folder, grid):
    """Размер тайла и перекрытие соседних: перекрытие ищем сравнением краёв тайлов."""
    # по краям сетки бывают пустые тайлы-заглушки 4×4 — берём соседей из середины
    c = max(0, grid // 2 - 1)
    a = read_paa(p.read(f"{folder}s_{c:03d}_{c:03d}_lco.paa")).convert("RGB")
    size = a.width
    best = (1e9, 0)
    if grid > 1:
        b = np.asarray(read_paa(p.read(f"{folder}s_{c + 1:03d}_{c:03d}_lco.paa")).convert("RGB"), "f4")
        if b.shape != np.asarray(a).shape:
            return size, 0
        a_ = np.asarray(a, "f4")
        for ov in range(0, size // 2 + 1, 2):
            if ov == 0:
                err = np.abs(a_[:, -1] - b[:, 0]).mean() + 3
            else:
                err = np.abs(a_[:, size - ov:] - b[:, :ov]).mean()
            best = min(best, (err, ov))
    return size, best[1]


def worlds(game, log=print):
    """Найти карты → список описаний (как MAPS в build_map, но с путями от корня игры)."""
    game = Path(game)
    paths = all_pbos(game)
    cache = {}
    pbos = [p for p in (_open(x, cache) for x in paths) if p]
    tiles = tile_sets(pbos)
    found = {}
    for p in pbos:
        if "config.bin" not in p.files:
            continue
        wrps = [n for n in p.files if n.endswith(".wrp")]
        if not wrps:
            continue
        try:
            cfg = read_config(p.read("config.bin"))
        except Exception:
            continue
        cw = cfg.get("CfgWorlds") or {}
        wrp = wrps[0]
        wrp_full = (_prefix(p) + "\\" + wrp).lower()
        for cls, body in cw.items():
            if not isinstance(body, dict):
                continue
            wn = str(body.get("worldName", "")).lower().replace("/", "\\").lstrip("\\")
            if wn and not wrp_full.endswith(wn.split("\\")[-1]):
                continue
            if not wn and cls.lower() not in wrp.lower():
                continue
            found[cls] = (p, wrp, body)
    out = []
    for cls, (p, wrp, body) in found.items():
        key = ALIASES.get(cls.lower(), cls.lower())
        data = p.read(wrp)
        # спутник: папка layers, на которую ссылаются материалы в .wrp
        sat = None
        for m in re.finditer(rb"([\w\\/ .-]+?)\\layers\\", data[:50_000_000]):
            d = (m.group(1).decode("latin-1").lower().lstrip("\\") + "\\layers\\")
            if d in tiles:
                sat = d
                break
        if sat is None:
            log(f"  {cls}: не нашёл спутниковых тайлов, пропускаю")
            continue
        sp, sfolder, grid = tiles[sat]
        base = sat[:-len("layers\\")]
        paper = next((k for k in (base + "usermap\\", base + "data\\usermap\\") if k in tiles), None)
        if paper is None:
            # у Chernarus бумажная карта лежит отдельно: gear_navigation …\usermap\ с той же сеткой
            paper = next((k for k, v in tiles.items() if k.endswith("usermap\\") and v[2] == grid
                          and cls.lower() in k), None)
            if paper is None and key == "chernarus":
                paper = next((k for k, v in tiles.items() if "navigation" in k and k.endswith("usermap\\")), None)
        tsize, overlap = tile_geometry(sp, sfolder, grid)
        rel = lambda pb: str(Path(pb.path).relative_to(game)).replace("\\", "/")
        ce = next((x for x in paths if Path(x).stem.lower() == Path(p.path).stem.lower() + "_ce"), None)
        size_m = 0.0
        if ce:
            try:
                size_m = float(struct.unpack_from("<5I", _open(ce, cache).read("areaflags.map"), 0)[2])
            except Exception:
                pass
        paper_src = None
        if paper:
            pp, pfolder, pgrid = tiles[paper]
            paper_src = [rel(pp), pfolder]
            if (pp, pfolder) != (sp, sfolder):
                ptile, pover = tile_geometry(pp, pfolder, pgrid)
                if (pgrid, ptile, pover) != (grid, tsize, overlap):
                    paper_src += [pgrid, ptile, pover]
        spec = {
            "title": body.get("description") or cls,
            "size": size_m,             # 0 — сборщик оценит по объектам
            "sat": (rel(sp), sfolder),
            "paper": paper_src,
            "has_ocean": body.get("hasOcean", 1) != 0,
            "config": (rel(p), cls),
            "wrp": wrp,
            "ce": str(Path(ce).relative_to(game)).replace("\\", "/") if ce else None,
            "grid": grid, "tile": tsize, "overlap": overlap,
            "mod": Path(p.path).parent.parent.name if Path(p.path).parent.parent != game else "",
        }
        out.append((key, spec))
        log(f"  {key}: {spec['title']}, {f'{size_m:.0f} м' if size_m else 'размер оценю по объектам'}, тайлов {grid}×{grid} по {tsize} "
            f"(перекрытие {overlap}), бумажная карта: {'да' if paper else 'нет'}, "
            f"лут/спавны: {'да' if ce else 'нет'}{', мод ' + spec['mod'] if spec['mod'] else ''}")
    out += _without_world(game, paths, cache, tiles, {s["sat"][0].lower() for _k, s in out}, log)
    return out


def _without_world(game, paths, cache, tiles, used, log):
    """Карты, у которых в клиенте нет файла мира (как Sakhal): worlds_<имя>_data.pbo со спутником
    + worlds_<имя>_ce.pbo с экономикой. Без зданий и названий мест, но со спутником, бумажной картой и лутом."""
    out = []
    for x in paths:
        m = re.match(r"worlds_(\w+?)_data$", Path(x).stem, re.I)
        rel = str(Path(x).relative_to(game)).replace("\\", "/")
        if not m or rel.lower() in used:
            continue
        p = _open(x, cache)
        if p is None:
            continue
        sets = {k: v for k, v in tiles.items() if v[0] is p}
        sat = next((v for k, v in sets.items() if k.endswith("layers\\")), None)
        if sat is None:
            continue
        name = m.group(1).lower()
        ce = next((y for y in paths if Path(y).stem.lower() == f"worlds_{name}_ce"), None)
        size_m = 0.0
        if ce:
            try:
                size_m = float(struct.unpack_from("<5I", _open(ce, cache).read("areaflags.map"), 0)[2])
            except Exception:
                pass
        if not size_m:
            log(f"  {name}: нет файла мира и размера карты, пропускаю")
            continue
        _sp, sfolder, grid = sat
        tsize, overlap = tile_geometry(p, sfolder, grid)
        paper = next((v for k, v in sets.items() if k.endswith("usermap\\")), None)
        paper_src = None
        if paper:
            paper_src = [rel, paper[1]]
            ptile, pover = tile_geometry(p, paper[1], paper[2])
            if (paper[2], ptile, pover) != (grid, tsize, overlap):
                paper_src += [paper[2], ptile, pover]
        key = ALIASES.get(name, name)
        spec = {"title": name.capitalize(), "size": size_m, "sat": (rel, sfolder), "paper": paper_src,
                "has_ocean": True, "config": None, "wrp": None,
                "ce": str(Path(ce).relative_to(game)).replace("\\", "/") if ce else None,
                "grid": grid, "tile": tsize, "overlap": overlap, "mod": ""}
        out.append((key, spec))
        log(f"  {key}: {spec['title']} (без файла мира — только спутник, бумажная карта и лут), "
            f"{size_m:.0f} м, тайлов {grid}×{grid} по {tsize} (перекрытие {overlap})")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from build_map import GAME
    res = worlds(GAME)
    print(json.dumps(dict(res), ensure_ascii=False, indent=1))
