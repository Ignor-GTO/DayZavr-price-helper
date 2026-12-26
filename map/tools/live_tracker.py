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
from PIL import Image, ImageFilter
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
_TMPL_BLOB = "eNpVVN16ojAQfZfebi+w6+7SyxkSIKjYoLiN/XpR0Qa0u7TrZwGffvMDmnIBTDKZOXPmZJ6evNvR3e1odHsD+sGxjDsoA6mNvIrt2lZ/WFkYlyCr1RozHuqhkd7LaG82a4C6hMZaYSkhQq/fg1cCsAn7k0Hm6djLfm9H1TrDgzGihYm3ZpiHJIBKx4saumEdq/rzq5vn26eRBu/32IMtcrvXpUt5VN/tLGBpyscw3xcRoGh1UdphWhUDpobyvhDCgn7tNBt2yWzd/2WpCanzNGNDSwNRGphwoLHcuUSShagUkRUx2+wQ6SQLGEizRZa1a25pczVoB8HVGvcNAUsKvxgYZxdygWTyghvQe3Fiy7jknGb80eAJeMXQl6wTU21p8N9d8CHdMr68J1yaRPsHYMoNVQeckMt64Vjr1CmNnYUGQpBDO9+Lz6ESBKFYzu+AX30JYaET52Wm4gSt32/mpXqf55W/Igs+npr8/H1OxChtZxfmxwa818tAJwpmbxf6MlXpAK5tVnFpW4ZYMyU/m7w8KhULyxjqf3gMbY9NlojnmtFdjMUqbI87IoFTaBi2siANGzIV5FoYja/rEHZwAfvDZTqha8IP4lta+lZ3UrM0UFPkDjNJ6oolyL2kaj7naCU033snkMfRzBa6t3ekPqFzBIMv6ttNuInTd0Fq69/DuXgJlb4T61o/EHmXgncB//ML0yhKVvE/iWVqq9VNSkUYckd7fOMkFWHjPUaZ96CNGI+PShJKaweg2ExtTH8JWA9ntorpDbGyi+KGQ9xaill2MMOKSMZZ5lvGO3hl4F/A+i5Y3Off02Xxy1RNine9NlkK3dZPm6vW0+GtF6PUaFhn2K2s7ujHpBIfTP8j+wjVl551yewwXDLFWjmIOVlISFphm7XkczU1ThEXk4nqt44wJXCadh4bwN47YFHdzh0LaGYrNdlfmQIetrYVpFUTCAvsb5WaZbPfgwbVJY0jaRKvYq79vG2UFSJqm35K0ER1zrm8zJ0UG2LvwARb8WpGI8q/SZWX2Awafv4PMKPA1A=="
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


def _ncc_map(img: np.ndarray, tmpl: np.ndarray) -> np.ndarray:
    th, tw = tmpl.shape
    if img.shape[0] < th or img.shape[1] < tw:
        return np.zeros((0, 0), np.float32)
    t = tmpl - float(tmpl.mean())
    tn = float(np.sqrt((t * t).sum()))
    out_h = img.shape[0] - th + 1
    out_w = img.shape[1] - tw + 1
    if tn < 1e-6:
        return np.zeros((out_h, out_w), np.float32)
    fh = img.shape[0] + th - 1
    fw = img.shape[1] + tw - 1
    corr = np.fft.irfft2(
        np.fft.rfft2(img, s=(fh, fw)) * np.fft.rfft2(t[::-1, ::-1], s=(fh, fw)),
        s=(fh, fw),
    )[th - 1:img.shape[0], tw - 1:img.shape[1]]
    total = _window_sum(img, th, tw)
    total2 = _window_sum(img * img, th, tw)
    var = np.maximum(total2 - total * total / (th * tw), 1e-4)
    return (corr / (np.sqrt(var) * tn)).astype(np.float32)


