"""Объекты мира (здания, деревья, дороги, заборы, камни) из .wrp и их отрисовка поверх тайлов."""
import glob
import math
import re
import struct
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from dzfiles import Pbo

REC = 64  # байт на объект: флаги, 0, id, модель, 3×3 поворот с масштабом, позиция x, высота, z


# ---------------- чтение мира ----------------

def _model_list(data):
    for m in re.finditer(rb"[a-z0-9_]+\\[^\x00]{1,200}?\.p3d\x00", data):
        i = m.start()
        n = struct.unpack_from("<I", data, i - 4)[0]
        if not 10 < n < 100000:
            continue
        names, ok = [], True
        for _ in range(n):
            j = data.find(b"\x00", i, i + 260)
            s = data[i:j]
            if j < 0 or not s.endswith(b".p3d"):
                ok = False
                break
            names.append(s.decode("latin-1").lower())
            i = j + 1
        if ok:
            return names, i
    raise ValueError("в файле мира не найден список моделей")


def _classed(data, i):
    """Здания с классами: имя, модель, позиция — служат ориентиром для поиска основного списка."""
    n = struct.unpack_from("<I", data, i)[0]
    i += 4
    pos = []
    for _ in range(n):
        i = data.index(b"\x00", i) + 1
        i = data.index(b"\x00", i) + 1
        pos.append(data[i:i + 12])
        i += 20
    return pos, i


