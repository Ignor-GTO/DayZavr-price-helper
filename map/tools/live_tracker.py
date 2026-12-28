#!/usr/bin/env python3
"""
DayZ Live GPS Tracker — считывает 100-метровую сетку координат с мини-карты
в правой части экрана (только захват экрана через mss, без чтения памяти игры)
и отдаёт текущую позицию {x, z, heading} на http://127.0.0.1:8765/pos.

Запуск:
  py -3 map/tools/live_tracker.py          # обычный запуск (при первом запуске предложит выделить мини-карту)
  py -3 map/tools/live_tracker.py --select # заново выделить область мини-карты
"""
import argparse
import asyncio
import functools
import json
import math
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import mss
import base64
import zlib

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import winocr

ROOT = Path(__file__).resolve().parent
CFG_PATH = ROOT / "live_tracker.json"
DEFAULT_PORT = 28765
WORLD_SIZE = 15360.0  # Чернарусь (Chernarusplus)

STATE = {
    "ok": False,
    "x": None,
    "z": None,
    "heading": None,
    "facing": False,      # True: heading прочитан по стрелке игрока, а не посчитан по пути
    "cell_px": None,
    "ts": 0.0,
    "err": "Ожидание мини-карты...",
}
STATE_LOCK = threading.Lock()


def select_region_gui() -> dict:
    """Прозрачный оверлей на весь экран: зажми ЛКМ и обведи квадрат мини-карты."""
    import tkinter as tk

    root = tk.Tk()
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.30)
    root.configure(bg="black")
    root.config(cursor="cross")

    canvas = tk.Canvas(root, bg="black", highlightthickness=0)
    canvas.pack(fill="both", expand=True)

    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    canvas.create_text(
        sw // 2, 48,
        text="Обведи мышкой квадрат МИНИ-КАРТЫ в игре (Esc — отмена)",
        fill="#00ff88", font=("Segoe UI", 18, "bold"),
    )

    box = {"x0": 0, "y0": 0, "x1": 0, "y1": 0, "rect": None, "done": False}

    def on_down(e):
        box["x0"], box["y0"] = e.x, e.y
        if box["rect"]:
            canvas.delete(box["rect"])
        box["rect"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="#00ff88", width=2)

    def on_move(e):
        if box["rect"]:
            canvas.coords(box["rect"], box["x0"], box["y0"], e.x, e.y)

    def on_up(e):
        box["x1"], box["y1"] = e.x, e.y
        box["done"] = True
        root.destroy()

    def on_esc(_e):
        root.destroy()

    canvas.bind("<ButtonPress-1>", on_down)
    canvas.bind("<B1-Motion>", on_move)
    canvas.bind("<ButtonRelease-1>", on_up)
    root.bind("<Escape>", on_esc)
    root.mainloop()

    if not box["done"]:
        raise SystemExit("Выделение отменено.")
    left = min(box["x0"], box["x1"])
    top = min(box["y0"], box["y1"])
    width = abs(box["x1"] - box["x0"])
    height = abs(box["y1"] - box["y0"])
    if width < 60 or height < 60:
        raise SystemExit("Слишком маленькая область — попробуй ещё раз.")
    return {"left": int(left), "top": int(top), "width": int(width), "height": int(height)}


def load_or_select_region(force_select: bool) -> dict:
    if not force_select and CFG_PATH.exists():
        try:
            cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
            if all(k in cfg for k in ("left", "top", "width", "height")):
                return cfg
        except Exception:
            pass
    print("Выдели область мини-карты на экране...")
    cfg = select_region_gui()
    CFG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print(f"Сохранено в {CFG_PATH}: {cfg}")
    return cfg


def fix_digits(s: str) -> str:
    return (
        s.strip()
        .replace("O", "0").replace("o", "0")
        .replace("I", "1").replace("l", "1")
        .replace("B", "8").replace("S", "5")
    )


async def ocr_strip(strip: Image.Image, scale: int = 3):
    w, h = strip.size
    up = strip.resize((w * scale, h * scale), Image.LANCZOS)
    res = await winocr.recognize_pil(up, lang="en")
    found = []
    for line in res.lines:
        for word in line.words:
            txt = fix_digits(word.text)
            if re.fullmatch(r"\d{3}", txt):
                val = int(txt)
                if 0 <= val <= 160:
                    r = word.bounding_rect
                    found.append((val, (r.x + r.width / 2) / scale, (r.y + r.height / 2) / scale))
    return found



# Шаблоны цифр мини-карты: контраст min(R,G,B) минус локальный фон.
# Нужны, когда подписи серые на яркой воде и Windows OCR их не видит.
_TMPL_BLOB = "eNpVVEt7mzoQ/S/d3ixw6t7S5QziIWzjCINjOV8XNjgCO/fS1J8D5NdXDzAqC2D0OHPm6GheXpyH2ePDbPbwBdSDcxH1UHlCBXkdmbFSfWhV6CVe2sgxqlfIxw/VXOoPYbsHaCpoTRRUAkJ0hjl4JQDHYNjppY7Czoa5ky/HKV50EG403p5iHhAPaoUXtv6R9rQe9m+//Hx4mSny7sDdK5GZuT7JxFV+y5VHk4TNYX0uQkDeqaLUgmVdjJxanw2FEOoNY7fVOEtW++EvTTSkytPOtSwthImn4UBxebSFJBteSyFroqfpJVRJNjCKZoqsGjss/XYK/B68KZoPBwJGFHYPMErv4gJJxZ03oHOwsEVUMeanbKf5eKym6Ara86WKFPmvNvnALynLfhAmdKLzE1C5DOUJWJBZs7GifWKVRj+5IkKQQbc+84+xEgQuVc4fgU1rCaGBhXNYSRyvc4fJvJLvz3XtbsmGzZc6P/u1JnyWdKu78nNN3hlsoBJ5q7e7fKmsdCTXtduoMkeG2FBpP5O8ukoXc6MYqn/YBeaMdZaQ5UrRU4TFNuiuJyKA+dBS7ERBWjpmKshUmB9N4xD0cCf7zVY69veEXfg/SeUa3wml0ihNkVvKxIltFi934rr9WKOx0Prs3EBcZytT6NnckeaG1hb0/nLfacE0znAKQkW/nz6LQyD9HZulzRMRjwk4d/L//qU08orW7L/YKFUqd5NKCobM8h47Wkl50Dq7MHWeVBDhdSctIb12AR/bpcF0M8Bm3FNKpY/E2C6MWgZRZySm6UU3KyIoo6lrFO/hlYJ7J/vdUprYnmNRcuOz7rB7DiQAlDE6zGPi+ny5TIsCzCztMGv9af/bZSqQdGIxYf/mpJggtt+ohbHbTkG6DZoJMIgPZLpbz4q8ayuN5/xrkhXfdSJS/FJji4wrT36YPY1qbW/DTRJKStpra9Tm0vjvi5q/U/WP9D2QX/9TnRcdKxbyyKvxJsYbAXHHjdMytpYt7xYyvlhIsyqEJYHbsnfoqPQPiyzK1nKinp+aY9LZX6kkHnTOIJhsn1jg0BKkXKvn8QLJDhOFQifeRkytc8owLXjYtUOL82NpO6vzULvNHYm5wAvs+Kvu6yj+j+u8wna8gD//AIvh9Wk="
_TEMPLATES = None


def _digit_templates():
    global _TEMPLATES
    if _TEMPLATES is None:
        raw = json.loads(zlib.decompress(base64.b64decode(_TMPL_BLOB)))
        items = []
        for digit, height, width, payload in raw:
            arr = np.frombuffer(base64.b64decode(payload), dtype=np.uint8).reshape(height, width)
            items.append((int(digit), arr.astype(np.float32)))
        _TEMPLATES = items
    return _TEMPLATES