def _band_peaks(feat: np.ndarray, templates, thr: float = 0.74):
    """Лучшее совпадение цифры в каждой точке полосы и локальные максимумы."""
    best = None
    digit = None
    tws = None
    ths = None
    for d, tmpl in templates:
        matched = _ncc_map(feat, tmpl)
        if matched.size == 0:
            continue
        if best is None:
            best = np.full(matched.shape, -1.0, np.float32)
            digit = np.full(matched.shape, -1, np.int16)
            tws = np.zeros(matched.shape, np.int16)
            ths = np.zeros(matched.shape, np.int16)
        h = min(best.shape[0], matched.shape[0])
        w = min(best.shape[1], matched.shape[1])
        view = matched[:h, :w]
        better = view > best[:h, :w]
        best[:h, :w][better] = view[better]
        digit[:h, :w][better] = d
        tws[:h, :w][better] = tmpl.shape[1]
        ths[:h, :w][better] = tmpl.shape[0]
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
            peaks.append((
                xx + float(tws[yy, xx]) / 2.0,
                yy + float(ths[yy, xx]) / 2.0,
                int(digit[yy, xx]),
                float(best[yy, xx]),
            ))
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
    ordered = sorted(peaks, key=lambda p: (p[1], p[0]))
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
    xs, ys = [], []
    seen = set()
    for ox, oy, band in bands:
        peaks = _band_peaks(band, templates)
        shifted = [(cx + ox, cy + oy, d, s) for cx, cy, d, s in peaks]
        for value, cx, cy in _assemble_labels(shifted, scale):
            key = (value, round(cx), round(cy))
            if key in seen:
                continue
            seen.add(key)
            if cy <= h * 0.16 or cy >= h * 0.84:
                xs.append((value, cx))
            elif cx <= w * 0.22 or cx >= w * 0.78:
                ys.append((value, cy))
    return xs, ys


def read_template_labels(im: Image.Image):
    """Читает трёхзначные подписи сетки по краям мини-карты.
    Возвращает (xs, ys): xs = [(значение, x центра)], ys = [(значение, y центра)]."""
    feat = _minimap_feat(im)
    # Сначала исходный размер цифр: высота выделенной области не всегда совпадает с масштабом шрифта.
    xs, ys = _labels_at_scale(feat, _digit_templates(), 1.0)
    if xs or ys:
        return xs, ys
    for scale in (0.85, 1.15, 1.30):
        scaled = []
        for digit, arr in _digit_templates():
            nh = max(8, int(round(arr.shape[0] * scale)))
            nw = max(4, int(round(arr.shape[1] * scale)))
            im_t = Image.fromarray(arr.astype(np.uint8)).resize((nw, nh), Image.BILINEAR)
            scaled.append((digit, np.asarray(im_t).astype(np.float32)))
        xs, ys = _labels_at_scale(feat, scaled, scale)
        if xs or ys:
            return xs, ys
    return [], []


async def parse_minimap(im: Image.Image, cached_cell_px: float | None, prev=None):
    w, h = im.size
    xs, ys = read_template_labels(im)
    if not xs and not ys:
        bw = max(54, int(w * 0.22))
        bh = max(28, int(h * 0.11))

        # Левую и правую полосы обрезаем по [bh .. h-bh], чтобы угловые X-цифры (043/044) не попадали в Y
        top_f, bot_f, left_f, right_f = await asyncio.gather(
            ocr_strip(im.crop((0, 0, w, bh))),
            ocr_strip(im.crop((0, h - bh, w, h))),
            ocr_strip(im.crop((0, bh, bw, h - bh))),
            ocr_strip(im.crop((w - bw, bh, w, h - bh))),
        )

        xs = [(v, x) for v, x, _ in top_f + bot_f]
        ys = [(v, y + bh) for v, _, y in left_f + right_f]

    # Размер клетки берём только из соседних подписей (разница 1-2), и только если он близок к уже известному
    cells = []
    for pts in (xs, ys):
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                dv = pts[j][0] - pts[i][0]
                dp = pts[j][1] - pts[i][1]
                if abs(dv) in (1, 2) and abs(dp) > 10:
                    c = dp / dv
                    if 25.0 < c < 300.0 and (not cached_cell_px or abs(c - cached_cell_px) < cached_cell_px * 0.15):
                        cells.append(c)

    cell_px = float(np.median(cells)) if cells else cached_cell_px
    if not cell_px or (not xs and not ys):
        return None, None, cell_px, 0

    cx, cy = w / 2.0, h / 2.0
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


def accept_minimap_fix(x, z, quality, last_x, last_z):
    """Одна подпись на ось ошибается минимум на 100 м. Такой скачок не принимаем.
    Пока позиции ещё нет, для старта нужны хотя бы две согласные подписи."""
    if x is None or z is None:
        return None, None
    if quality >= 2:
        return x, z
    if last_x is None or last_z is None:
        return None, None
    if math.hypot(x - last_x, z - last_z) <= 40.0:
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
JUMP_CONFIRM = 3      # столько подряд согласных кадров нужно, чтобы принять «телепорт» (респавн, ошибка старта)


