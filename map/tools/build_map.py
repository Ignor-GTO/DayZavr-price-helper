"""Собрать офлайн-карту из файлов установленной DayZ.

    py -3 tools\\build_map.py                 все карты, все слои
    py -3 tools\\build_map.py chernarus       одна карта
    py -3 tools\\build_map.py --data          только данные (без тайлов)
    py -3 tools\\build_map.py --paper         только бумажная карта (--sat — только спутник)

Тайлы кладутся в map\\tiles\\<карта>\\<слой>\\<z>\\<x>\\<y>.webp, данные — в map\\data\\<карта>.js."""
import json
import math
import re
import struct
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter

from dzfiles import Pbo, read_config, read_paa
from objects import World

ROOT = Path(__file__).resolve().parent.parent
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\DayZ")
SPRITES = Path(__file__).resolve().parent / "sprite_cache_gpu"   # GPU-спрайты моделей (OpenGL), пересоздаются при удалении

TILE = 256
FOUND = Path(__file__).resolve().parent / "maps_found.json"   # карты, найденные discover.py (--scan)


class Geo:
    """Сетка тайлов игры: grid×grid тайлов по size пикселей, соседние повторяют друг друга на overlap."""

    def __init__(self, spec):
        self.grid = spec.get("grid", 32)
        self.size = spec.get("tile", 512)
        self.overlap = spec.get("overlap", 32)
        self.step = self.size - self.overlap
        self.mosaic = self.grid * self.step          # пикселей на всю карту (у Chernarus 15360)
        self.max_z = max(0, math.ceil(math.log2(self.mosaic / TILE)))   # уровень, где карта = mosaic


MAPS = {
    "chernarus": {
        "title": "Chernarus",
        "size": 15360,
        "sat": ("Addons/worlds_chernarusplus_data.pbo", "layers\\"),
        "paper": ("Addons/gear_navigation.pbo", "data\\usermap\\"),
        "config": ("Addons/worlds_chernarusplus.pbo", "ChernarusPlus"),
        "objects": True,  # дорисовать здания, деревья и дороги из файла мира
        "ce": "Addons/worlds_chernarusplus_ce.pbo",
    },
    "livonia": {
        "title": "Livonia",
        "size": 12800,
        "sat": ("Addons/worlds_enoch_data.pbo", "layers\\"),
        "paper": ("Addons/worlds_enoch_data.pbo", "usermap\\"),
        "config": ("Addons/worlds_enoch.pbo", "Enoch"),
        "ce": "Addons/worlds_enoch_ce.pbo",
        "summer": True,
    },
    "sakhal": {
        "title": "Sakhal",
        "size": 15360,
        "sat": ("sakhal/Addons/worlds_sakhal_data.pbo", "layers\\"),
        "paper": ("sakhal/Addons/worlds_sakhal_data.pbo", "usermap\\"),
        "config": None,  # названий мест в установленных файлах нет
        "ce": "sakhal/Addons/worlds_sakhal_ce.pbo",
    },
}

_pbos = {}


def pbo(rel):
    if rel not in _pbos:
        _pbos[rel] = Pbo(GAME / rel)
    return _pbos[rel]


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


# ---------------- тайлы ----------------

def src_name(prefix, x, y):
    return f"{prefix}s_{x:03d}_{y:03d}_lco.paa"


PAPER = (242, 238, 226)  # у бумажной карты игры фон прозрачный — кладём её на «бумагу»