def read_world(data, size):
    """→ (имена моделей, индексы моделей [N], матрицы [N,9], позиции [N,3])."""
    names, i = _model_list(data)
    anchors, i = _classed(data, i)
    nm = len(names)

    def view(o, count):
        count = min(count, (len(data) - o) // REC)
        u = np.frombuffer(data, dtype="<u4", count=count * 16, offset=o).reshape(count, 16)
        f = u.view("<f4")
        ok = (u[:, 1] == 0) & (u[:, 3] < nm) & (u[:, 0] < 16) & np.isfinite(f[:, 13:16]).all(1)
        return u, f, ok

    def inside(f):
        return ((f[:, 13] >= -50) & (f[:, 13] <= size + 50) & (f[:, 15] >= -50) & (f[:, 15] <= size + 50)
                & (f[:, 14] > -500) & (f[:, 14] < 3000))

    for a in anchors[:50]:
        hit = data.find(a, i)
        if hit < 0:
            continue
        rs = hit - 52
        _, _, ok = view(rs, 2000)
        if ok[:1000].mean() < 0.99:
            continue
        back = (rs - i) // REC
        _, _, okb = view(rs - back * REC, back)
        bad = np.nonzero(~okb)[0]
        start = rs - (back - (bad[-1] + 1 if len(bad) else 0)) * REC
        u, f, ok = view(start, (len(data) - start) // REC)
        bad = np.nonzero(~ok)[0]
        end = bad[0] if len(bad) else len(ok)
        u, f = u[:end], f[:end]
        keep = inside(f)
        u, f = u[keep], f[keep]
        return names, u[:, 3].copy(), f[:, 4:13].copy(), f[:, 13:16].copy()
    raise ValueError("в файле мира не найден список объектов")


def odol_bbox(d):
    """Габариты модели (min, max) из заголовка ODOL."""
    if d[:4] != b"ODOL":
        return None
    n = struct.unpack_from("<I", d, 8)[0]
    if not 0 < n < 64:
        return None
    o = 12 + 4 * n + 48
    mn = struct.unpack_from("<3f", d, o)
    mx = struct.unpack_from("<3f", d, o + 12)
    if all(-500 < a <= b < 500 for a, b in zip(mn, mx)):
        return mn, mx
    return None


def model_index(game, ext=".p3d"):
    idx = {}
    for f in glob.glob(str(Path(game) / "Addons" / "*.pbo")) + glob.glob(str(Path(game) / "*" / "Addons" / "*.pbo")):
        try:
            p = Pbo(f)
        except Exception:
            continue
        pre = p.props.get("prefix", "").lower().strip("\\")
        for n in p.files:
            if n.endswith(ext):
                idx[(pre + "\\" + n) if pre else n] = (p, n)
    return idx


# ---------------- стили ----------------

CONIFER = ("picea", "pinus", "abies", "juniperus", "taxus", "pseudotsuga")
TREE_COLORS = {
    "betula": (196, 160, 58), "quercus": (110, 74, 40), "fagus": (140, 90, 42), "acer": (168, 86, 40),
    "alnus": (92, 104, 50), "sorbus": (156, 76, 40), "malus": (108, 118, 56), "prunus": (112, 92, 52),
    "pyrus": (110, 112, 54), "populus": (186, 160, 64), "salix": (122, 134, 58), "fraxinus": (138, 136, 62),
    "carpinus": (138, 104, 48), "tilia": (168, 144, 48), "larix": (164, 138, 58), "sambucus": (96, 100, 50),
    "crataegus": (120, 70, 44), "corylus": (130, 110, 50), "cornus": (130, 60, 44),
}
SUMMER = {  # Livonia — лето: лиственные зелёные, оттенок по породе
    "betula": (100, 124, 54), "quercus": (66, 92, 40), "fagus": (78, 106, 44), "acer": (86, 112, 44),
    "alnus": (64, 88, 42), "populus": (96, 120, 56), "salix": (102, 124, 60), "larix": (82, 108, 52),
}
SUMMER_DEFAULT = (76, 102, 46)
CONIFER_COLOR = (44, 60, 36)
TREE_DEFAULT = (112, 92, 48)
BUSH_COLOR = (82, 90, 46)
ROOFS = [(138, 143, 148), (150, 88, 66), (112, 116, 122), (163, 163, 155), (125, 92, 74), (94, 106, 112),
         (170, 120, 90), (120, 128, 118)]
ROAD_SAT = {"asf1": (108, 110, 112), "asf2": (116, 118, 120), "asf3": (124, 126, 128), "city": (122, 122, 122),
            "taxiway": (110, 112, 112), "grav": (150, 144, 128), "mud": (128, 112, 88),
            "path": (140, 126, 100), "side": (150, 150, 146), "panel": (140, 140, 134), "kr": (116, 118, 120),
            "bridge": (100, 100, 100)}
ROAD_PAPER = {"asf1": (232, 150, 62), "asf2": (240, 190, 80), "asf3": (250, 250, 250), "city": (250, 250, 250),
              "taxiway": (200, 200, 200), "grav": (226, 210, 170), "mud": (205, 180, 140),
              "path": (190, 160, 120), "side": (220, 220, 215), "panel": (200, 200, 195), "kr": (250, 250, 250),
              "bridge": (180, 180, 180)}

# виды: 1 хвойное, 2 лиственное, 3 куст, 4 здание, 5 забор, 6 дорога, 7 рельсы, 8 камень, 9 машина/обломок
SKIP = ("clutter", "\\signs\\", "furniture", "\\decal", "decal_", "\\water\\", "proxy", "\\lamps\\",
        "centerline", "tunnel_", "\\misc\\misc_", "grass_")


def _h(s):
    return zlib.crc32(s.encode())


def classify(path, bb, summer=False):
    name = path.rsplit("\\", 1)[-1][:-4]
    ex, ey, ez = (bb[1][k] - bb[0][k] for k in range(3))
    if "\\plants\\tree\\" in path or "\\plants_bliss\\tree\\" in path:
        if any(w in name for w in ("stump", "dead", "fallen", "trunk", "log")) and max(ex, ez) < 3:
            return None
        if any(c in name for c in CONIFER):
            return (1, CONIFER_COLOR)
        colors, default = (SUMMER, SUMMER_DEFAULT) if summer else (TREE_COLORS, TREE_DEFAULT)
        for sp, col in colors.items():
            if sp in name:
                return (2, col)
        return (2, default)
    if "\\plants\\bush\\" in path or "\\plants_bliss\\bush\\" in path:
        return (3, BUSH_COLOR)
    if any(s in path for s in SKIP):
        return None
    if "\\water\\" in path:
        return (11,) if max(ex, ez) >= 2.0 else None
    if "\\roads\\" in path:
        m = re.match(r"(asf\d|city|taxiway|grav|mud|quarry)(?:enoch)?_(\d+)(?: (\d+))?(konec)?$", name)
        if m:
            kind = "grav" if m.group(1) == "quarry" else m.group(1)
            return (6, kind, int(m.group(2)) if m.group(3) else 0, int(m.group(3) or 0))
        for pre, kind in (("path_", "path"), ("sidewalk", "side"), ("panel", "panel"), ("concrete_panel", "panel"),
                          ("kr_", "kr"), ("bridge", "bridge")):
            if name.startswith(pre):
                return (6, kind, 0, 0)
        return (6, "other", 0, 0)
    if "\\rocks" in path:
        return (8,) if max(ex, ez) > 1.5 else None
    if "\\rail\\" in path:
        return (7,) if "track" in name else (4, (90, 84, 78))
    if "\\walls\\" in path:
        if max(ex, ez) < 0.8:
            return None
        return (5,)
    if "\\wrecks\\" in path:
        return (9,)
    if "\\harbour\\pier_" in path or "\\dams\\" in path or "boathouse_pier" in name:
        if "crane" in name and "rails" not in name:
            return (4, (150, 120, 60))
        return (10, (120, 98, 72) if "wooden" in name or "boathouse" in name else (132, 132, 126))
    if "\\structures" in path:
        if any(s in path for s in ("\\power\\", "lamp", "\\rail\\misc\\", "pipe_small", "_staris", "_stairs")):
            return None
        if min(ex, ez) < 0.9 or "roadblock" in name or "hbarrier" in name or "fence" in name:
            return (5,) if max(ex, ez) >= 1.5 else None
        if max(ex, ez) < 2.0 or ey < 1.2:
            return None
        if "\\military\\" in path:
            pal = [(104, 110, 90), (120, 124, 104), (96, 100, 86)]
        elif "\\industrial\\" in path:
            pal = [(128, 132, 136), (110, 114, 118), (146, 140, 128), (122, 110, 100)]
        else:
            pal = ROOFS
        return (4, pal[_h(name) % len(pal)])
    return None


# ---------------- подготовка ----------------

class World:
    def __init__(self, wrp_bytes, size, mosaic, game, summer=False, sprite_cache=None):
        names, mi, rot, pos = read_world(wrp_bytes, size)
        self.size, self.k = size, mosaic / size
        idx = model_index(game)
        info = {}
        for k, n in enumerate(names):
            ref = idx.get(n)
            bb = odol_bbox(ref[0].read(ref[1])) if ref else None
            if bb:
                c = classify(n, bb, summer)
                if c:
                    info[k] = (c, bb)
        self.info = info
        keep = np.isin(mi, np.fromiter(info.keys(), dtype=mi.dtype))
        self.mi, self.rot, self.pos = mi[keep], rot[keep], pos[keep]
        kinds = np.zeros(len(names), dtype="u1")
        rad = np.zeros(len(names), dtype="f4")
        for m, (c, bb) in info.items():
            kinds[m] = c[0]
            rad[m] = math.hypot(max(abs(bb[0][0]), abs(bb[1][0])), max(abs(bb[0][2]), abs(bb[1][2])))
        self.kind = kinds[self.mi]
        scale = np.sqrt((self.rot[:, 0:3] ** 2).sum(1))
        self.rad = rad[self.mi] * np.maximum(scale, 0.3)
        self.n_models = len(info)
        self.sprites = {}
        if sprite_cache:
            from gpu_sprites import build
            want = {m: names[m] for m in info}
            got = build(sorted(set(want.values())), idx, game, sprite_cache)
            self.sprites = {m: got[n] for m, n in want.items() if n in got}
        self.set_level(256, 1)

    def _sprite_on(self, i, s, ox, oy, scale):
        """Спрайт модели объекта i, повёрнутый и сдвинутый в координаты холста → (RGBA, x, y) или None."""
        from gpu_sprites import PX
        spr, x0, z1 = self.sprites[self.mi[i]]
        r = self.rot[i]
        cx, cz = self.pos[i, 0], self.pos[i, 2]
        k = s / PX
        A, B, D, E = r[0] * k, -r[6] * k, -r[2] * k, r[8] * k
        C = (cx + x0 * r[0] + z1 * r[6]) * s - ox
        F = (self.size - cz - x0 * r[2] - z1 * r[8]) * s - oy
        w, h = spr.size
        xs = [C, C + A * w, C + B * h, C + A * w + B * h]
        ys = [F, F + D * w, F + E * h, F + D * w + E * h]
        bx, by = int(math.floor(min(xs))), int(math.floor(min(ys)))
        bw, bh = int(math.ceil(max(xs))) - bx + 1, int(math.ceil(max(ys))) - by + 1
        if bx >= scale or by >= scale or bx + bw <= 0 or by + bh <= 0:
            return None
        det = A * E - B * D
        if abs(det) < 1e-9:
            return None
        a, b, d, e = E / det, -B / det, -D / det, A / det
        c, f = a * (bx - C) + b * (by - F), d * (bx - C) + e * (by - F)
        im = spr.transform((bw, bh), Image.AFFINE, (a, b, c, d, e, f), resample=Image.BILINEAR)
        return im, bx, by

    @staticmethod
    def _flat(im):
        """Бумажный стиль: силуэт здания ровным серым с тёмным краем."""
        a = im.getchannel("A").point(lambda v: 255 if v > 96 else 0)
        out = Image.new("RGBA", im.size, (96, 92, 88, 0))
        out.putalpha(a)
        inner = a.filter(ImageFilter.MinFilter(3))
        edge = ImageChops.subtract(a, inner)
        out.paste((54, 51, 48, 255), (0, 0), edge)
        return out

    @staticmethod
    def _paste(dst, im, x, y, mask_only=None):
        """Наложить im в (x, y) с обрезкой по краям; mask_only — значение L для маски тени."""
        W, H = dst.size
        x0, y0 = max(0, -x), max(0, -y)
        x1, y1 = min(im.width, W - x), min(im.height, H - y)
        if x1 <= x0 or y1 <= y0:
            return
        part = im.crop((x0, y0, x1, y1))
        if mask_only is not None:
            dst.paste(mask_only, (x + x0, y + y0), part.getchannel("A").point(lambda v: 255 if v > 96 else 0))
        else:
            dst.alpha_composite(part, (x + x0, y + y0))

    def set_level(self, tile, f):
        """Разложить объекты по тайлам: tile — пикселей мозаики на тайл, f — во сколько раз тайл крупнее мозаики."""
        self.f = f
        self._bin(tile)

    def _bin(self, tile):
        """Объект попадает во все тайлы, которых касается."""
        px = self.pos[:, 0] * self.k
        py = (self.size - self.pos[:, 2]) * self.k
        r = self.rad * self.k + 2
        x0, x1 = ((px - r) // tile).astype(int), ((px + r) // tile).astype(int)
        y0, y1 = ((py - r) // tile).astype(int), ((py + r) // tile).astype(int)
        bins = {}
        single = (x0 == x1) & (y0 == y1)
        ids = np.nonzero(single)[0]
        keys = x0[ids] * 4096 + y0[ids]
        order = np.argsort(keys, kind="stable")
        ks, starts = np.unique(keys[order], return_index=True)
        for j, key in enumerate(ks):
            end = starts[j + 1] if j + 1 < len(starts) else len(order)
            bins[(int(key) // 4096, int(key) % 4096)] = list(ids[order[starts[j]:end]])
        for i in np.nonzero(~single)[0]:
            for tx in range(x0[i], x1[i] + 1):
                for ty in range(y0[i], y1[i] + 1):
                    bins.setdefault((tx, ty), []).append(i)
        self.bins = {k: np.sort(np.array(v)) for k, v in bins.items()}

    # ---------------- рисование ----------------

    def draw(self, tile, tx, ty, style, ss=2, tile_px=256):
        """Нарисовать объекты тайла (tx, ty) самого крупного уровня поверх картинки tile."""
        ids = self.bins.get((tx, ty))
        if ids is None or not len(ids):
            return tile
        W = tile_px * ss
        s = self.k * self.f * ss            # пикселей холста на метр
        ox, oy = tx * tile_px * ss, ty * tile_px * ss

        def to_px(x, z):
            return x * s - ox, (self.size - z) * s - oy

        def poly(i, lx0, lz0, lx1, lz1):
            r = self.rot[i]
            cx, cz = self.pos[i, 0], self.pos[i, 2]
            pts = []
            for lx, lz in ((lx0, lz0), (lx1, lz0), (lx1, lz1), (lx0, lz1)):
                wx = cx + lx * r[0] + lz * r[6]
                wz = cz + lx * r[2] + lz * r[8]
                pts.append(to_px(wx, wz))
            return pts

        def local(i, pts):
            r = self.rot[i]
            cx, cz = self.pos[i, 0], self.pos[i, 2]
            return [to_px(cx + lx * r[0] + lz * r[6], cz + lx * r[2] + lz * r[8]) for lx, lz in pts]

        paper = style == "paper"
        shadow = Image.new("L", (W, W), 0)
        sd = ImageDraw.Draw(shadow)
        ov = Image.new("RGBA", (W, W), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        roads, trees, bushes, houses, walls, rails, rocks, wrecks, flats, waters = [], [], [], [], [], [], [], [], [], []
        for i in ids:
            c, bb = self.info[self.mi[i]]
            {1: trees, 2: trees, 3: bushes, 4: houses, 5: walls, 6: roads, 7: rails, 8: rocks, 9: wrecks,
             10: flats, 11: waters}[c[0]].append((i, c, bb))

        # озёра, пруды и ручьи (под дорогами и мостами)
        for i, c, bb in waters:
            if not paper and self.mi[i] in self.sprites:
                p = self._sprite_on(i, s, ox, oy, W)
                if p is not None:
                    self._paste(ov, *p)
                continue
            mn, mx = bb
            d.polygon(poly(i, mn[0], mn[2], mx[0], mx[2]),
                      fill=(52, 98, 128, 210) if not paper else (168, 198, 222, 230))

        # дороги: на спутнике — родные модели .p3d, на бумаге — схема
        road_shapes = []
        for i, c, bb in roads:
            if not paper and self.mi[i] in self.sprites:
                p = self._sprite_on(i, s, ox, oy, W)
                if p is not None:
                    self._paste(ov, *p)
                continue
            kind, ang, rad = c[1], c[2], c[3]
            mn, mx = bb
            cxl, czl = (mn[0] + mx[0]) / 2, (mn[2] + mx[2]) / 2
            if kind in ROAD_SAT and ang >= 2 and rad:
                a = math.radians(ang)
                w = min(mx[0] - mn[0], 14.0)
                w = ROAD_W.get(kind, w)
                steps = max(3, int(ang / 4) + 2)
                pts = [(rad * (1 - math.cos(a * t / steps)), rad * math.sin(a * t / steps)) for t in range(steps + 1)]
                bx = (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2
                bz = (min(p[1] for p in pts) + max(p[1] for p in pts)) / 2
                pts = [(p[0] - bx + cxl, p[1] - bz + czl) for p in pts]
                road_shapes.append(("line", kind, local(i, pts), w))
            elif c[1] in ("side", "panel", "kr", "bridge", "other") or (mx[0] - mn[0]) > (mx[2] - mn[2]) * 0.8:
                road_shapes.append(("poly", kind, poly(i, mn[0], mn[2], mx[0], mx[2]), 0))
            else:
                w = ROAD_W.get(kind, mx[0] - mn[0])
                road_shapes.append(("line", kind, local(i, [(cxl, mn[2]), (cxl, mx[2])]), w))
        pal = ROAD_PAPER if paper else ROAD_SAT
        for kind_pass in (0, 1):
            for shp, kind, pts, w in road_shapes:
                col = pal.get(kind, (120, 120, 120))
                if kind_pass == 0:
                    edge = tuple(int(v * 0.55) for v in col) if paper else tuple(int(v * 0.7) for v in col)
                    if shp == "line":
                        d.line(pts, fill=edge + (255,), width=max(1, int((w + 1.2) * s)), joint="curve")
                    else:
                        d.polygon(pts, fill=edge + (255,))
                else:
                    if shp == "line":
                        d.line(pts, fill=col + (255,), width=max(1, int(w * s)), joint="curve")
                    else:
                        d.polygon(pts, fill=col + (255,), outline=None)
        for i, c, bb in flats:
            if not paper and self.mi[i] in self.sprites:
                p = self._sprite_on(i, s, ox, oy, W)
                if p is not None:
                    self._paste(ov, *p)
                continue
            mn, mx = bb
            col = c[1] if not paper else ((200, 186, 160) if c[1][0] - c[1][2] > 20 else (204, 204, 198))
            d.polygon(poly(i, mn[0], mn[2], mx[0], mx[2]), fill=col + (255,),
                      outline=tuple(int(v * 0.7) for v in col) + (255,))
        for i, c, bb in rails:
            if not paper and self.mi[i] in self.sprites:
                p = self._sprite_on(i, s, ox, oy, W)
                if p is not None:
                    self._paste(ov, *p)
                continue
            mn, mx = bb
            cxl = (mn[0] + mx[0]) / 2
            d.line(local(i, [(cxl, mn[2]), (cxl, mx[2])]), fill=(70, 60, 52, 255) if not paper else (60, 60, 60, 255),
                   width=max(1, int(1.6 * s)))
        for i, c, bb in rocks:
            if not paper and self.mi[i] in self.sprites:
                p = self._sprite_on(i, s, ox, oy, W)
                if p is not None:
                    self._paste(ov, *p)
                continue
            mn, mx = bb
            cxl, czl = (mn[0] + mx[0]) / 2, (mn[2] + mx[2]) / 2
            rx, rz = (mx[0] - mn[0]) / 2 * 0.85, (mx[2] - mn[2]) / 2 * 0.85
            pts = local(i, [(cxl + rx * math.cos(t), czl + rz * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 10)[:-1]])
            d.polygon(pts, fill=(124, 120, 112, 255) if not paper else (170, 165, 155, 255), outline=(84, 80, 74, 255))
        # деревья и кусты: на спутнике — родные модели .p3d с тенью, на бумаге — зелёные круги
        tree_draw = []
        tree_sprites = []
        for i, c, bb in trees + bushes:
            if not paper and self.mi[i] in self.sprites:
                p = self._sprite_on(i, s, ox, oy, W)
                if p is not None:
                    off = max(1, int(round((1.2 if c[0] != 3 else 0.4) * s)))
                    self._paste(shadow, p[0], p[1] + off, p[2] + off, mask_only=140)
                    tree_sprites.append(p)
                continue
            px, py = to_px(self.pos[i, 0], self.pos[i, 2])
            r = max(self.rad[i] * 0.55, 0.8 if c[0] == 3 else 1.4) * s
            if c[0] != 3:
                r = min(r, 7.5 * s)
            else:
                r = min(r, 2.5 * s)
            tree_draw.append((px, py, r, c))
        if paper:
            for px, py, r, c in tree_draw:
                col = (170, 205, 150) if c[0] != 3 else (190, 215, 170)
                d.ellipse((px - r * 1.15, py - r * 1.15, px + r * 1.15, py + r * 1.15), fill=col + (255,))
        else:
            sh = 0.35
            for px, py, r, c in tree_draw:
                sd.ellipse((px - r + r * sh, py - r + r * sh, px + r + r * sh, py + r + r * sh), fill=150)
        # здания: по возможности — вид сверху на настоящую модель
        placed = {}
        for i, c, bb in houses + wrecks:
            if self.mi[i] in self.sprites:
                p = self._sprite_on(i, s, ox, oy, W)
                if p is not None:
                    if paper:
                        p = (self._flat(p[0]), p[1], p[2])
                    placed[i] = p
                    continue
                if self.mi[i] in self.sprites:
                    placed[i] = None
        for i, c, bb in houses + wrecks:
            mn, mx = bb
            if not paper:
                hgt = min(max(mx[1] - mn[1], 2.0), 14.0)
                off = int(round(hgt * 0.35 * s * 0.7))
                if i in placed:
                    if placed[i] is not None:
                        im, x, y = placed[i]
                        self._paste(shadow, im, x + off, y + off, mask_only=170)
                    continue
                pts = poly(i, mn[0], mn[2], mx[0], mx[2])
                sd.polygon([(x + off, y + off) for x, y in pts], fill=170)
        ov_shadow = Image.new("RGBA", (W, W), (12, 16, 10, 0))
        ov_shadow.putalpha(shadow)
        base = Image.alpha_composite(Image.new("RGBA", (W, W), (0, 0, 0, 0)), ov_shadow) if not paper else None
        if not paper:
            for p in tree_sprites:
                self._paste(ov, *p)
            for px, py, r, c in tree_draw:
                col = c[1]
                h = _h(f"{px:.0f}{py:.0f}") % 21 - 10
                col = tuple(max(0, min(255, v + h)) for v in col)
                dark = tuple(int(v * 0.62) for v in col)
                light = tuple(min(255, int(v * 1.22 + 10)) for v in col)
                d.ellipse((px - r, py - r, px + r, py + r), fill=col + (255,), outline=dark + (255,),
                          width=max(1, int(r * 0.18)))
                hr = r * 0.45
                d.ellipse((px - r * 0.35 - hr, py - r * 0.35 - hr, px - r * 0.35 + hr, py - r * 0.35 + hr),
                          fill=light + (255,))
        for i, c, bb in walls:
            if not paper and self.mi[i] in self.sprites:
                p = self._sprite_on(i, s, ox, oy, W)
                if p is not None:
                    self._paste(ov, *p)
                continue
            mn, mx = bb
            ex, ez = mx[0] - mn[0], mx[2] - mn[2]
            if ex >= ez:
                zc = (mn[2] + mx[2]) / 2
                pts = local(i, [(mn[0], zc), (mx[0], zc)])
            else:
                xc = (mn[0] + mx[0]) / 2
                pts = local(i, [(xc, mn[2]), (xc, mx[2])])
            d.line(pts, fill=(62, 58, 52, 255) if not paper else (110, 110, 110, 255), width=max(1, int(0.7 * s)))
        for i, c, bb in houses + wrecks:
            mn, mx = bb
            if i in placed:
                if placed[i] is not None:
                    self._paste(ov, *placed[i])
                continue
            pts = poly(i, mn[0], mn[2], mx[0], mx[2])
            if c[0] == 9:
                col = (70, 70, 66) if not paper else (120, 120, 120)
            else:
                col = c[1] if not paper else (96, 92, 88)
            dark = tuple(int(v * 0.55) for v in col)
            d.polygon(pts, fill=col + (255,), outline=dark + (255,))
            if not paper and c[0] == 4:
                # конёк крыши — светлая полоса по длинной оси
                ex, ez = mx[0] - mn[0], mx[2] - mn[2]
                cx_, cz_ = (mn[0] + mx[0]) / 2, (mn[2] + mx[2]) / 2
                ridge = [(mn[0] + ex * 0.08, cz_), (mx[0] - ex * 0.08, cz_)] if ex >= ez else \
                        [(cx_, mn[2] + ez * 0.08), (cx_, mx[2] - ez * 0.08)]
                light = tuple(min(255, int(v * 1.18 + 8)) for v in col)
                d.line(local(i, ridge), fill=light + (255,), width=max(1, int(0.5 * s)))
        if base is not None:
            ov = Image.alpha_composite(base, ov)
        ov = ov.resize((tile_px, tile_px), Image.LANCZOS)
        return Image.alpha_composite(tile.convert("RGBA"), ov).convert("RGB")


ROAD_W = {"asf1": 9.0, "asf2": 8.0, "asf3": 7.0, "city": 8.0, "taxiway": 14.0, "grav": 6.0, "mud": 4.5, "path": 2.0}