async def parse_fullmap_coords(sct) -> tuple[float | None, float | None]:
    """Когда в игре открыта большая карта (мини-карта скрыта), читает строку «Я 5 772 · 6 159» внизу по центру."""
    try:
        mon = sct.monitors[1]
        box = {
            "left": mon["left"] + int(mon["width"] * 0.45),
            "top": mon["top"] + int(mon["height"] * 0.94),
            "width": int(mon["width"] * 0.13),
            "height": int(mon["height"] * 0.032),
        }
        raw = sct.grab(box)
        im = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        up = im.resize((im.width * 3, im.height * 3), Image.Resampling.BICUBIC)
        # На большой карте строка вида «Я 5 772 · 6 159». Запятая, точка и дефис
        # ловят чужие цифры с низа экрана и уводят метку, в том числе в воду.
        res = await winocr.recognize_pil(up, "ru")
        txt = (res.text or "").replace("\n", " ")
        m = re.search(r"(\d(?:\s*\d){2,4})\s*[·•]\s*(\d(?:\s*\d){2,4})", txt)
        if not m:
            return None, None
        fx = float(re.sub(r"\s+", "", m.group(1)))
        fz = float(re.sub(r"\s+", "", m.group(2)))
        if 0.0 <= fx <= WORLD_SIZE and 0.0 <= fz <= WORLD_SIZE:
            return fx, fz
    except Exception:
        pass
    return None, None


async def tracker_loop(region: dict, interval: float):
    cached_cell = None
    last_x = last_z = None
    hdg_x = hdg_z = None
    last_t = 0.0
    heading = None
    pending_h = None
    jump_buf = []  # кандидаты на прыжок: [(x, z)]
    prev_gray = None
    hist = []  # последние точки для скорости: [(t, x, z)]

    with mss.MSS() as sct:
        while True:
            t0 = time.perf_counter()
            try:
                raw = sct.grab(region)
                im = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                cur_gray = center_gray(im)
                prev = (last_x, last_z) if last_x is not None else None
                x, z, cell, quality = await parse_minimap(im, cached_cell, prev)
                x, z = accept_minimap_fix(x, z, quality, last_x, last_z)
                if cell:
                    cached_cell = cell if cached_cell is None else cached_cell * 0.8 + cell * 0.2

                # Если мини-карта не читается (например, открыта большая карта в игре) — пробуем прочитать «Я X · Z» внизу экрана
                if x is None and z is None:
                    fx, fz = await parse_fullmap_coords(sct)
                    if fx is not None and fz is not None:
                        x, z = fx, fz

                # Если OCR не увидел X или Z (цифры закрыты домами/иконками) — добираем сдвиг по фазовой корреляции
                if (x is None or z is None) and last_x is not None and cached_cell and prev_gray is not None:
                    sh = estimate_shift_px(prev_gray, cur_gray, im.size[0], im.size[1])
                    if sh is not None:
                        dx_m = sh[0] / cached_cell * 100.0
                        dz_m = -sh[1] / cached_cell * 100.0
                        if abs(dx_m) < 40.0 and abs(dz_m) < 40.0:
                            if x is None: x = last_x + dx_m
                            if z is None: z = last_z + dz_m
                prev_gray = cur_gray

                if x is not None and z is not None:
                    speed = 0.0
                    if last_x is not None:
                        dist = math.hypot(x - last_x, z - last_z)
                        allowed = MAX_SPEED * max(0.2, t0 - last_t) + 15.0
                        if dist > allowed:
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
                    with STATE_LOCK:
                        STATE.update({
                            "ok": True,
                            "x": round(x, 1),
                            "z": round(z, 1),
                            "heading": round(heading, 1) if heading is not None else None,
                            "speed": round(speed, 2) if last_x is not None else 0,
                            "cell_px": round(cached_cell, 1) if cached_cell else None,
                            "ts": time.time(),
                            "err": None,
                        })
                    h_str = f"  курс {heading:5.1f}°" if heading is not None else ""
                    print(f"\r[GPS] X={x:7.1f}  Z={z:7.1f}{h_str}  ({(time.perf_counter()-t0)*1000:4.0f} мс)   ", end="", flush=True)
            except Exception as e:
                with STATE_LOCK:
                    STATE["err"] = str(e)
            dt = time.perf_counter() - t0
            await asyncio.sleep(max(0.05, interval - dt))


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