class Source:
    """Мозаика из тайлов игры (с кэшем строк)."""

    def __init__(self, src, layer, geo, mosaic=None):
        """src — (архив, папка[, сетка, размер тайла, перекрытие]); mosaic — во сколько пикселей уложить карту
        (бумажную карту мод-карты с другой сеткой подгоняем под спутник)."""
        pack, self.prefix = src[:2]
        if len(src) >= 5:
            geo = Geo({"grid": src[2], "tile": src[3], "overlap": src[4]})
        self.arc = pbo(pack)
        self.g = geo
        self.mosaic = mosaic or geo.mosaic
        self.under = PAPER if layer == "paper" else None
        self.cache = {}

    def _edge(self, i):
        return round(i * self.mosaic / self.g.grid)

    def tile(self, sx, sy):
        g = self.g
        if (sx, sy) not in self.cache:
            name = src_name(self.prefix, sx, sy)
            try:
                im = read_paa(self.arc.read(name))
                if im.size != (g.size, g.size):  # пустой тайл-заглушка 4×4 (или бумажная карта другого размера)
                    im = im.resize((g.size, g.size), Image.NEAREST if im.width < 64 else Image.BICUBIC)
                if self.under:
                    im = Image.alpha_composite(Image.new("RGBA", im.size, self.under + (255,)), im.convert("RGBA"))
                im = im.convert("RGB")
                h = g.overlap // 2
                im = im.crop((h, h, h + g.step, h + g.step))
                if self.mosaic != g.mosaic:
                    im = im.resize((self._edge(sx + 1) - self._edge(sx), self._edge(sy + 1) - self._edge(sy)),
                                   Image.LANCZOS)
            except (KeyError, ValueError) as e:
                log(f"  {name}: {e}")
                im = None
            self.cache[(sx, sy)] = im
        return self.cache[(sx, sy)]

    def crop(self, x0, y0, w):
        """Квадрат мозаики w×w с левым верхним углом (x0, y0)."""
        step, last = self.mosaic / self.g.grid, self.g.grid - 1
        for k in [k for k in self.cache if k[1] < int(y0 // step) - 1]:
            del self.cache[k]
        out = Image.new("RGB", (w, w))
        for sy in range(int(y0 // step), min(int((y0 + w - 1) // step), last) + 1):
            for sx in range(int(x0 // step), min(int((x0 + w - 1) // step), last) + 1):
                im = self.tile(sx, sy)
                if im is not None:
                    out.paste(im, (self._edge(sx) - x0, self._edge(sy) - y0))
        return out


def faded(sat, sea=True):
    """Спутник, выцветший до «бумаги»: видно море, поля и рельеф, но не мешает рисунку поверх."""
    if not sea:
        a = np.asarray(sat.convert("RGB"), dtype="f4") / 255
        lum = a @ np.array([0.3, 0.55, 0.15], dtype="f4")
        land = np.array(PAPER, dtype="f4") * (0.82 + 0.25 * lum[..., None])
        return Image.fromarray(np.clip(land, 0, 255).astype("u1"), "RGB")
    sat = sat.convert("RGB")
    a = np.asarray(sat, dtype="f4") / 255
    lum = a @ np.array([0.3, 0.55, 0.15], dtype="f4")
    # вода: зеленее, чем красная, тёмная и гладкая (у леса тот же цвет, но «зернистый»)
    g = sat.convert("L")
    mean = np.asarray(g.filter(ImageFilter.BoxBlur(4)), dtype="f4")
    sq = np.asarray(Image.fromarray(np.minimum(np.asarray(g, dtype="f4") ** 2 / 64, 255).astype("u1"))
                    .filter(ImageFilter.BoxBlur(4)), dtype="f4") * 64
    std = np.sqrt(np.maximum(sq - mean ** 2, 0))
    w = ((a[..., 1] - a[..., 0]) * 255 > 3) & (lum < 0.22) & (std < 7)
    water = np.asarray(Image.fromarray((w * 255).astype("u1")).filter(ImageFilter.BoxBlur(2)),
                       dtype="f4")[..., None] / 255
    land = np.array(PAPER, dtype="f4") * (0.82 + 0.25 * lum[..., None])
    sea = np.array((168, 198, 222), dtype="f4") * (0.85 + 0.4 * lum[..., None])
    return Image.fromarray(np.clip(land * (1 - water) + sea * water, 0, 255).astype("u1"), "RGB")


def build_layer(key, spec, layer, quality, world=None):
    """Тайлы одного слоя: сначала самый крупный уровень (из тайлов игры + объекты мира), потом уменьшения."""
    g = Geo(spec)
    mosaic = g.mosaic
    source = Source(spec[layer], layer, g, mosaic)
    sat = Source(spec["sat"], "sat", g, mosaic) if (layer == "paper" and world is not None) else None
    out = ROOT / "tiles" / key / layer
    f = 2 if world is not None else 1          # с объектами — ещё один уровень, 0.5 пикселя мозаики на пиксель
    top = g.max_z + (f == 2)
    span = TILE // f                           # пикселей мозаики на тайл верхнего уровня
    count = -(-mosaic // span)
    if world is not None:
        world.set_level(span, f)
    t0 = time.time()
    for ty in range(count):
        for tx in range(count):
            x0, y0 = tx * span, ty * span
            tile = source.crop(x0, y0, span)
            if sat is not None:
                base = faded(sat.crop(x0, y0, span), sea=spec.get("sea", not spec.get("summer")))
                tile = Image.composite(tile, base, ImageChops.difference(tile, Image.new("RGB", tile.size, PAPER))
                                       .convert("L").point(lambda v: 255 if v > 10 else 0))
            if f != 1:
                tile = tile.resize((TILE, TILE), Image.BICUBIC)
            if world is not None:
                tile = world.draw(tile, tx, ty, layer)
            save(tile, out, top, tx, ty, quality, partial=(x0 + span > mosaic or y0 + span > mosaic), full=mosaic * f)
        if ty % 8 == 7:
            log(f"  {key}/{layer}: строка {ty + 1}/{count}, {time.time() - t0:.0f} с")
    for z in range(top - 1, -1, -1):
        m = 2 ** z
        for ty in range(m):
            for tx in range(m):
                tile = Image.new("RGBA", (TILE * 2, TILE * 2))
                got = False
                for dx in (0, 1):
                    for dy in (0, 1):
                        f = out / str(z + 1) / str(tx * 2 + dx) / f"{ty * 2 + dy}.webp"
                        if f.exists():
                            tile.paste(Image.open(f).convert("RGBA"), (dx * TILE, dy * TILE))
                            got = True
                if got:
                    tile = tile.resize((TILE, TILE), Image.LANCZOS)
                    save(tile, out, z, tx, ty, quality, partial=True)
    log(f"  {key}/{layer}: готово за {time.time() - t0:.0f} с")


def save(tile, out, z, tx, ty, quality, partial=False, full=None):
    d = out / str(z) / str(tx)
    d.mkdir(parents=True, exist_ok=True)
    if partial:
        # за краем карты — прозрачно, чтобы был виден фон
        if tile.mode != "RGBA":
            tile = tile.convert("RGBA")
            a = Image.new("L", tile.size, 0)
            w = max(0, min(TILE, full - tx * TILE)) if full else TILE
            h = max(0, min(TILE, full - ty * TILE)) if full else TILE
            a.paste(255, (0, 0, w, h))
            tile.putalpha(a)
        tile.save(d / f"{ty}.webp", "WEBP", quality=quality, method=4)
    else:
        tile.save(d / f"{ty}.webp", "WEBP", quality=quality, method=4)


# ---------------- данные ----------------

def tiers(ce, size):
    """areaflags.map → картинка тиров (прозрачная, цвет — самый высокий тир клетки)."""
    a = ce.read("areaflags.map")
    w, h, ww, wh, _bits = struct.unpack_from("<5I", a, 0)
    n = w * h
    rest = len(a) - 24 - n * 4
    if rest >= n:
        val = np.frombuffer(a, dtype="u1", count=n, offset=24 + n * 4)
    else:  # по 4 бита на клетку
        packed = np.frombuffer(a, dtype="u1", count=n // 2, offset=24 + n * 4)
        val = np.empty(n, dtype="u1")
        val[0::2] = packed & 15
        val[1::2] = packed >> 4
    val = val.reshape(h, w)[::-1]
    level = np.zeros((h, w), dtype="u1")
    for i, bit in enumerate((1, 2, 4, 8), 1):
        level[(val & bit) > 0] = i
    level[(val & 16) > 0] = np.maximum(level[(val & 16) > 0], 5)
    colors = {0: (0, 0, 0, 0), 1: (90, 200, 90, 110), 2: (240, 220, 60, 120),
              3: (245, 140, 40, 130), 4: (230, 50, 50, 140), 5: (190, 80, 230, 150)}
    rgba = np.zeros((h, w, 4), dtype="u1")
    for k, c in colors.items():
        rgba[level == k] = c
    im = Image.fromarray(rgba, "RGBA")
    side = 2048
    im = im.resize((side, side), Image.NEAREST)
    return im, {"world": [ww, wh]}


def text(ce, name):
    try:
        return ce.read(name).decode("utf-8", "replace")
    except KeyError:
        return None


def xml(ce, name):
    t = text(ce, name)
    if t is None:
        return None
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    try:
        return ET.fromstring(t.encode("utf-8"))
    except ET.ParseError as e:
        log(f"  {name}: {e}")
        return None


USAGE_ORDER = ("Military", "Police", "Medic", "Firefighter", "Prison", "Hunting", "Industrial",
               "Farm", "School", "Office", "Town", "Village", "Coast", "Lunapark", "Historical",
               "ContaminatedArea", "SeasonalEvent")


def loot(ce):
    """Постройки с лутом: прототипы (что внутри) и места на карте."""
    proto = xml(ce, "mapgroupproto.xml")
    protos, index = [], {}
    if proto is not None:
        for g in proto.iter("group"):
            usages = [u.get("name") for u in g.findall("usage")]
            cats = sorted({c.get("name") for c in g.iter("category")})
            points = sum(len(c.findall("point")) for c in g.findall("container"))
            if not points:
                continue
            usages.sort(key=lambda u: USAGE_ORDER.index(u) if u in USAGE_ORDER else 99)
            index[g.get("name")] = len(protos)
            protos.append({"name": g.get("name"), "usage": usages, "cats": cats,
                           "max": int(g.get("lootmax") or 0), "points": points})
    pos = text(ce, "mapgrouppos.xml") or ""
    places = []
    for m in re.finditer(r'<group name="([^"]+)" pos="([\d.\-]+) [\d.\-]+ ([\d.\-]+)"', pos):
        i = index.get(m.group(1))
        if i is not None:
            places.append([round(float(m.group(2)), 1), round(float(m.group(3)), 1), i])
    return protos, places


def events(ce):
    root = xml(ce, "cfgeventspawns.xml")
    out = {}
    if root is None:
        return out
    for ev in root.iter("event"):
        pts = [[round(float(p.get("x")), 1), round(float(p.get("z")), 1)]
               for p in ev.findall("pos") if p.get("x") and p.get("z")]
        if pts:
            out[ev.get("name")] = pts
    return out


def effect_areas(ce):
    t = text(ce, "cfgeffectarea.json")
    out = []
    if not t:
        return out
    try:
        data = json.loads(t)
    except ValueError:
        return out
    for a in data.get("Areas", []):
        d = a.get("Data", {})
        p = d.get("Pos")
        if p:
            out.append({"name": a.get("AreaName", ""), "type": a.get("Type", ""),
                        "x": p[0], "z": p[2], "r": d.get("Radius", 0)})
    return out


def spawns(ce):
    root = xml(ce, "cfgplayerspawnpoints.xml")
    out = []
    if root is None:
        return out
    fresh = root.find("fresh")
    if fresh is None:
        return out
    gen = fresh.find("generator_posbubbles")
    for g in (gen if gen is not None else []):
        for p in g.iter("pos"):
            if p.get("x") and p.get("z"):
                out.append([round(float(p.get("x")), 1), round(float(p.get("z")), 1),
                            g.get("name") or ""])
    return out


def territories(ce):
    out = {}
    for name in ce.names("env\\"):
        root = xml(ce, name)
        if root is None:
            continue
        kind = Path(name).stem.replace("_territories", "")
        zones = []
        for terr in root.iter("territory"):
            for z in terr.findall("zone"):
                try:
                    zones.append([round(float(z.get("x")), 1), round(float(z.get("z")), 1),
                                  round(float(z.get("r") or 0), 1), z.get("name") or ""])
                except (TypeError, ValueError):
                    pass
        if zones:
            out[kind] = zones
    return out


def places(spec, key=""):
    if not spec["config"]:
        fallback = ROOT / "data" / "places_fallback.json"
        if key and fallback.exists():
            saved = json.loads(fallback.read_text(encoding="utf-8")).get(key) or []
            if saved:
                return saved
        return []
    arc, cls = spec["config"]
    cfg = read_config(pbo(arc).read("config.bin"))
    names = cfg["CfgWorlds"][cls].get("Names") or {}
    out = []
    unnamed = {"RailroadStation": "Ж/д станция", "LocalOffice": "Сельсовет"}
    for key, v in names.items():
        if not (isinstance(v, dict) and v.get("position")):
            continue
        name, kind = v.get("name"), v.get("type", "")
        if not name and kind in unnamed:
            name = f"{unnamed[kind]} {key.split('_', 1)[-1]}"
        if name:
            x, z = v["position"][:2]
            out.append({"name": name, "type": kind, "x": round(x, 1), "z": round(z, 1), "id": key})
    return out


def wrp_name(spec):
    """Файл мира (.wrp) — из него берутся здания, деревья и дороги. У Sakhal его в игре нет."""
    if not spec.get("objects") or not spec["config"] or not (GAME / spec["config"][0]).exists():
        return None
    return spec.get("wrp") or next((n for n in pbo(spec["config"][0]).files if n.endswith(".wrp")), None)


class NoCE:
    """У мод-карты в клиенте может не быть файлов экономики: лута, спавнов и зон тогда нет."""

    def read(self, name):
        raise KeyError(name)

    def names(self, prefix=""):
        return []


def world_size(spec):
    """Размер мира в метрах: из спецификации, из areaflags.map экономики или по разбросу объектов в .wrp."""
    if spec.get("size"):
        return spec["size"]
    if spec.get("ce"):
        try:
            return float(struct.unpack_from("<5I", pbo(spec["ce"]).read("areaflags.map"), 0)[2])
        except KeyError:
            pass
    from objects import read_world
    _names, _mi, _rot, pos = read_world(pbo(spec["config"][0]).read(spec["wrp"]), 1e6)
    ext = float(max(np.percentile(pos[:, 0], 99.9), np.percentile(pos[:, 2], 99.9)))
    sizes = sorted({k * b for b in (1024, 1280) for k in range(2, 41)})
    size = next((s for s in sizes if s >= ext * 0.995), math.ceil(ext / 256) * 256)
    log(f"  размер мира по объектам: {size} м (объекты до {ext:.0f} м)")
    return float(size)


def build_data(key, spec):
    ce = pbo(spec["ce"]) if spec.get("ce") and (GAME / spec["ce"]).exists() else NoCE()
    g = Geo(spec)
    protos, loot_pos = loot(ce)
    data = {
        "key": key, "title": spec["title"], "size": spec["size"], "mosaic": g.mosaic,
        "bases": [b for b in ("sat", "paper") if spec.get(b)] + (["3d"] if (ROOT / "tiles" / key / "3d" / "0").exists() else []),
        "baseZoom": g.max_z, "maxNative": g.max_z + (wrp_name(spec) is not None), "places": places(spec, key),
        "lootProtos": protos, "loot": loot_pos,
        "events": events(ce), "areas": effect_areas(ce), "spawns": spawns(ce),
        "territories": territories(ce),
    }
    try:
        im, info = tiers(ce, spec["size"])
        d = ROOT / "tiles" / key
        d.mkdir(parents=True, exist_ok=True)
        im.save(d / "tiers.png", optimize=True)
        data["tiers"] = info
    except KeyError:
        pass
    d = ROOT / "data"
    d.mkdir(exist_ok=True)
    js = "window.DZ_DATA = window.DZ_DATA || {};\nDZ_DATA[%s] = %s;\n" % (
        json.dumps(key), json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    (d / f"{key}.js").write_text(js, encoding="utf-8")
    log(f"  {key}: мест {len(data['places'])}, построек с лутом {len(loot_pos)}, "
        f"событий {len(data['events'])}, зон {len(data['areas'])}, спавнов {len(data['spawns'])}")


def all_maps():
    """Встроенные карты + найденные discover.py (встроенные описания главнее)."""
    maps = {}
    if FOUND.exists():
        for key, spec in json.loads(FOUND.read_text(encoding="utf-8")).items():
            spec = dict(spec)
            for k in ("sat", "paper", "config"):
                if spec.get(k):
                    spec[k] = tuple(spec[k])
            maps[key] = spec
    maps.update(MAPS)
    return maps


def scan():
    from discover import worlds
    log("поиск карт в игре и модах…")
    found = {}
    for key, spec in worlds(GAME, log=log):
        spec["objects"] = True
        spec["sea"] = spec.pop("has_ocean", True)
        spec["summer"] = key != "chernarus"
        found[key] = spec
    FOUND.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"найдено карт: {len(found)} → {FOUND.name}")
    return found


def write_index(maps):
    index = ROOT / "data" / "maps.js"
    present = [k for k in maps if (ROOT / "data" / f"{k}.js").exists()]
    index.write_text("window.DZ_MAPS = %s;\n" % json.dumps(
        [{"key": k, "title": maps[k]["title"]} for k in present], ensure_ascii=False),
        encoding="utf-8")


def build(key, spec, layers, only_data=False, objects=True):
    t0 = time.time()
    spec = dict(spec)
    spec["size"] = world_size(spec)
    log(f"{key}: данные ({spec['title']}, {spec['size']:.0f} м)")
    build_data(key, spec)
    if only_data:
        return
    world = None
    wrp = wrp_name(spec)
    if wrp and objects:
        log(f"{key}: объекты мира")
        world = World(pbo(spec["config"][0]).read(wrp), spec["size"], Geo(spec).mosaic, GAME,
                      spec.get("summer", False), SPRITES)
        log(f"  объектов {len(world.mi)}, моделей {world.n_models}, со своим видом сверху {len(world.sprites)}")
    for layer, q in layers:
        if spec.get(layer) and (GAME / spec[layer][0]).exists():
            log(f"{key}: слой {layer}")
            build_layer(key, spec, layer, q, world)
    log(f"{key}: собрано за {(time.time() - t0) / 60:.0f} мин")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--scan" in sys.argv:
        scan()
    maps = all_maps()
    if "--list" in sys.argv:
        for k, s in maps.items():
            done = (ROOT / "data" / f"{k}.js").exists()
            print(f"{k:14} {s['title']:24} {'собрана' if done else 'не собрана'}")
        return
    layers = [("sat", 78), ("paper", 85)]
    if "--paper" in sys.argv:
        layers = layers[1:]
    if "--sat" in sys.argv:
        layers = layers[:1]
    built = []
    for key in args or list(MAPS):
        spec = maps.get(key)
        if spec is None:
            log(f"{key}: такой карты нет (build_map.py --scan --list покажет найденные)")
            continue
        if not (GAME / spec["sat"][0]).exists():
            log(f"{key}: карты нет в игре, пропускаю")
            continue
        build(key, spec, layers, "--data" in sys.argv, "--no-objects" not in sys.argv)
        built.append(key)
    write_index(maps)
    log("готово: " + ", ".join(built))


if __name__ == "__main__":
    main()