def _minimap_feat(im: Image.Image) -> np.ndarray:
    rgb = np.asarray(im.convert("RGB"))
    mn = rgb.min(axis=2).astype(np.float32)
    bg = np.asarray(
        Image.fromarray(np.clip(mn, 0, 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(3))
    ).astype(np.float32)
    return np.clip(mn - bg, 0, None)


def _window_sum(img: np.ndarray, th: int, tw: int) -> np.ndarray:
    ii = np.pad(img, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    return ii[th:, tw:] - ii[:-th, tw:] - ii[th:, :-tw] + ii[:-th, :-tw]


def _fast_len(n: int) -> int:
    """Ближайшая длина из множителей 2, 3 и 5: на ней FFT считается в разы быстрее."""
    while True:
        m = n
        for k in (2, 3, 5):
            while m % k == 0:
                m //= k
        if m == 1:
            return n
        n += 1


_TMPL_FFT = {}


class _Band:
    """Полоса мини-карты. Её FFT считается один раз, а не заново для каждой цифры."""

    def __init__(self, img: np.ndarray, templates):
        self.img = img
        self.shape = (
            _fast_len(img.shape[0] + max(t.shape[0] for _, t in templates) - 1),
            _fast_len(img.shape[1] + max(t.shape[1] for _, t in templates) - 1),
        )
        self.fft = np.fft.rfft2(img, s=self.shape)
        self.sq = img * img
        self.dev = {}

    def match(self, tmpl: np.ndarray) -> np.ndarray:
        img = self.img
        th, tw = tmpl.shape
        if img.shape[0] < th or img.shape[1] < tw:
            return np.zeros((0, 0), np.float32)
        key = (id(tmpl), self.shape)
        cached = _TMPL_FFT.get(key)
        if cached is None:
            t = tmpl - float(tmpl.mean())
            # сам шаблон храним рядом, чтобы его id не достался другому массиву
            cached = (tmpl, float(np.sqrt((t * t).sum())), np.fft.rfft2(t[::-1, ::-1], s=self.shape))
            if len(_TMPL_FFT) > 400:
                _TMPL_FFT.clear()
            _TMPL_FFT[key] = cached
        _, tn, tf = cached
        if tn < 1e-6:
            return np.zeros((img.shape[0] - th + 1, img.shape[1] - tw + 1), np.float32)
        corr = np.fft.irfft2(self.fft * tf, s=self.shape)[th - 1:img.shape[0], tw - 1:img.shape[1]]
        dev = self.dev.get((th, tw))
        if dev is None:
            total = _window_sum(img, th, tw)
            var = np.maximum(_window_sum(self.sq, th, tw) - total * total / (th * tw), 1e-4)
            dev = self.dev[(th, tw)] = np.sqrt(var)
        return (corr / (dev * tn)).astype(np.float32)


def _digit_patch(feat: np.ndarray, cx: float, cy: float, tmpl: np.ndarray):
    th, tw = tmpl.shape
    x = int(round(cx - tw / 2.0))
    y = int(round(cy - th / 2.0))
    if x < 0 or y < 0 or y + th > feat.shape[0] or x + tw > feat.shape[1]:
        return None
    return feat[y:y + th, x:x + tw]


def _looks_like_six(feat: np.ndarray, cx: float, cy: float, tmpl: np.ndarray) -> bool | None:
    """У 6 слева внизу есть штрих чаши, у 5 этот угол пустой."""
    patch = _digit_patch(feat, cx, cy, tmpl)
    if patch is None or patch.size == 0:
        return None
    ink = patch > max(8.0, float(np.median(patch)) + 3.0)
    h, w = ink.shape
    left_lower = float(ink[h // 2:, :max(1, w // 3)].mean())
    return left_lower >= 0.42


def _band_peaks(feat: np.ndarray, templates, thr: float = 0.76):
    """Лучшее совпадение цифры в каждой точке полосы и локальные максимумы."""
    best = None
    maps = []
    tmpl_by_digit = {d: tmpl for d, tmpl in templates}
    band = _Band(feat, templates)
    for d, tmpl in templates:
        matched = band.match(tmpl)
        if matched.size == 0:
            continue
        maps.append((d, tmpl.shape, matched))
        if best is None:
            best = matched.copy()
            continue
        h = min(best.shape[0], matched.shape[0])
        w = min(best.shape[1], matched.shape[1])
        np.maximum(best[:h, :w], matched[:h, :w], out=best[:h, :w])
    if best is None:
        return []
    h, w = best.shape
    peaks = []
    if h >= 3 and w >= 3:
        core = best[1:-1, 1:-1]
        local = core >= thr
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                local &= core + 1e-6 >= best[1 + dy:h - 1 + dy, 1 + dx:w - 1 + dx]
        ys, xs_ = np.nonzero(local)
        for y, x in zip(ys.tolist(), xs_.tolist()):
            yy, xx = y + 1, x + 1
            # Какая это цифра и что на втором месте, узнаём только в найденных точках.
            score = second = -1.0
            d = other = -1
            size = (0, 0)
            for dig, shape, m in maps:
                if yy >= m.shape[0] or xx >= m.shape[1]:
                    continue
                v = float(m[yy, xx])
                if v > score:
                    second, other = score, d
                    score, d, size = v, dig, shape
                elif v > second:
                    second, other = v, dig
            cx = xx + size[1] / 2.0
            cy = yy + size[0] / 2.0
            # 5 и 6 на мини-карте почти одинаково похожи: без проверки чаши 063 читается как 053.
            if {d, other} == {5, 6} and score - second < 0.06:
                six = _looks_like_six(feat, cx, cy, tmpl_by_digit.get(6, tmpl_by_digit.get(5)))
                if six is True:
                    d = 6
                elif six is False:
                    d = 5
            peaks.append((cx, cy, d, score))
    peaks.sort(key=lambda p: p[3], reverse=True)
    kept = []
    for peak in peaks:
        if any(abs(peak[0] - k[0]) <= 4.0 and abs(peak[1] - k[1]) <= 4.0 for k in kept):
            continue
        kept.append(peak)
    return kept


def _assemble_labels(peaks, scale: float):
    pitch_lo = 7.0 * scale
    pitch_hi = 14.5 * scale
    # По X, а не по Y: у одной подписи цифры чуть плавают по высоте, и сортировка по Y
    # ставила вторую цифру раньше первой. Тогда «077» не собиралась.
    ordered = sorted(peaks, key=lambda p: (p[0], p[1]))
    used = [False] * len(ordered)
    labels = []
    for i, first in enumerate(ordered):
        if used[i]:
            continue
        group = [i]
        last = first
        for j in range(i + 1, len(ordered)):
            if used[j]:
                continue
            cand = ordered[j]
            if abs(cand[1] - first[1]) > 2.4 * scale:
                continue
            dx = cand[0] - last[0]
            if pitch_lo <= dx <= pitch_hi:
                group.append(j)
                last = cand
            if len(group) == 3:
                break
        if len(group) != 3:
            continue
        digits = [ordered[k][2] for k in group]
        scores = [ordered[k][3] for k in group]
        if min(scores) < 0.74:
            continue
        value = digits[0] * 100 + digits[1] * 10 + digits[2]
        if not (0 <= value <= 160):
            continue
        cx = sum(ordered[k][0] for k in group) / 3.0
        cy = sum(ordered[k][1] for k in group) / 3.0
        labels.append((value, cx, cy))
        for k in group:
            used[k] = True
    return labels


def _labels_at_scale(feat: np.ndarray, templates, scale: float):
    h, w = feat.shape
    band_h = max(48, int(round(h * 0.20)))
    band_w = max(58, int(round(w * 0.22)))
    bands = (
        (0, 0, feat[:band_h, :]),
        (0, h - band_h, feat[h - band_h:, :]),
        (0, 0, feat[:, :band_w]),
        (w - band_w, 0, feat[:, w - band_w:]),
    )
    found = []
    seen = set()
    sides = []
    for ox, oy, band in bands:
        peaks = _band_peaks(band, templates)
        shifted = [(cx + ox, cy + oy, d, s) for cx, cy, d, s in peaks]
        side = []
        for value, cx, cy in _assemble_labels(shifted, scale):
            key = (value, round(cx), round(cy))
            if key in seen:
                continue
            seen.add(key)
            found.append((value, cx, cy))
            side.append((value, cx, cy))
        sides.append(side)
    # Левый и правый столбик чистим отдельно: иначе 053 слева затирает верную 063 справа.
    xs, ys = [], []
    for side, kind in zip(sides, ("x", "x", "y", "y")):
        cleaned = _clean_axis([(value, cx if kind == "x" else cy) for value, cx, cy in side])
        if kind == "x":
            xs.extend(cleaned)
        else:
            ys.extend(cleaned)
    if xs or ys:
        return _clean_axis(xs), _clean_axis(ys)
    return _split_axes(found, w, h)


def _split_axes(found, w, h):
    """X — подписи одного ряда сверху или снизу. Y — столбик слева или справа.
    Одинокая подпись в углу относится к столбику, если рядом есть другие боковые."""
    xs, ys = [], []
    for value, cx, cy in found:
        row = [p for p in found if abs(p[2] - cy) <= 6 and abs(p[1] - cx) > 20]
        col = [p for p in found if abs(p[1] - cx) <= 8 and abs(p[2] - cy) > 20]
        near_tb = cy <= h * 0.18 or cy >= h * 0.82
        near_side = cx <= w * 0.20 or cx >= w * 0.80
        if row and near_tb:
            xs.append((value, cx))
        elif col and near_side:
            ys.append((value, cy))
        elif near_tb and not near_side:
            xs.append((value, cx))
        elif near_side:
            ys.append((value, cy))
    # одна и та же подпись могла попасть и в ряд, и в столбик
    xs = _clean_axis(xs)
    ys = _clean_axis(ys)
    return xs, ys


def _clean_axis(pts):
    """Оставляет подписи, которые растут вместе с координатой на экране. Сбой чтения иначе уводит метку на сотни метров."""
    ordered = sorted(pts, key=lambda p: p[1])
    uniq = []
    for value, pos in ordered:
        if uniq and abs(pos - uniq[-1][1]) < 12 and value == uniq[-1][0]:
            continue
        uniq.append((value, pos))
    if len(uniq) <= 1:
        return uniq
    best = []
    for i, (value, pos) in enumerate(uniq):
        chain = [(value, pos)]
        for other_v, other_p in uniq[i + 1:]:
            dv = other_v - chain[-1][0]
            dp = other_p - chain[-1][1]
            if dv in (1, 2) and dp > 10:
                chain.append((other_v, other_p))
        if len(chain) > len(best):
            best = chain
    return best if len(best) >= 2 else uniq[:1]


DIGIT_SCALES = (1.0, 0.85, 1.15, 1.30)
_SCALED = {}


def _scaled_templates(scale: float):
    if scale == 1.0:
        return _digit_templates()
    if scale not in _SCALED:
        scaled = []
        for digit, arr in _digit_templates():
            nh = max(8, int(round(arr.shape[0] * scale)))
            nw = max(4, int(round(arr.shape[1] * scale)))
            im_t = Image.fromarray(arr.astype(np.uint8)).resize((nw, nh), Image.BILINEAR)
            scaled.append((digit, np.asarray(im_t).astype(np.float32)))
        _SCALED[scale] = scaled
    return _SCALED[scale]


class ScanPlan:
    """Сколько искать на кадре. Обычно хватает одного прохода с масштабом, который уже подошёл.
    Полный поиск (все масштабы и OCR) нужен редко: при запуске и когда подписи перестали читаться."""

    WAIT = (1.0, 2.0, 4.0)

    def __init__(self):
        self.scale = DIGIT_SCALES[0]
        self.deep = True         # на этом кадре искать всеми способами
        self.next_deep = 0.0
        self.fails = 0
        self.used_ocr = False    # подписи этого кадра прочитал только OCR
        self.keep_ocr = False    # OCR помог в прошлый раз, шаблоны не справляются

    def begin(self, now: float):
        self.used_ocr = False
        self.deep = self.keep_ocr or now >= self.next_deep

    def done(self, now: float, ok: bool):
        if ok:
            self.fails = 0
            self.keep_ocr = self.used_ocr
            self.next_deep = now
        elif self.deep:
            self.keep_ocr = False
            self.next_deep = now + self.WAIT[min(self.fails, len(self.WAIT) - 1)]
            self.fails += 1


def read_template_labels(im: Image.Image, plan: ScanPlan | None = None):
    """Читает трёхзначные подписи сетки по краям мини-карты.
    Возвращает (xs, ys): xs = [(значение, x центра)], ys = [(значение, y центра)]."""
    feat = _minimap_feat(im)
    # Высота выделенной области не всегда совпадает с масштабом шрифта, поэтому масштаб подбираем.
    first = plan.scale if plan else DIGIT_SCALES[0]
    scales = [first]
    if plan is None or plan.deep:
        scales += [k for k in DIGIT_SCALES if k != first]
    for scale in scales:
        xs, ys = _labels_at_scale(feat, _scaled_templates(scale), scale)
        if xs or ys:
            if plan and xs and ys:
                plan.scale = scale
            return xs, ys
    return [], []


async def parse_minimap(im: Image.Image, cached_cell_px: float | None, prev=None, center=None,
                        plan: ScanPlan | None = None):
    w, h = im.size
    xs, ys = read_template_labels(im, plan)
    if (not xs or not ys) and (plan is None or plan.deep):
        bw = max(54, int(w * 0.22))
        bh = max(28, int(h * 0.11))

        # OCR только по тем краям, которых не хватает.
        # Левую и правую полосы обрезаем по [bh .. h-bh], чтобы угловые X-цифры (043/044) не попадали в Y
        need_x, need_y = not xs, not ys
        if need_x:
            top_f, bot_f = await asyncio.gather(
                ocr_strip(im.crop((0, 0, w, bh))),
                ocr_strip(im.crop((0, h - bh, w, h))),
            )
            xs = _clean_axis([(v, x) for v, x, _ in top_f + bot_f])
        if need_y:
            left_f, right_f = await asyncio.gather(
                ocr_strip(im.crop((0, bh, bw, h - bh))),
                ocr_strip(im.crop((w - bw, bh, w, h - bh))),
            )
            ys = _clean_axis([(v, y + bh) for v, _, y in left_f + right_f])
        if plan and ((need_x and xs) or (need_y and ys)):
            plan.used_ocr = True

    # Размер клетки берём из соседних подписей. Если масштаб мини-карты сменили,
    # новый размер принимаем только когда несколько промежутков согласны между собой.
    cells = []
    fresh = []
    for pts in (xs, ys):
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                dv = pts[j][0] - pts[i][0]
                dp = pts[j][1] - pts[i][1]
                if abs(dv) in (1, 2) and abs(dp) > 10:
                    c = dp / dv
                    if 25.0 < c < 300.0:
                        fresh.append(c)
                        if not cached_cell_px or abs(c - cached_cell_px) < cached_cell_px * 0.15:
                            cells.append(c)

    if cells:
        cell_px = float(np.median(cells))
    elif fresh and (len(fresh) >= 2 or not cached_cell_px or abs(float(np.median(fresh)) - cached_cell_px) > cached_cell_px * 0.15):
        # Масштаб мини-карты сменили: старый размер клетки держать нельзя, иначе метка съезжает с дороги.
        if len(fresh) == 1 or max(fresh) - min(fresh) < float(np.median(fresh)) * 0.12:
            cell_px = float(np.median(fresh))
        else:
            cell_px = cached_cell_px
    else:
        cell_px = cached_cell_px
    if not cell_px or (not xs and not ys):
        return None, None, cell_px, 0

    cx, cy = center if center else (w / 2.0, h / 2.0)
    X = Z = None
    qx = qy = 0
    if xs:
        x_vals = [(v + 0.5 + (cx - px) / cell_px) * 100.0 for v, px in xs]
        X, qx = consensus(x_vals, prev[0] if prev else None)
        if not (0 <= X <= WORLD_SIZE):
            X, qx = None, 0
    if ys:
        y_vals = [(v + 0.5 + (cy - py) / cell_px) * 100.0 for v, py in ys]
        Yg, qy = consensus(y_vals, (WORLD_SIZE - prev[1]) if prev else None)
        Z = WORLD_SIZE - Yg
        if not (0 <= Z <= WORLD_SIZE):
            Z, qy = None, 0
    return X, Z, cell_px, min(qx, qy)


def grab_padded(sct, region: dict, pad: int = 16):
    """Берёт мини-карту с запасом по краям: выбранная область часто срезает подписи сетки."""
    mon = sct.monitors[1]
    cx = region["left"] + region["width"] / 2.0
    cy = region["top"] + region["height"] / 2.0
    left = int(round(cx - region["width"] / 2.0 - pad))
    top = int(round(cy - region["height"] / 2.0 - pad))
    right = int(round(cx + region["width"] / 2.0 + pad))
    bottom = int(round(cy + region["height"] / 2.0 + pad))
    left = max(mon["left"], left)
    top = max(mon["top"], top)
    right = min(mon["left"] + mon["width"], right)
    bottom = min(mon["top"] + mon["height"], bottom)
    box = {"left": left, "top": top, "width": max(40, right - left), "height": max(40, bottom - top)}
    raw = sct.grab(box)
    im = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    return im, (cx - left, cy - top)


def center_gray(im: Image.Image) -> np.ndarray:
    """Центральная область мини-карты (128x128 float32) для быстрого трекинга сдвига."""
    w, h = im.size
    crop = im.crop((int(w * 0.15), int(h * 0.15), int(w * 0.85), int(h * 0.85)))
    g = np.asarray(crop.convert("L").resize((128, 128), Image.BILINEAR), dtype=np.float32)
    g -= g.mean()
    # Маскируем центр (иконку игрока в самом центре), чтобы она не мешала корреляции
    g[54:74, 54:74] = 0.0
    return g


def estimate_shift_px(prev_g: np.ndarray, cur_g: np.ndarray, orig_w: int, orig_h: int):
    """2D FFT фазовая корреляция: возвращает сдвиг карты (dx_px, dy_px) в исходных пикселях."""
    f1 = np.fft.rfft2(prev_g)
    f2 = np.fft.rfft2(cur_g)
    cc = f1 * np.conj(f2)
    mag = np.abs(cc)
    cc /= np.where(mag > 1e-6, mag, 1.0)
    corr = np.fft.irfft2(cc, s=prev_g.shape)
    iy, ix = np.unravel_index(np.argmax(corr), corr.shape)
    peak = float(corr[iy, ix])
    if peak < 0.08:
        return None
    if ix > 64: ix -= 128
    if iy > 64: iy -= 128
    # Переводим из 128x128 (70% мини-карты) обратно в пиксели исходной мини-карты
    sx = (orig_w * 0.70) / 128.0
    sy = (orig_h * 0.70) / 128.0
    return ix * sx, iy * sy


def _marker_masks(arr, cx, cy):
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    radius = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    scale = min(w, h) / 305.0
    core = radius <= 8.0 * scale
    ring = (radius >= 7.0 * scale) & (radius <= 18.0 * scale)
    outer = (radius >= 24.0 * scale) & (radius <= 40.0 * scale)
    return core, ring, outer, scale


def minimap_marker_center(im: Image.Image, center=None):
    """Центр значка игрока. На светлой городской мини-карте кольцо почти не отличается яркостью от дороги."""
    arr = np.asarray(im.convert("RGB"))
    h, w = arr.shape[:2]
    if h < 40 or w < 40:
        return None
    cx, cy = center if center else ((w - 1) / 2.0, (h - 1) / 2.0)
    r = arr[:, :, 0].astype(np.int16)
    g = arr[:, :, 1].astype(np.int16)
    b = arr[:, :, 2].astype(np.int16)
    orange = (r > 150) & (r > g + 15) & (r > b + 25) & (g > 60)
    y0, y1 = max(0, int(cy - 28)), min(h, int(cy + 29))
    x0, x1 = max(0, int(cx - 28)), min(w, int(cx + 29))
    ys, xs = np.where(orange[y0:y1, x0:x1])
    if len(xs) < 12:
        return None
    mx, my = float(xs.mean() + x0), float(ys.mean() + y0)
    if (mx - cx) ** 2 + (my - cy) ** 2 > 18.0 ** 2:
        return None
    return mx, my


_ARROW_N = 48         # сторона нормированного вырезка со стрелкой
_ARROW_R = 21.0       # радиус кольца в нём
_ARROW_STEP = 3       # шаг перебора углов, градусов


@functools.lru_cache(maxsize=1)
def _arrow_templates():
    """Стрелка игрока под всеми углами: яркий контур, полупрозрачная заливка. 0° смотрит вверх (север)."""
    k, c = 4, _ARROW_N / 2.0
    yy, xx = np.mgrid[0:_ARROW_N, 0:_ARROW_N] + 0.5
    disk = np.hypot(xx - c, yy - c) < _ARROW_R * 0.76
    shape = ((0.0, 0.62), (140.0, 0.65), (180.0, 0.17), (220.0, 0.65))   # угол от носа, доля радиуса кольца
    rows = []
    for deg in range(0, 360, _ARROW_STEP):
        pts = [((c + math.sin(math.radians(deg + a)) * r * _ARROW_R) * k,
                (c - math.cos(math.radians(deg + a)) * r * _ARROW_R) * k) for a, r in shape]
        im = Image.new("L", (_ARROW_N * k, _ARROW_N * k), 0)
        d = ImageDraw.Draw(im)
        d.polygon(pts, fill=150)
        d.line(pts + pts[:2], fill=255, width=int(1.9 * k), joint="curve")
        v = np.asarray(im.resize((_ARROW_N, _ARROW_N), Image.Resampling.BOX), dtype=np.float32)[disk]
        v = v - v.mean()
        rows.append(v / np.linalg.norm(v))
    return disk, np.stack(rows)


def marker_heading(im: Image.Image, center=None) -> tuple[float | None, float]:
    """Куда повёрнут игрок: угол стрелки внутри кольца на мини-карте и уверенность 0..1.
    Стрелка верна и на месте, и задним ходом, а курс по пройденному пути там врёт."""
    arr = np.asarray(im.convert("RGB")).astype(np.float32)
    h, w = arr.shape[:2]
    cx, cy = center if center else ((w - 1) / 2.0, (h - 1) / 2.0)
    x0, y0 = int(cx) - 30, int(cy) - 30
    if x0 < 0 or y0 < 0 or x0 + 61 > w or y0 + 61 > h:
        return None, 0.0
    cut = arr[y0:y0 + 61, x0:x0 + 61]
    warm = np.clip(cut[:, :, 0] - cut[:, :, 2], 0, 255)
    # Кольцо ищем перебором центра и радиуса: по нему узнаём и масштаб значка
    yy, xx = np.mgrid[0:61, 0:61]
    best = (0.0, cx - x0, cy - y0, 0.0)
    for step, reach in ((2, 4), (1, 1)):          # сначала грубо, затем вокруг лучшего
        _, bx, by, _ = best
        for ry in range(-reach, reach + 1, step):
            for rx in range(-reach, reach + 1, step):
                px, py = bx + rx, by + ry
                rad = (np.hypot(xx - px, yy - py) * 2 + 0.5).astype(int).ravel()
                prof = np.bincount(rad, warm.ravel(), 64)[:52] / np.maximum(np.bincount(rad, minlength=64)[:52], 1)
                i = int(np.argmax(prof[16:44])) + 16
                if prof[i] > best[0]:
                    best = (float(prof[i]), px, py, i / 2.0)
    ring, px, py, rr = best
    if ring < 90.0:
        return None, 0.0
    disk, rows = _arrow_templates()
    src = Image.fromarray(warm)
    k = rr / _ARROW_R
    half = _ARROW_N / 2.0 * k
    views = []
    for oy in (-1.0, -0.5, 0.0, 0.5, 1.0):
        for ox in (-1.0, -0.5, 0.0, 0.5, 1.0):
            left, top = px + 0.5 + ox - half, py + 0.5 + oy - half
            v = np.asarray(src.transform((_ARROW_N, _ARROW_N), Image.Transform.AFFINE,
                                         (k, 0, left, 0, k, top), Image.Resampling.BILINEAR))[disk]
            v = v - v.mean()
            views.append(v / max(1e-6, float(np.linalg.norm(v))))
    score = (np.stack(views) @ rows.T).max(axis=0)
    i = int(np.argmax(score))
    a, b, c = score[i - 1], score[i], score[(i + 1) % len(score)]
    den = a - 2 * b + c
    shift = 0.5 * (a - c) / den if abs(den) > 1e-9 else 0.0
    deg = (i + shift) * _ARROW_STEP % 360.0
    return float(deg), float(b)


class Facing:
    """Последнее надёжное направление стрелки. Неуверенное чтение берём, только если оно рядом с прошлым."""

    def __init__(self):
        self.deg = None
        self.at = 0.0

    def update(self, deg: float | None, conf: float, now: float) -> float | None:
        if self.deg is not None and now - self.at > 1.5:
            self.deg = None
        if deg is not None:
            near = self.deg is not None and abs((deg - self.deg + 540.0) % 360.0 - 180.0) <= 40.0
            if conf >= 0.72 or (conf >= 0.55 and near):
                self.deg, self.at = deg, now
        return self.deg


def has_minimap_marker(im: Image.Image, center=None) -> bool:
    """На мини-карте значок игрока всегда в центре. На большой карте его там нет."""
    if minimap_marker_center(im, center) is not None:
        return True
    arr = np.asarray(im.convert("RGB")).astype(np.float32)
    h, w = arr.shape[:2]
    if h < 40 or w < 40:
        return False
    cx, cy = center if center else ((w - 1) / 2.0, (h - 1) / 2.0)
    core, ring, outer, _scale = _marker_masks(arr, cx, cy)
    if not ring.any() or not outer.any():
        return False
    bright = arr.mean(axis=2)
    sat = arr.max(axis=2) - arr.min(axis=2)
    ring_bright = float(bright[ring].mean())
    outer_bright = float(bright[outer].mean())
    ring_sat = float(sat[ring].mean())
    outer_sat = float(sat[outer].mean())
    colored = ring_sat >= 60.0 and ring_sat > outer_sat + 28.0
    pale = ring_bright >= 80.0 and ring_bright > outer_bright + 24.0
    return colored or pale


def accept_minimap_fix(x, z, quality, last_x, last_z):
    """Одна подпись на ось ошибается минимум на 100 м. Такой скачок не принимаем.
    Пока позиции ещё нет, для старта нужны хотя бы две согласные подписи."""
    if x is None or z is None:
        return None, None
    if quality >= 2:
        return x, z
    if quality >= 1 and last_x is not None and math.hypot(x - last_x, z - last_z) <= 40.0:
        return x, z
    return None, None


def consensus(vals, near):
    """Самая большая группа согласных значений (±25 м). При равенстве — ближайшая к прошлой позиции.
    Один неверно прочитанный ярлык (023 -> 028) уводит на 100+ м и в группу не попадает."""
    best, best_n, best_d = None, 0, float("inf")
    for v in vals:
        group = [u for u in vals if abs(u - v) <= 25.0]
        n = len(group)
        m = float(np.median(group))
        d = abs(m - near) if near is not None else 0.0
        if n > best_n or (n == best_n and d < best_d):
            best, best_n, best_d = m, n, d
    return best, best_n


MAX_SPEED = 45.0      # м/с — быстрее в DayZ не ездят (~160 км/ч)
JUMP_CONFIRM = 2      # два согласных кадра достаточно, чтобы снова поймать позицию после карты


_OCR_DIGITS = str.maketrans({"З": "3", "з": "3", "б": "6", "Б": "6", "О": "0", "о": "0", "O": "0", "o": "0"})


def _fit_square(value: float, low: float) -> float | None:
    """Подгоняет координату под квадрат [low .. low+100]. Тысячи берём из квадрата:
    первую цифру OCR теряет чаще всего. Если не сходятся и сотни, чтению не верим."""
    for k in range(int(WORLD_SIZE // 1000) + 1):
        cand = value % 1000 + k * 1000
        if low - 5.0 <= cand <= low + 105.0 and 0.0 <= cand <= WORLD_SIZE:
            return cand
    return None


def parse_coord_line(txt: str) -> tuple[float | None, float | None]:
    """Достаёт пару координат из строки большой карты «Я 3 735 · 8 956   кв. 37 · 064».
    Квадрат справа — контрольная сумма: без него или при несовпадении координаты не берём.
    Иначе «3 735», прочитанное как «З 735», ставило метку на X=735, за три километра от игрока."""
    text = (txt or "").replace("\n", " ").translate(_OCR_DIGITS)
    m = re.search(
        r"(\d(?:\s*\d){0,4})\s*[·•.]\s*(\d(?:\s*\d){0,4})"
        r"\s*(?:кв|KB|KV|кB)\s*\.?\s*(\d{1,3})\s*[·•.]?\s*(\d{3})(?!\d)",
        text, re.IGNORECASE)
    if not m:
        return None, None
    fx, fz, qx, qy = (float(re.sub(r"\s+", "", g)) for g in m.groups())
    x = _fit_square(fx, qx * 100.0)
    z = _fit_square(fz, WORLD_SIZE - (qy + 1) * 100.0)
    if x is None or z is None:
        return None, None
    return x, z


async def read_fullmap_line(im: Image.Image) -> tuple[float | None, float | None]:
    """Русский OCR путает 3 и З, английский — буквы. Второй способ нужен, только если первый не сошёлся."""
    for lang, k in (("ru", 2), ("en", 2), ("ru", 1)):
        up = im.resize((im.width * k, im.height * k), Image.Resampling.BICUBIC) if k > 1 else im
        res = await winocr.recognize_pil(up, lang)
        x, z = parse_coord_line(res.text or "")
        if x is not None:
            return x, z
        if len(re.findall(r"\d{3}", res.text or "")) < 2:
            break  # строки координат на экране нет, остальные способы её не найдут
    return None, None


async def parse_fullmap_coords(sct) -> tuple[float | None, float | None]:
    """Когда в игре открыта большая карта (мини-карта скрыта), читает строку «Я 5 772 · 6 159» внизу по центру."""
    try:
        mon = sct.monitors[1]
        box = {
            "left": mon["left"] + int(mon["width"] * 0.18),
            "top": mon["top"] + int(mon["height"] * 0.86),
            "width": int(mon["width"] * 0.64),
            "height": int(mon["height"] * 0.13),
        }
        raw = sct.grab(box)
        im = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        return await read_fullmap_line(im)
    except Exception:
        return None, None


# ---------- координаты курсора на большой карте ----------
# Под строкой игрока игра пишет «КУРСОР 7 569 · 2 042   1,1 км от вас».

_SEP = "·•.,-–—:;*"
_CURSOR_LABEL = re.compile(r"^[кkxхcс][уyu][рp][сcs][оo0][рp]", re.IGNORECASE)


def _ocr_rows(res) -> list[list[tuple[float, float, float, float, str]]]:
    """Слова OCR, разложенные по строкам сверху вниз и слева направо: (x0, x1, cy, h, текст).
    Сам OCR перемешивает строки подвала карты, поэтому порядок берём по положению слов."""
    words = []
    for line in res.lines:
        for wd in line.words:
            r = wd.bounding_rect
            words.append((r.x, r.x + r.width, r.y + r.height / 2, r.height, wd.text))
    words.sort(key=lambda w: w[2])
    rows: list[list] = []
    for w in words:
        if rows:
            row = rows[-1]
            cy = sum(v[2] for v in row) / len(row)
            hh = max(v[3] for v in row)
            if abs(w[2] - cy) <= max(hh, w[3]) * 0.6:
                row.append(w)
                continue
        rows.append([w])
    for row in rows:
        row.sort(key=lambda w: w[0])
    return rows


def _row_text(row) -> str:
    return " ".join(w[4] for w in row)


def _num_word(text: str) -> str | None:
    """Слово из цифр и разделителей, иначе None."""
    t = text.translate(_OCR_DIGITS).replace("I", "1").replace("l", "1").replace("|", "1")
    if t and all(ch.isdigit() or ch in _SEP for ch in t):
        return t
    return None


def _coord_side(groups: list[str]) -> float | None:
    if len(groups) == 1 and 1 <= len(groups[0]) <= 5:
        v = float(groups[0])
    elif len(groups) == 2 and 1 <= len(groups[0]) <= 2 and len(groups[1]) == 3:
        v = float(groups[0] + groups[1])
    else:
        return None
    return v if 0.0 <= v <= WORLD_SIZE else None


def _player_row(row, loose: bool = False) -> tuple[float, float] | None:
    """Строка игрока. Разделитель OCR иногда читает как «-» или теряет, проверка по квадрату остаётся.
    loose — OCR потерял и «кв.»: так читаем, только если ниже уже видна подпись «КУРСОР»."""
    text = _row_text(row)
    x, z = parse_coord_line(text)
    if x is not None:
        return x, z
    t = text.translate(_OCR_DIGITS)
    m = re.search(r"(\d[\d\s·•.,\-–—]*?)\s*(?:кв|KB|KV|кB)\s*\.?\s*(\d{1,3})\s*[·•.,\-–—]?\s*(\d{3})(?!\d)",
                  t, re.IGNORECASE)
    if m:
        body, qx, qy = m.group(1), float(m.group(2)), float(m.group(3))
    elif loose:
        # Квадрат стоит отдельно справа от координат
        hh = max(w[3] for w in row)
        cut = None
        for i in range(1, len(row)):
            if row[i][0] - row[i - 1][1] > hh * 1.2:
                q = re.match(r"(?:[^\d\s]{1,3}\s*)?(\d{1,3})\s*[·•.,\-–—]?\s*(\d{3})(?!\d)",
                             _row_text(row[i:i + 4]).translate(_OCR_DIGITS).strip())
                if q:
                    cut = i
                    break
        if cut is None:
            return None
        body = " ".join(n for n in (_num_word(w[4]) for w in row[:cut]) if n)
        qx, qy = float(q.group(1)), float(q.group(2))
    else:
        return None
    segs = [s.split() for s in re.split(r"[·•.,\-–—]+", body) if s.strip()]
    pairs = []
    if len(segs) == 2:
        pairs.append((segs[0], segs[1]))
    elif len(segs) == 1:
        gs = segs[0]
        pairs += [(gs[:k], gs[k:]) for k in range(1, len(gs))]
    found = set()
    for a, b in pairs:
        fa, fb = _coord_side(a), _coord_side(b)
        if fa is None or fb is None:
            continue
        x = _fit_square(fa, qx * 100.0)
        z = _fit_square(fb, WORLD_SIZE - (qy + 1) * 100.0)
        if x is not None and z is not None:
            found.add((x, z))
    return found.pop() if len(found) == 1 else None


def _parse_distance(text: str) -> tuple[float, float] | None:
    """«1,1 км от вас» или «320 м от вас» → (метры, допуск)."""
    t = re.sub(r"^[лЛlI|]", "1", text.strip())
    t = re.sub(r"^(\d+\s*[,.]\s*)[лЛlI|]", r"\g<1>1", t)
    t = re.sub(r"^(\d) (\d\s*[,.]\s*\d\s*[кkКK][мmМM])", r"\1\2", t)
    m = re.match(r"(\d{1,4})(?:\s*[,.]\s*(\d))?\s*([кkКK]?[мmМM])", t)
    if not m:
        return None
    whole, frac, unit = m.groups()
    if len(unit) == 2:
        val = float(whole) * 1000 + (float(frac) * 100 if frac else 0)
        return val, (120.0 if frac else 550.0)
    return float(whole), 15.0


def parse_cursor_row(row, me: tuple[float, float], check: bool = True) -> tuple[tuple[float, float] | None, bool]:
    """Координаты курсора из строки подвала. Второе значение — сошлись ли они с расстоянием «от вас»."""
    start = None
    row = list(row)
    for i, w in enumerate(row):
        if _CURSOR_LABEL.match(w[4]):
            row = row[i:]
            break
    for i, w in enumerate(row):
        txt = w[4]
        lab = _CURSOR_LABEL.match(txt)
        if lab and len(txt) > lab.end():
            rest = _num_word(txt[lab.end():])
            if rest:
                row = [(w[0], w[1], w[2], w[3], rest)] + list(row[i + 1:])
                start = 0
                break
            continue
        nw = _num_word(txt)
        if nw and any(ch.isdigit() for ch in nw):
            start = i
            break
    if start is None:
        return None, False

    hh = max(w[3] for w in row)
    parts: list[str] = []
    end = start
    prev = None
    for i in range(start, len(row)):
        w = row[i]
        nw = _num_word(w[4])
        if nw is None:
            break
        digits = sum(ch.isdigit() for p in parts for ch in p)
        # Между парой координат и расстоянием промежуток шире, чем внутри пары
        if prev is not None and digits >= 4 and w[0] - prev[1] > hh * 1.3:
            break
        if "," in nw and digits >= 4:
            break
        parts.append(nw)
        prev = w
        end = i + 1
    tail = " ".join(w[4] for w in row[end:])
    dist = _parse_distance(tail)

    def candidates(ps):
        s = " ".join(ps)
        segs = [g for g in re.split(r"[·•.,\-–—:;*]+", s) if g.strip()]
        out = []
        if len(segs) == 2:
            a, b = (_coord_side(g.split()) for g in segs)
            if a is not None and b is not None:
                out.append((a, b))
        elif len(segs) == 1:
            gs = segs[0].split()
            for k in range(1, len(gs)):
                a, b = _coord_side(gs[:k]), _coord_side(gs[k:])
                if a is not None and b is not None:
                    out.append((a, b))
        return out

    cands = candidates(parts)
    # Расстояние могло прилипнуть к координатам: «… 2 042 2 км»
    if not cands and len(parts) > 1 and dist is None:
        d2 = _parse_distance(" ".join([parts[-1], tail]))
        c2 = candidates(parts[:-1])
        if d2 and c2:
            cands, dist = c2, d2
    if not cands:
        return None, False

    if dist is None or not check:
        return (cands[0], False) if len(cands) == 1 else (None, False)

    want, tol = dist
    ok = [c for c in cands if abs(math.hypot(c[0] - me[0], c[1] - me[1]) - want) <= tol]
    if len(ok) == 1:
        return ok[0], True
    if ok:
        return None, False
    # OCR мог потерять первую цифру: подбираем тысячи по расстоянию
    fixed = set()
    for a, b in cands:
        for k in range(1, int(WORLD_SIZE // 1000) + 1):
            for na, nb in ((a + k * 1000, b), (a, b + k * 1000)):
                if (na != a and a >= 1000) or (nb != b and b >= 1000):
                    continue
                if na <= WORLD_SIZE and nb <= WORLD_SIZE and \
                        abs(math.hypot(na - me[0], nb - me[1]) - want) <= tol:
                    fixed.add((na, nb))
    if len(fixed) == 1:
        return fixed.pop(), True
    return None, False


def cursor_box(rect) -> dict:
    """Подвал большой карты в окне игры (x, y, ширина, высота)."""
    x, y, w, h = rect
    return {"left": x + int(w * 0.25), "top": y + int(h * 0.88),
            "width": int(w * 0.60), "height": h - int(h * 0.88)}


def _footer(im: Image.Image) -> Image.Image:
    """Оставляет тёмную полосу подвала внизу снимка, чтобы подписи карты не мешали OCR."""
    g = np.asarray(im.convert("L"))
    med = np.median(g, axis=1)
    top = len(med)
    while top > 0 and med[top - 1] < 40:
        top -= 1
    if len(med) - top < max(12, len(med) * 0.15):
        return im
    return im.crop((0, top, im.width, im.height))


async def read_cursor_coords(im: Image.Image, game_h: int = 1080):
    """Читает подвал большой карты. Возвращает (игрок, курсор).
    Игрок None — карта закрыта. Курсор None — карта открыта, но строку курсора не разобрать."""
    im = _footer(im)
    base = max(1.0, min(4.0, 2160.0 / max(game_h, 1)))
    me = None
    seen: list[tuple[float, float]] = []
    doubt: list[tuple[float, float]] = []   # не сошлись с расстоянием: верим, только если прочитаны дважды
    early: list = []
    for n, (lang, k) in enumerate((("ru", base), ("en", base), ("ru", base * 1.5), ("en", base * 1.5))):
        up = im.resize((int(im.width * k), int(im.height * k)), Image.Resampling.BICUBIC)
        try:
            res = await winocr.recognize_pil(up, lang)
        except Exception:
            continue
        rows = _ocr_rows(res)
        cur = None
        for i, row in enumerate(rows):
            below = rows[i + 1] if i + 1 < len(rows) else []
            got = _player_row(row, loose=any(_CURSOR_LABEL.match(w[4]) for w in below))
            if got is None:
                continue
            me = got
            cy = sum(w[2] for w in row) / len(row)
            hh = max(w[3] for w in row)
            # По краям подвала свои подписи: берём только то, что под строкой игрока
            kv = next((w for w in row if re.match(r"(?:кв|KB|KV|кB)", w[4], re.IGNORECASE)), None)
            mid = kv[0] if kv else (row[0][0] + row[-1][1]) / 2
            left, right = mid - hh * 28, mid + hh * 20
            for nxt in rows[i + 1:]:
                ny = sum(w[2] for w in nxt) / len(nxt)
                if ny - cy > hh * 3.5:
                    break
                near = [w for w in nxt if left <= w[0] <= right]
                if near:
                    cur = near
                    break
            break
        if cur is None and me is not None and rows:
            # Строка игрока в этом проходе не сошлась: курсор — нижняя строка подвала
            if any(_CURSOR_LABEL.match(w[4]) for w in rows[-1]) and _player_row(rows[-1]) is None:
                cur = rows[-1]
        if me is None:
            if n == 0 and len(re.findall(r"\d{3}", res.text or "")) < 2:
                return None, None
            if rows and any(_CURSOR_LABEL.match(w[4]) for w in rows[-1]):
                early.append(rows[-1])
            continue
        todo, early = early + ([cur] if cur else []), []
        for row in todo:
            pos, sure = parse_cursor_row(row, me)
            if pos is None:
                raw, _ = parse_cursor_row(row, me, check=False)
                if raw is not None and min(raw) >= 1000:
                    if raw in doubt:
                        return me, raw
                    doubt.append(raw)
                continue
            if sure or pos in seen:
                return me, pos
            seen.append(pos)
    if me is None and early:
        # Строку игрока не разобрать, но подпись «КУРСОР» есть: берём свежую точку GPS
        with STATE_LOCK:
            st = dict(STATE)
        if st["ok"] and st["x"] is not None and time.time() - st["ts"] < 10:
            me = (st["x"], st["z"])
            for row in early:
                pos, sure = parse_cursor_row(row, me)
                if pos is None:
                    continue
                if sure or pos in seen:
                    return me, pos
                seen.append(pos)
    if me is not None and len(seen) == 1 and min(seen[0]) >= 1000:
        return me, seen[0]
    return me, None


def saved_cell(region: dict) -> float | None:
    cell = region.get("cell")
    return float(cell) if isinstance(cell, (int, float)) and 25.0 < cell < 300.0 else None


def remember_cell(region: dict, cell: float) -> None:
    """Масштаб мини-карты хранится рядом с её областью. В городе видна одна подпись на ось,
    по ней размер клетки не узнать, и без него метка стояла бы на месте."""
    old = saved_cell(region)
    if old and abs(old - cell) < old * 0.02:
        return
    region["cell"] = round(cell, 1)
    try:
        cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
        cfg["cell"] = region["cell"]
        CFG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass


async def tracker_loop(region: dict, interval: float):
    cached_cell = saved_cell(region)
    last_x = last_z = None
    hdg_x = hdg_z = None
    last_t = 0.0
    heading = None
    pending_h = None
    jump_buf = []  # кандидаты на прыжок: [(x, z)]
    first_buf = []  # первые точки после включения, пока они не подтвердили друг друга
    prev_gray = None
    hist = []  # последние точки для скорости: [(t, x, z)]
    plan = ScanPlan()
    face = Facing()
    full_at = 0.0         # когда снова читать строку большой карты
    lost_at = None        # с какого момента позиция не читается

    with mss.MSS() as sct:
        while True:
            t0 = time.perf_counter()
            try:
                im, player = grab_padded(sct, region)
                cur_gray = center_gray(im)
                prev = (last_x, last_z) if last_x is not None else None
                found = minimap_marker_center(im, player)
                if found is not None:
                    player = found
                marker = found is not None or has_minimap_marker(im, player)
                facing = face.update(*(marker_heading(im, player) if marker else (None, 0.0)), t0)
                with STATE_LOCK:
                    STATE["facing"] = facing is not None
                    if facing is not None:
                        STATE["heading"] = round(facing, 1)
                # Один разбор на кадр. Раньше неудачный кадр разбирался дважды с тем же результатом.
                plan.begin(t0)
                x, z, cell, quality = await parse_minimap(im, cached_cell, prev, player, plan)
                raw_x, raw_z = x, z
                x, z = accept_minimap_fix(x, z, quality, last_x, last_z)
                # Значок на светлой мини-карте иногда не узнаётся. Тогда сетке верим,
                # только если она читается рядом с прошлой точкой.
                if x is not None and not marker and last_x is not None:
                    gap = max(0.2, t0 - last_t) if last_t else 0.35
                    if math.hypot(x - last_x, z - last_z) <= MAX_SPEED * gap + 20.0:
                        marker = True
                    else:
                        x = z = None
                plan.done(t0, x is not None)
                if cell and (x is not None or marker):
                    if cached_cell is None or abs(cell - cached_cell) > cached_cell * 0.15:
                        cached_cell = cell
                    else:
                        cached_cell = cached_cell * 0.8 + cell * 0.2
                    if x is not None and quality >= 2:
                        remember_cell(region, cached_cell)

                # В городе часто читается только одна ось. Она держит метку на месте,
                # а вторую досчитаем по сдвигу картинки. Ошибка подписи — от 100 м, её отсекает порог.
                part_x = part_z = None
                if x is None and marker and last_x is not None:
                    if raw_x is not None and abs(raw_x - last_x) <= 40.0:
                        part_x = raw_x
                    if raw_z is not None and abs(raw_z - last_z) <= 40.0:
                        part_z = raw_z

                # Большая карта прячет мини-карту. Координаты берём из строки внизу экрана.
                # Если строки там нет, проверяем реже.
                if x is None and t0 >= full_at:
                    fx, fz = await parse_fullmap_coords(sct)
                    if fx is not None and fz is not None:
                        x, z = fx, fz
                        quality = 2
                    else:
                        full_at = t0 + 0.7

                # Если цифры сетки пропали, карту всё ещё можно вести по сдвигу картинки.
                if marker and (x is None or z is None) and last_x is not None and cached_cell and prev_gray is not None:
                    sh = estimate_shift_px(prev_gray, cur_gray, im.size[0], im.size[1])
                    if sh is not None:
                        dx_m = sh[0] / cached_cell * 100.0
                        dz_m = -sh[1] / cached_cell * 100.0
                        step = MAX_SPEED * max(0.2, t0 - last_t) + 8.0
                        if abs(dx_m) < step and abs(dz_m) < step:
                            if x is None: x = part_x if part_x is not None else last_x + dx_m
                            if z is None: z = part_z if part_z is not None else last_z + dz_m
                prev_gray = cur_gray if marker else None

                # Первую точку сверить не с чем: одна ошибка чтения ставила метку в чужой угол карты.
                # Ждём, пока соседние кадры сойдутся.
                if x is not None and z is not None and last_x is None:
                    if first_buf and math.hypot(x - first_buf[-1][0], z - first_buf[-1][1]) > 40.0:
                        first_buf = []
                    first_buf.append((x, z))
                    if len(first_buf) < (2 if quality >= 2 else 3):
                        await asyncio.sleep(max(0.05, interval - (time.perf_counter() - t0)))
                        continue

                if x is not None and z is not None:
                    speed = 0.0
                    if last_x is not None:
                        dist = math.hypot(x - last_x, z - last_z)
                        # За один кадр машина не уезжает на 40 м. Большой скачок принимаем
                        # только если следующая точка его подтверждает, иначе метка улетает в лес.
                        if dist > 40.0:
                            # Физически невозможный скачок: ждём подтверждения несколькими кадрами подряд
                            if jump_buf and math.hypot(x - jump_buf[-1][0], z - jump_buf[-1][1]) > 25.0:
                                jump_buf = []
                            jump_buf.append((x, z))
                            if len(jump_buf) < JUMP_CONFIRM:
                                await asyncio.sleep(max(0.05, interval - (time.perf_counter() - t0)))
                                continue
                            jump_buf = []
                            heading = None
                            pending_h = None
                            hdg_x, hdg_z = x, z
                            hist = []
                        else:
                            jump_buf = []
                            if dist < 6.0:
                                # мелкое дрожание OCR сглаживаем
                                x = last_x * 0.5 + x * 0.5
                                z = last_z * 0.5 + z * 0.5
                            hist.append((t0, x, z))
                            hist = [p for p in hist if t0 - p[0] <= 1.6]
                            moved = math.hypot(x - hist[0][1], z - hist[0][2]) if hist else 0.0
                            span = max(0.2, t0 - hist[0][0]) if hist else 0.2
                            speed = moved / span
                            if hdg_x is None:
                                hdg_x, hdg_z = x, z
                            elif speed >= 2.4 and math.hypot(x - hdg_x, z - hdg_z) >= 32.0:
                                # 0° = Север (+Z), 90° = Восток (+X). База 32 м и порог скорости
                                # не дают курсу дёргаться от мелкого руля и шума OCR.
                                raw_h = (math.degrees(math.atan2(x - hdg_x, z - hdg_z)) + 360.0) % 360.0
                                if heading is None:
                                    heading = raw_h
                                    pending_h = None
                                else:
                                    diff = ((raw_h - heading + 540.0) % 360.0) - 180.0
                                    if abs(diff) > 35.0:
                                        if pending_h is not None and abs(((raw_h - pending_h + 540.0) % 360.0) - 180.0) < 18.0:
                                            heading = raw_h
                                            pending_h = None
                                        else:
                                            pending_h = raw_h
                                    else:
                                        pending_h = None
                                        heading = (heading + diff * 0.22 + 360.0) % 360.0
                                hdg_x, hdg_z = x, z
                    last_x, last_z, last_t = x, z, t0
                    shown = facing if facing is not None else heading
                    with STATE_LOCK:
                        STATE.update({
                            "ok": True,
                            "x": round(x, 1),
                            "z": round(z, 1),
                            "heading": round(shown, 1) if shown is not None else None,
                            "speed": round(speed, 2) if last_x is not None else 0,
                            "cell_px": round(cached_cell, 1) if cached_cell else None,
                            "ts": time.time(),
                            "err": None,
                        })
                    h_str = f"  курс {shown:5.1f}°" if shown is not None else ""
                    print(f"\r[GPS] X={x:7.1f}  Z={z:7.1f}{h_str}  ({(time.perf_counter()-t0)*1000:4.0f} мс)   ", end="", flush=True)
            except Exception as e:
                with STATE_LOCK:
                    STATE["err"] = str(e)
            now = time.perf_counter()
            fresh = last_t == t0
            lost_at = None if fresh else (lost_at or now)
            # Мини-карты давно нет (меню, загрузка): опрашиваем вдвое реже.
            pause = interval * 2 if lost_at and now - lost_at > 5.0 else interval
            await asyncio.sleep(max(0.05, pause - (now - t0)))


class GpsHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path.split("?")[0] == "/pos":
            with STATE_LOCK:
                payload = dict(STATE)
            payload["age"] = round(time.time() - payload["ts"], 2) if payload["ts"] else None
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


def main():
    ap = argparse.ArgumentParser(description="DayZ Live GPS Tracker")
    ap.add_argument("--select", action="store_true", help="Выделить область мини-карты заново")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="Порт локального сервера (по умолчанию 8765)")
    ap.add_argument("--hz", type=float, default=3.0, help="Частота опроса в Гц (по умолчанию 3)")
    args = ap.parse_args()

    region = load_or_select_region(args.select)
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), GpsHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Live GPS запущен: http://127.0.0.1:{args.port}/pos")
    print("Нажми на карте кнопку '📡 Live GPS'. Для смены области: --select. Ctrl+C — выход.")
    try:
        asyncio.run(tracker_loop(region, 1.0 / max(0.5, args.hz)))
    except KeyboardInterrupt:
        print("\nОстановлено.")


if __name__ == "__main__":
    main()
