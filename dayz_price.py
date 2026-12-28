"""
DayzHelper — цена предмета по наведению или горячей клавише.

F8  — распознать предмет под курсором (подсказка в инвентаре / у торговца)
F9  — распознать надпись в центре экрана (предмет на земле)
F10 — включить / выключить автоанализ при наведении
/   — взаимодействие с панелью мышкой (клавишу можно сменить в настройках)

Программа только делает снимок небольшой области экрана и распознаёт текст
встроенным OCR Windows. В память игры она не лезет и ничего в игру не нажимает.
"""
import asyncio
import ctypes
import json
import math
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog
import traceback
from pathlib import Path

# Установщик запускаем до import map_bridge: карта читает файлы из exe, и Windows тогда не даёт подменить файл программы.
if len(sys.argv) >= 3 and sys.argv[1] == "--finish-update":
    import updater
    updater.finish_update(int(sys.argv[2]))
    sys.exit(0)

try:
    import map_bridge
except Exception:
    map_bridge = None

if map_bridge and "--select-region" in sys.argv:
    map_bridge.select_region_cli()
    sys.exit(0)
if map_bridge and "--map-window" in sys.argv:
    map_bridge.map_window_main()
    sys.exit(0)

# Клавиши по умолчанию; меняются в меню, раздел «Клавиши». Число — место клавиши на
# клавиатуре (скан-код), поэтому раскладка не важна.
KEYS = {"cursor": [66, "F8"], "center": [67, "F9"], "auto": [68, "F10"], "panel": [53, "/"],
        "sync": [65, "F7"],
        "map_gps": [79, "Num 1", True], "map_follow": [80, "Num 2", True],
        "map_rot": [81, "Num 3", True], "map_side": [75, "Num 4", True],
        "map_route": [76, "Num 5", True],
        "map_zin": [78, "Num +", True],
        "map_zout": [74, "Num -", True],
        # новые — в конце: если человек уже занял такую клавишу, сработает его прежняя команда
        "map_peer": [77, "Num 6", True], "map_me": [71, "Num 7", True],
        "map_peer_route": [72, "Num 8", True],
        "map_alt": [73, "Num 9", True]}
KEY_TITLES = {"cursor": "Предмет под курсором", "center": "Предмет на земле",
              "auto": "Автоанализ вкл/выкл", "panel": "Открыть/закрыть меню", "sync": "Обновить цены",
              "map_gps": "Карта: GPS вкл/выкл", "map_follow": "Карта: Следить",
              "map_rot": "Карта: Курс", "map_side": "Карта: Свернуть панель",
              "map_route": "Карта: Убрать/вернуть маршрут",
              "map_peer": "Карта: Следующий друг", "map_me": "Карта: Вернуться ко мне",
              "map_peer_route": "Карта: Маршрут к другу",
              "map_alt": "Карта: Другой маршрут",
              "map_zin": "Карта: Приблизить",
              "map_zout": "Карта: Отдалить"}

CURSOR_BOX = (480, 260, 650, 380)  # вокруг курсора: влево, вверх, вправо, вниз
CENTER_BOX = (900, 420)            # центр экрана: ширина, высота

# Сколько секунд держать цену: табличка у предмета и строка на панели (0 — не убирать)
HOLD = {"popup_s": (1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 30), "panel_s": (3, 5, 10, 15, 20, 30, 60, 120, 0)}
SYNC_SECONDS = 60                  # как часто проверять общую таблицу цен
POPUP_GAP = 60                     # отступ таблички от мышки, пикселей
# Снимки, пока подсказка не прочиталась: она появляется не сразу. Насколько тщательно смотреть каждый:
# 0 — полоса у курсора, 1 — ещё и весь снимок, 2 — весь снимок с разной обработкой (дольше всего)
TOOLTIP_TRIES = (1, 2, 0, 0, 2)
OCR_LANGS = ("ru", "en")
DEBUG = False
# -------------------------------------------

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
sys.path.insert(0, str(HERE))
FROZEN = getattr(sys, "frozen", False)
# журнал ошибок у exe — во временной папке Windows, рядом с программой файлов нет
LOG = Path(tempfile.gettempdir()) / "DayZavrPrices.log" if FROZEN else HERE / "log.txt"
DEFAULTS = {"auto": True, "only_dayz": True, "hover_ms": 300, "popup_s": 5, "panel_s": 5,
            "hud": True, "shared": True, "keys": KEYS,
            # место панели: левый верхний угол в окне игры, 0 — прижата к краю. side 1 — прижата
            # к правому (нижнему) краю: там держатся и меню, и маленькая панель
            "pos": [0, 0], "side": [0, 0],
            # место стрелки маршрута в окне игры. None — сверху по центру
            "nav_pos": None,
            # вид: прозрачность в процентах и свои цвета (роль: "#rrggbb")
            "clear": {"panel": 45, "menu": 20, "popup": 5, "nav": 45}, "colors": {},
            "edge": 55}  # зазор между прижатой панелью и краем, в точках экрана


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except Exception:
        pass


try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

from matcher import PriceBook, fold, key_of  # noqa: E402
import shared  # noqa: E402
import store  # noqa: E402
import keyboard  # noqa: E402
import mss  # noqa: E402
import winocr  # noqa: E402
from PIL import Image, ImageChops, ImageDraw, ImageOps  # noqa: E402

user32 = ctypes.windll.user32


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def cursor_pos():
    p = POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


class CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("flags", ctypes.c_uint),
                ("hCursor", ctypes.c_void_p), ("ptScreenPos", POINT)]


def world_view():
    """True — игрок ходит по миру: игра держит курсор ровно в центре экрана
    (или прячет его). В инвентаре курсор почти никогда не стоит точно в центре."""
    ci = CURSORINFO()
    ci.cbSize = ctypes.sizeof(CURSORINFO)
    shown = True
    if user32.GetCursorInfo(ctypes.byref(ci)):
        shown = bool(ci.flags & 1)
    x, y = cursor_pos()
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    dx, dy = abs(x - sw // 2), abs(y - sh // 2)
    return (dx <= 12 and dy <= 12) or (not shown and dx < 60 and dy < 60)


user32.GetForegroundWindow.restype = ctypes.c_void_p
user32.GetAncestor.restype = ctypes.c_void_p
user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
user32.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]


def game_rect():
    """Где на экране окно игры (x, y, ширина, высота). None — игра не активна.
    Смотрим на класс окна: слово «DayZ» в заголовке бывает и у вкладки браузера."""
    h = user32.GetForegroundWindow()
    if not h:
        return None
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(h, buf, 64)
    if buf.value.lower() != "dayz":
        return None
    r, o = (ctypes.c_long * 4)(), POINT(0, 0)
    user32.GetClientRect(h, r)
    user32.ClientToScreen(h, ctypes.byref(o))
    return (o.x, o.y, r[2], r[3]) if r[2] and r[3] else None


def dayz_rect():
    """Окно игры, даже если сверху открыта карта. Стрелке маршрута нужен сам DayZ, а не фокус."""
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _each(h, _lp):
        if not user32.IsWindowVisible(h) or user32.IsIconic(h):
            return True
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(h, buf, 64)
        if buf.value.lower() != "dayz":
            return True
        r, o = (ctypes.c_long * 4)(), POINT(0, 0)
        user32.GetClientRect(h, r)
        user32.ClientToScreen(h, ctypes.byref(o))
        if r[2] and r[3]:
            found.append((o.x, o.y, r[2], r[3]))
            return False
        return True

    user32.EnumWindows(_each, 0)
    return found[0] if found else None


user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]


def hwnd(win):
    return user32.GetAncestor(win.winfo_id(), 2)


def make_overlay(win, through=True, quiet=None):
    """Окно-оверлей: клики проходят сквозь него в игру, фокус оно не забирает,
    в панели задач и Alt+Tab его нет. В саму игру ничего не встраивается.
    through=False — с окном можно работать мышкой."""
    h = hwnd(win)
    st = user32.GetWindowLongW(h, -20)
    new = st | 0x80000 | 0x80  # LAYERED | TOOLWINDOW
    quiet = through if quiet is None else quiet
    new = new | 0x20 if through else new & ~0x20          # TRANSPARENT
    new = new | 0x8000000 if quiet else new & ~0x8000000  # NOACTIVATE
    if new != st:
        user32.SetWindowLongW(h, -20, new)


def shell_window(h):
    """Панель задач и рабочий стол: клик по ним не считается уходом в другую программу."""
    if not h:
        return False
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(h, buf, 64)
    return buf.value in (
        "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
        "TopLevelWindowForOverflowXamlIsland", "Progman", "WorkerW",
    )


def is_ours(h):
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    if pid.value == os.getpid():
        return True
    # Окно карты — отдельный процесс того же EXE. Иначе панель из трея
    # закрывается через секунду, как только фокус оказывается на карте.
    return bool(map_bridge and map_bridge.owns_pid(pid.value))


class _MOUSE(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("data", ctypes.c_ulong),
                ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("extra", ctypes.c_void_p)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("mi", _MOUSE)]


def take_focus(h):
    """Передать фокус окну. Windows разрешает это только тому, от кого был последний
    ввод, поэтому сначала пустое событие мыши: ни движения, ни нажатия в нём нет."""
    e = _INPUT()
    user32.SendInput(1, ctypes.byref(e), ctypes.sizeof(e))
    return bool(user32.SetForegroundWindow(h))


OWN_RECTS = []  # где наши окна: на снимке закрашиваются, чтобы не читать самих себя


def grab(mode):
    if mode in ("auto", "key"):
        mode = "center" if world_view() else "cursor"
    with mss.mss() as sct:
        mon = sct.monitors[0]
        if mode == "center":
            m = sct.monitors[1]
            w, h = CENTER_BOX
            box = {"left": m["left"] + (m["width"] - w) // 2,
                   "top": m["top"] + (m["height"] - h) // 2, "width": w, "height": h}
            pos = (box["left"] + w // 2 - 170, box["top"] + h + 10)  # под зоной снимка
        else:
            cx, cy = cursor_pos()
            l, u, r, d = CURSOR_BOX
            box = {"left": cx - l, "top": cy - u, "width": l + r, "height": u + d}
            pos = (cx, cy)
        box["left"] = max(box["left"], mon["left"])
        box["top"] = max(box["top"], mon["top"])
        box["width"] = min(box["width"], mon["left"] + mon["width"] - box["left"])
        box["height"] = min(box["height"], mon["top"] + mon["height"] - box["top"])
        shot = sct.grab(box)
    img = Image.frombytes("RGB", shot.size, shot.rgb)
    for x1, y1, x2, y2 in list(OWN_RECTS):
        a, b = max(x1 - box["left"], 0), max(y1 - box["top"], 0)
        c, e = min(x2 - box["left"], img.width), min(y2 - box["top"], img.height)
        if a < c and b < e:
            img.paste((0, 0, 0), (a, b, c, e))
    if mode == "center":
        focus = (img.width // 2, img.height // 2)
    else:
        focus = (cx - box["left"], cy - box["top"])
    return img, pos, focus, mode


def prepare(img):
    g = ImageOps.grayscale(img)
    g = g.resize((g.width * 2, g.height * 2), Image.LANCZOS)
    return ImageOps.autocontrast(g)


async def _await(op):
    return await op


def recognize(img, lang):
    """Распознавание Windows по серой картинке: памяти нужно вчетверо меньше, чем цветной."""
    if img.mode != "L":
        img = img.convert("L")
    engine = winocr.OcrEngine.try_create_from_language(winocr.Language(lang))
    assert engine is not None, lang
    writer = winocr.DataWriter()
    writer.write_bytes(img.tobytes())
    return engine.recognize_async(winocr.SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), winocr.BitmapPixelFormat.GRAY8, img.width, img.height))


class Moved(Exception):
    """Мышку увели с предмета: дочитывать его незачем."""


def ocr_lines(img, lang, focus, scale=2):
    """Строки текста и расстояние каждой до курсора (в пикселях экрана)."""
    ocr_lines.geom = []  # если чтение не удастся, строки прошлого снимка не должны остаться
    lo, hi = img.getextrema() if img.mode == "L" else (0, 1)
    if lo == hi:
        return []  # картинка одного цвета, букв на ней нет
    try:
        res = asyncio.run(_await(recognize(img, lang)))
    except AssertionError:
        log(f"Нет языка распознавания «{lang}» в Windows")
        return []
    except Exception as e:
        log(f"OCR {lang}: {type(e).__name__} {e}")
        return []
    out, geom = [], []
    fx, fy = focus[0] * scale, focus[1] * scale
    for ln in res.lines:
        rects = [w.bounding_rect for w in ln.words]
        if not rects:
            continue
        x1 = min(r.x for r in rects)
        y1 = min(r.y for r in rects)
        x2 = max(r.x + r.width for r in rects)
        y2 = max(r.y + r.height for r in rects)
        dx = max(x1 - fx, 0, fx - x2)
        dy = max(y1 - fy, 0, fy - y2)
        txt = clean_line(ln.text)
        out.append((txt, int((dx * dx + dy * dy) ** 0.5 / scale)))
        geom.append((txt, x1 / scale, y1 / scale, x2 / scale, y2 / scale))
    ocr_lines.geom = geom
    return out


CONDITION = re.compile(r"^\W{0,3}(сильно\s+)?(нетронут\w*|поношен\w*|поврежден\w*|испорчен\w*|"
                       r"разрушен\w*|износ\w*)\W*(\S{1,3}\W*)?$", re.I)

# Стадии еды («ГНИЛОЕ», «СЫРОЕ»…) — плашка под состоянием, не название предмета
FOOD_STAGES = ("гнилое", "гнилой", "гнилая", "сырое", "сырой", "сырая", "запеченное",
               "запечённое", "вареное", "варёное", "сушеное", "сушёное", "сухое",
               "подгоревшее", "сгоревшее", "жареное", "приготовленное", "свежее")


CONDITIONS = ("нетронуто", "поношено", "повреждено", "сильно повреждено",
              "испорчено", "разрушено", "полностью разрушено")
_WEIGHT = re.compile(r"\d\s*(кг|kг|кr|kr)\W*$|^(меньше|больше|около)\s", re.I)


def is_condition(t):
    """«ПОВРЕЖДЕНО» — в том числе с ошибками OCR («ПОВРЕЖДЕНО» → «ПОВРЕЖДЕИО»)."""
    t = t.strip()
    if CONDITION.match(t):
        return True
    low = re.sub(r"[^а-яё ]", "", t.lower()).strip()
    return len(low) >= 7 and any(fuzz_ratio(low, c) >= 80 for c in CONDITIONS)


def is_weight(t):
    """Вес справа в шапке подсказки: «МЕНЬШЕ 0,25 КГ», «ОКОЛО 1 КГ»."""
    first = (t.split() or [""])[0].lower()
    return bool(_WEIGHT.search(t.strip())) or (
        len(first) >= 5 and any(fuzz_ratio(first, w) >= 80 for w in ("меньше", "больше", "около")))


def is_left(t):
    """«ОСТАЛОСЬ: 100%» — под весом, на одной строке с состоянием."""
    first = re.sub(r"[^а-яё]", "", (t.split() or [""])[0].lower())
    return len(first) >= 6 and fuzz_ratio(first, "осталось") >= 65


def find_header(geom, focus):
    """Шапка подсказки устроена всегда одинаково:

        ● Название предмета            МЕНЬШЕ 0,25 КГ
          СОСТОЯНИЕ                    ОСТАЛОСЬ: 100%

    Достаточно прочитать любую из трёх служебных надписей, чтобы точно знать,
    где стоит название. Возвращает (x1, y1, x2, y2) полоски с названием."""
    marks = []
    for t, x1, y1, x2, y2 in geom:
        kind = ("cond" if is_condition(t) else "left" if is_left(t)
                else "weight" if is_weight(t) else None)
        if kind:
            d = abs((y1 + y2) / 2 - focus[1]) + max(x1 - focus[0], 0, focus[0] - x2) / 4
            marks.append((d, kind, x1, y1, x2, y2))
    if not marks:
        return None
    # настоящая шапка — где служебных надписей рядом больше всего
    marks.sort(key=lambda m: (-sum(abs(m[3] - o[3]) < 34 for o in marks), m[0]))
    _, kind, x1, y1, x2, y2 = marks[0]
    h = min(max(y2 - y1, 9), 30)
    # строка названия — та же, что у веса, и на строку выше состояния
    cy = (y1 + y2) / 2 - (0 if kind == "weight" else h * 1.17)
    same = [m for m in marks if abs((m[3] + m[5]) / 2 - cy) < h * 2]
    cond = [m for m in same if m[1] == "cond"]
    right = [m for m in same if m[1] != "cond" and (not cond or m[2] > cond[0][4])]
    weight = [m for m in right if m[1] == "weight"]
    if weight:
        cy = (weight[0][3] + weight[0][5]) / 2
    # правый край шапки известен по весу, левый — по состоянию
    if not right and not cond:
        return None
    rx = min(m[2] for m in right) - 4 if right else cond[0][2] + h * 24
    lx = cond[0][2] - h * 0.5 if cond else rx - h * 26
    return max(lx, 0), max(cy - h * 0.85, 0), rx, cy + h * 0.72


# В инвентаре машины к названию приписан «ID: 266964». OCR читает «ID:» как «Ю:», «10.»,
# «II):», «D». Числа самих названий («Сошки M200», «ФП-100») под это не подходят.
_D = r"[\dOОoоЗзБбIl]"
_ID = r"(?:[IІl1|!]{0,2}[DОO0)]\)?|II\)?|It\)|Ю|Н\))"
ID_TAIL = re.compile(rf"\s+{_ID}(?:\s*[.•]?[:;•].{{0,12}}|\s*\.+\s*{_D}*|\s+\d{_D}{{3,}})\W*$")


def strip_id(t):
    return ID_TAIL.sub("", t)


def name_in(geom, box, has_cond=False):
    """Уже прочитанная строка, попавшая в полоску названия."""
    x1, y1, x2, y2 = box
    geom = [(strip_id(g[0]), *g[1:]) for g in geom]
    got = [(g[1], g[0]) for g in geom
           if y1 <= (g[2] + g[4]) / 2 <= y2 and g[1] >= x1 - 6 and g[3] <= x2 + 6
           and not is_junk(g[0]) and not is_weight(g[0])]
    if not got or (has_cond and min(got)[0] - x1 > (y2 - y1) * 1.3):
        return None  # начало названия не прочиталось
    return min(got)[1]


def bright(img, scale, lo, hi, invert=True):
    """Текст подсказки почти белый: всё темнее lo — фон, ярче hi — буквы.
    Так пропадают картинки предметов, которые просвечивают под подсказкой."""
    r, g, b = img.split()
    m = ImageChops.darker(ImageChops.darker(r, g), b)
    m = m.resize((round(m.width * scale), round(m.height * scale)), Image.LANCZOS)
    m = m.point([max(0, min(255, (v - lo) * 255 // (hi - lo))) for v in range(256)])
    return ImageOps.invert(m) if invert else m


HEADER_BAND = (60, 110)  # шапка подсказки почти всегда здесь: выше и ниже курсора


def read_tooltip(img, focus, book, min_score=82, deep=2, still=None, page=None):
    """Название предмета из подсказки: (название, совпадения, полоска).
    Полоска None — подсказки на снимке нет.

    Сначала читается узкая полоса у курсора — это в несколько раз быстрее.
    Весь снимок разбирается, только если в полосе название не прочиталось.
    deep — насколько тщательно искать, см. TOOLTIP_TRIES.
    still — проверка, что мышка ещё на месте; если нет, чтение прерывается (Moved).
    page — сюда кладутся строки всего снимка, чтобы не читать его второй раз."""
    top = max(focus[1] - HEADER_BAND[0], 0)
    band = img.crop((0, top, img.width, min(focus[1] + HEADER_BAND[1], img.height)))
    ocr_lines(prepare(band), "ru", (focus[0], focus[1] - top))
    geom = [(t, x1, y1 + top, x2, y2 + top) for t, x1, y1, x2, y2
            in getattr(ocr_lines, "geom", [])]
    box = find_header(geom, focus)
    if box:
        res = read_name(img, geom, box, book, min_score, still)
        if res[1] or read_name.sure:
            return res
    pics = (lambda: prepare(img), lambda: bright(img, 2, 90, 200), lambda: bright(img, 2, 130, 220, False))
    for n, pic in enumerate(pics[:(0, 1, 3)[deep]]):
        if still and not still():
            raise Moved
        got = ocr_lines(pic(), "ru", focus)
        if n == 0 and page is not None:
            page["ru"] = got
        geom = getattr(ocr_lines, "geom", [])
        box = find_header(geom, focus)
        if box:
            return read_name(img, geom, box, book, min_score, still)
    return None, [], None


SAME_READS = {"ru": 3, "en": 2}  # столько одинаковых прочтений подряд хватает, дальше не перечитывать


def read_name(img, geom, box, book, min_score, still=None):
    """Прочитать название в найденной шапке.
    read_name.sure — название прочитано уверенно, даже если его нет в ценах."""
    read_name.sure = False
    reads, best = [], []
    has_cond = any(is_condition(g[0]) and abs(g[1] - box[0]) < 30 for g in geom)

    def add(text, ru=True):
        nonlocal best
        text = strip_id(text or "")
        # это точно строка названия, а первую букву OCR иногда читает строчной
        text = text[:1].upper() + text[1:]
        if not text or is_junk(text) or is_weight(text):
            return False
        if ru:
            reads.append(text)
        got = book.match([text], min_score=min_score)
        if got and (not best or got[0][1] > best[0][1]):
            best = got
        return bool(best) and best[0][1] >= 97

    if add(name_in(geom, box, has_cond)):
        return reads[0], best, box
    # вырезаем одну строку названия и читаем её отдельно, по-разному обработав
    x1, y1, x2, y2 = (round(v) for v in (
        box[0], box[1], min(box[2], img.width), min(box[3], img.height)))
    if x2 - x1 < 20 or y2 - y1 < 6:
        return (reads[0] if reads else None), best, box
    strip = img.crop((x1, y1, x2, y2))
    for lang in OCR_LANGS:
        times = {}
        for sc, lo, hi, inv in ((3, 90, 200, True), (2, 120, 210, True), (4, 60, 190, True),
                                (3, 140, 230, False), (3, 0, 255, False)):
            if still and not still():
                raise Moved
            p = bright(strip, sc, lo, hi, inv)
            pic = Image.new("L", (p.width + 80, p.height + 80), 255 if inv else 0)
            pic.paste(p, (40, 40))
            ocr_lines(pic, lang, (0, 0), 1)
            words = [g for g in sorted(getattr(ocr_lines, "geom", []), key=lambda g: g[1])]
            # название начинается у левого края; если начало не прочиталось,
            # хвост («M60E3» от «Сошки M60E3») дал бы чужую цену
            if not words or (has_cond and (words[0][1] - 40) / sc > (box[3] - box[1]) * 1.3):
                continue
            opts = [" ".join(g[0] for g in words)]
            if len(words) > 1:
                opts.append(words[0][0])
            if any([add(o, lang == "ru") for o in opts]):
                return best[0][2][0]["name"], best, box
            times[opts[0]] = times.get(opts[0], 0) + 1
            if times[opts[0]] >= SAME_READS[lang]:
                read_name.sure = read_name.sure or (lang == "ru" and bool(reads))
                break  # читается одинаково: другая обработка ничего не добавит
    if best:
        return best[0][2][0]["name"], best, box
    for text in reads:
        best = book.match_prefix(text)
        if best:
            return best[0][2][0]["name"], best, box
    # в таблице нет: показываем вариант, больше всего похожий на остальные прочтения
    name = max(reads, key=lambda a: sum(fuzz_ratio(a, b) for b in reads), default=None)
    return name, [], box


_BULLET = re.compile(r"^\s*(?:[^\w\s]|[^\W\d])[^\w\s]?\s+(?=\w\w)")


def clean_line(t):
    """Цветная точка перед названием предмета читается как «О»: «О Сковорода»."""
    return _BULLET.sub("", t).strip()


NEAR_TEXT = {"cursor": 160, "center": 220}  # дальше — уже не подсказка к предмету
NEAR_MARGIN = 70  # на сколько дальше самой близкой строки ещё смотреть

# Предметы с полоской использований: торговец берёт только полные
USES_BAR = ("спички", "зажигалк", "скотч", "изолент", "набор для шить", "набор для ремонта",
            "точильный", "эпоксид", "дезинфицир", "настойк", "wd40", "смазк", "кресало",
            "комплект для чистки", "отмычк", "баллон", "паяльн", "сварк", "аптечк", "бинт",
            "таблетк", "уголь", "пена", "fireclean", "kektape", "zippo", "cricket")


# Надписи интерфейса, которые не являются предметами
IGNORE = re.compile(
    r"(^|\s)(взять|в руки|открыть|закрыть|разблокировать|заблокировать|собрать|"
    r"удерживайте|осмотреть|надеть|снять|использовать|зажечь|потушить|сесть|"
    r"выйти|завести|заглушить|поднять|положить|разобрать|починить|заправить|"
    r"налить|выпить|съесть|перевязать|обыскать|торговать|говорить|поговорить|"
    r"заражен\w*|метка|сервер|global|admin|ukrop|укроп)(\s|$|\W)"
    r"|\bid\s*:|\d+(?:[.,]\d+)?\s*км\b|\d+(?:[.,]\d+)?\s+[мm]\b|dayzavr\.ru"
    r"|\b(уаз|камаз|ваз|нива|лада|волга|бтр)\b|\b\w{1,3}:\s*\d{3,}",
    re.I)


# Слова интерфейса — сравниваются нечётко, т.к. OCR их искажает («ВЗАТЬ», «руКИ»)
UI_WORDS = ("взять", "руки", "в", "удерживайте", "открыть", "закрыть", "собрать",
            "разблокировать", "заблокировать", "осмотреть", "надеть", "снять",
            "использовать", "снаряжение", "полуавт", "одиночн", "автомат", "f", "e",
            # состояние и свойства предмета
            "нетронуто", "поношено", "повреждено", "сильно", "испорчено", "разрушено",
            "прохладное", "холодное", "теплое", "горячее", "мокрое", "сырое", "сухое",
            "меньше", "больше", "около", "осталось", "кг", "зараженный", "зараженная",
            "поблизости", "техническое", "состояние") + FOOD_STAGES

# латиница и цифры, похожие на русские буквы: «B3RTb» → «взятв»
_LOOK = str.maketrans("abcehkmoptxyu3069rn", "авсенкмортхуизобдяп")


# Строка, начинающаяся с этих слов, — действие, а не предмет.
# «Руки» сюда не входит: есть «Рука бюрера», «Рука излома» — их отсекает только целая строка «РУКИ».
START_ACTIONS = ("взять", "открыть", "закрыть", "собрать", "разблокировать",
                 "заблокировать", "осмотреть", "использовать", "надеть", "снять")


def fuzz_ratio(a, b):
    from rapidfuzz import fuzz
    return fuzz.ratio(a, b)


def _ui_word(w):
    from rapidfuzz import fuzz
    w = w.lower().strip("[]():,.!?:%")
    if not w or w.replace(",", "").replace(".", "").isdigit():
        return True
    need = 75 if len(w) <= 5 else 90  # «горючее» ≠ «горячее»
    return any(fuzz.ratio(v, u) >= need for v in (w, w.translate(_LOOK)) for u in UI_WORDS)


def is_junk(text):
    t = text.strip()
    letters = [c for c in t if c.isalpha()]
    if sum(c.isalnum() for c in t) < 2 or not letters or bool(IGNORE.search(t)):
        return True
    if CONDITION.match(t):  # «ПОВРЕЖДЕНО», «ПОВРЕЖДЕНО Гн» — состояние, не название
        return True
    if "[" in t or "]" in t:  # «[УДЕРЖИВАЙТЕ]» и его искажения
        return True
    if any(c.isalpha() and not ("а" <= c.lower() <= "я" or c.lower() in "ёй"
                                or "a" <= _base(c).lower() <= "z") for c in t):
        return True  # мусорные символы вроде «Ø»
    words = t.split()
    if t[0].isalpha() and t[0].islower() and len(words) >= 2:
        return True  # кусок описания: названия начинаются с заглавной
    if len(words) > 9 or (len(words) >= 5 and re.search(r"[.!?]\s+[А-ЯЁ][а-яё]{3,}\s+[а-яё]", t)):
        return True  # длинная фраза или два предложения — описание
    if not has_vowels(t):
        return True  # «ШШшНШШПШГшп» — трава и тени, прочитанные как буквы
    for w in re.split(r"[\s\-/]+", t):  # кириллица и латиница в одном слове («ВЗRTЬ»)
        lw = w.lower()
        if any("а" <= c <= "я" for c in lw) and any("a" <= c <= "z" for c in lw):
            return True
    first = words[0].lower().strip("[]():,.!?")
    firsts = {first, first.translate(_LOOK)}
    if any(fuzz_ratio(f, a) >= 70 for f in firsts for a in START_ACTIONS):
        return True  # «Взять…», «ВЗRTЬ В […», «Открыть», «Закрыть: …»
    return all(_ui_word(w) for w in words)


def _base(c):
    """Латинская буква без диакритики: á → a."""
    import unicodedata
    d = unicodedata.normalize("NFKD", c)
    return d[0] if d else c


_VOW = set("аеёиоуыэюяaeiouy")


def has_vowels(text):
    """В нормальном слове длиннее 3 букв есть гласные (хотя бы каждая 6-я буква)."""
    for w in re.split(r"[\s/\-]+", text):
        letters = [c.lower() for c in w if c.isalpha()]
        if not any("а" <= c <= "я" or c == "ё" for c in letters):
            continue  # латинские сокращения (DZVR, SSD, USB) — без гласных нормально
        if len(letters) <= 5 and (w.isupper() or len(letters) <= 4):
            continue  # сокращения: КСВК, ВССК, «Стнд.»
        if sum(c in _VOW for c in letters) * 6 < len(letters):
            return False
        if re.search(r"(.)\1\1", "".join(letters)):
            return False
    return True


def plausible_name(text):
    """Похоже ли на название предмета — чтобы не показывать «нет в таблице» на шум."""
    letters = [c for c in text if c.isalpha()]
    cyr = sum("а" <= c.lower() <= "я" or c.lower() == "ё" for c in letters)
    return len(letters) >= 4 and (cyr / len(letters) > 0.6 or " " in text.strip())


def looks_like_label(text):
    """Подпись предмета в мире пишется ЗАГЛАВНЫМИ буквами."""
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) > 0.7


def near_lines(lines, where="cursor"):
    """Только строки рядом с курсором: квесты, заголовки соседних
    контейнеров и прочий интерфейс по краям отбрасываются."""
    lim0 = NEAR_TEXT.get(where, 160)
    good = sorted(((t, d) for t, d in lines if not is_junk(t) and d <= lim0),
                  key=lambda x: x[1])
    if where == "center":  # в мире предмет подписан заглавными — остальное шум
        good = [(t, d) for t, d in good if looks_like_label(t)]
    if not good:
        return []
    lim = good[0][1] + NEAR_MARGIN
    return [(t, d) for t, d in good if d <= lim]


def label_above(geom):
    """Название предмета у прицела: строка прямо над «Взять»."""
    for t, x1, y1, x2, y2 in geom:
        first = (t.split() or [""])[0].lower()
        if fuzz_ratio(first, "взять") < 75:
            continue
        h = min(max(y2 - y1, 10), 24)
        row = sorted((g[1], g[0]) for g in geom
                     if h * 1.4 < (y1 + y2) / 2 - (g[2] + g[4]) / 2 < h * 4.6
                     and g[1] > x1 - h * 1.5)
        name = " ".join(r[1] for r in row)
        if name and fuzz_ratio(row[0][1].split()[0].lower(), "взять") < 75:
            return name[:1].upper() + name[1:]
    return None


def read_world(img, focus, book, quick=False):
    """Надпись у прицела: (совпадения, прочитанные строки).
    Буквы там почти белые, поэтому сначала оставляем на снимке только самое светлое —
    пёстрый фон под надписью (трава, ковёр, доски) пропадает.
    quick — автоанализ на ходу: если надписи не видно, дальше не искать."""
    best, seen = [], []
    for n, pic in enumerate((lambda: bright(img, 2, 170, 240), lambda: bright(img, 2, 130, 220),
                             lambda: bright(img, 2, 190, 245), lambda: prepare(img))):
        got = ocr_lines(pic(), "ru", focus)
        name = label_above(getattr(ocr_lines, "geom", []))
        if name and is_junk(name):
            name = None
        near = near_lines(got, "center")
        found = book.match([name], min_score=88) if name else []
        found = found or book.match(near[:2], min_score=90)
        if not found and not (near and plausible_name(near[0][0])):
            found = book.match(near, min_score=90)
        if found and (not best or found[0][1] > best[0][1]):
            best = found
        if best and best[0][1] >= 97:
            break
        seen = seen or ([(name, 0)] if name else near)
        if quick and n == 1 and not seen:
            return best, seen
    if not best and seen:  # названия латиницей
        for lo, hi in ((170, 240), (130, 220)):
            got = ocr_lines(bright(img, 2, lo, hi), "en", focus)
            best = book.match(near_lines(got, "center")[:2], min_score=90)
            if best:
                break
    return best, seen


def fmt(n):
    return f"{n:,}".replace(",", "\u00a0") + "\u00a0₽"  # цена не рвётся на две строки


PANEL = "#141519"  # фон значка у часов
COLORS = {"bg": "#0c0d10", "ink": "#f3efe8", "ok": "#3fae62", "acc": "#ff7a2f",
          "warn": "#f0a040", "mute": "#979490"}
COLOR_TITLES = {"bg": "Фон", "ink": "Название и кнопки", "ok": "Цена",
                "acc": "Рамка и «Нет в таблице»", "warn": "Предупреждения", "mute": "Мелкий текст"}
CLEAR_TITLES = {"panel": "Прозрачность панели", "menu": "Прозрачность меню",
                "popup": "Прозрачность таблички", "nav": "Прозрачность маршрута"}
CLEAR_MAX = {"panel": 100, "menu": 80, "popup": 80, "nav": 80}
PALETTE = ("#ffffff", "#ebe8dd", "#b9beb4", "#7d837b", "#4a504b", "#2b302d", "#14181a", "#000000", "#101c33",
           "#ff5c5c", "#e0583a", "#f0a040", "#ffe066", "#8fd18b", "#3ddc84", "#4dd9e8", "#5aa9ff", "#c58bff",
           "#ff8fc7", "#8c2f2f", "#8a5a1c", "#6b6b1f", "#2f6b3a", "#1f6b6b", "#24508f", "#5a3a8c", "#7a2f5c")


def _rgb(c):
    return [int(c[i:i + 2], 16) for i in (1, 3, 5)]


def blend(a, b, k):
    return "#" + "".join(f"{round(x + (y - x) * k):02x}" for x, y in zip(_rgb(a), _rgb(b)))


def contrast(a, b):
    """Насколько цвета различимы: 1 — сливаются, 21 — чёрный и белый."""
    def light(c):
        v = [(x / 255) ** 2.2 for x in _rgb(c)]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2] + 0.05
    a, b = light(a), light(b)
    return max(a, b) / min(a, b)


def theme(own):
    """Все цвета программы по выбранным человеком. Текст, который слился бы с фоном,
    делается светлее или темнее. Повторов нет: по цвету потом узнаём, что перекрашивать."""
    c = {**COLORS, **own}
    bg = c["bg"]
    far = max(("#000000", "#ffffff"), key=lambda x: contrast(x, bg))
    text = {}
    for role in ("ink", "ok", "acc", "warn", "mute"):
        k = 0
        while contrast(blend(c[role], far, k), bg) < 4.5 and k < 1:
            k = min(k + 0.1, 1)
        text[role] = blend(c[role], far, k)
    plain = "bg" not in own  # обычный фон: подобранные вручную оттенки
    want = {"PANEL_BG": "#000000" if plain else bg, "BG": bg,
            # этот цвет в панели вырезается, сквозь него видно подложку и игру. Он почти равен
            # фону, чтобы у сглаженных букв не было каймы
            "CLEAR": "#010203" if plain else bg,
            "BTN": "#1b1c20" if plain else blend(bg, text["ink"], 0.13),
            "BTN_HOT": "#2a2420" if plain else blend(bg, text["ink"], 0.25),
            "BTN_ON": blend("#1b1c20" if plain else bg, text["acc"], 0.45),
            "INK": text["ink"], "OK": text["ok"], "ACC": text["acc"], "WARN": text["warn"],
            "MUTE": text["mute"]}
    used, out = set(), {}
    for name, v in want.items():
        n, step = int(v[1:], 16), -1 if int(v[5:], 16) > 127 else 1
        while v in used:  # сдвиг на единицу на глаз не виден
            n += step
            v = f"#{n:06x}"
        used.add(v)
        out[name] = v
    return out


PANEL_BG, BG, CLEAR, BTN, BTN_HOT, BTN_ON, INK, OK, ACC, WARN, MUTE = theme({}).values()
PANEL_W = 310
SAMPLE_JSON = """[
  {
    "name": "Туристическая карта",
    "sell": 280,
    "trader": "Олег",
    "size": "1x2",
    "note": "любая заметка"
  },
  { "name": "Мёд", "sell": 0 },
  { "name": "Сковорода", "sell": null }
]"""
SAMPLE_HELP = ("Обязательно только name (название) и sell (цена): 0 — цена не указана, "
               "null — не берут.")
SNAP = 8  # ближе этого к своему зазору у края панель прилипает
EDGE_MAX = 200
WIPE_TEXT = "Удалить все данные и выйти"


def place_popup(cur, tip, w, h, sw, sh, gap=None):
    """Куда поставить табличку: в стороне от мышки и не поверх подсказки игры."""
    gap = POPUP_GAP if gap is None else gap
    cx, cy = cur
    x = cx + gap
    if x + w > sw - 10:  # справа не помещается — слева от мышки
        x = cx - gap - w
    if not tip:
        return x, cy + gap if cy + gap + h <= sh - 10 else cy - gap - h
    y = tip[1] - 14 - h  # над подсказкой
    if y >= 0:
        return x, y
    return min(tip[0] - 40, cx - gap) - w, max(tip[1], 0)  # сверху нет места — слева


SHARED = "prices.shared"  # под этим именем хранится последняя копия общей таблицы


def load_prices(use_shared=True):
    """Цены при запуске: копия общей таблицы, свой загруженный файл или встроенные."""
    for name in ([SHARED] if use_shared else []) + ["prices"]:
        text = store.read(name)
        if text:
            try:
                return PriceBook(check_prices(json.loads(text)))
            except Exception as e:
                log(f"{name} не читается: {e}")
    return PriceBook(HERE / "prices.json")


def fetch_shared(current):
    """Скачать общую таблицу. Возвращает (строки или None, сообщение, всё ли хорошо)."""
    try:
        rows, bad = shared.parse(shared.download_prices())
    except PermissionError:
        return None, "Нет доступа к общей таблице: в ней нужно включить просмотр по ссылке", False
    except ValueError as e:
        return None, f"Общая таблица: {e}. Работают прежние цены", False
    except Exception as e:
        log(f"shared: {e}")
        return None, "Нет связи с общей таблицей, работает сохранённая копия", False
    if not rows or (current >= 20 and len(rows) < current / 2):
        return None, (f"В общей таблице вдруг осталось строк: {len(rows)}. Похоже, их стёрли. "
                      "Работают прежние цены"), False
    msg = f"Общая таблица: {len(rows)} строк, проверено в {time.strftime('%H:%M')}"
    empty = [r["name"] for r in rows if r["sell"] == 0]
    if empty:
        msg += f"\nБез цены {len(empty)}: " + ", ".join(empty[:3])
    if bad:
        msg += f"\nПропущено {len(bad)}: " + "; ".join(bad[:2])
    return rows, msg, not bad


def fetch_words():
    """Слова-исключения из общей таблицы. None — не получилось, остаются прежние."""
    try:
        return shared.parse_words(shared.download_words())
    except Exception as e:
        log(f"words: {e}")
        return None


def load_words():
    try:
        return [str(w) for w in json.loads(store.read("words"))]
    except (TypeError, ValueError):
        return ["дверь"]


def excluded(text, words):
    """Есть ли в надписи слово-исключение. Выражение из нескольких слов — все его слова.
    Окончание и одна ошибка OCR не мешают: «дверь» — это и «ДВЕРИ»."""
    have = fold(key_of(text)).split()

    def same(w):
        return any(h == w or (len(w) >= 4 and h[0] == w[0] and fuzz_ratio(h, w) >= 80)
                   for h in have)
    return any(ws and all(same(w) for w in ws)
               for ws in (fold(key_of(x)).split() for x in words))


def has_russian_ocr():
    try:
        return bool(winocr.OcrEngine.is_language_supported(winocr.Language("ru")))
    except Exception as e:
        log(f"OCR: {e}")
        return False


def self_check(path, x, y):
    """DayZavrPrices.exe --check снимок.png X Y — проверка без игры, итог в check.txt."""
    img = Image.open(path).convert("RGB")
    name, found, _ = read_tooltip(img, (int(x), int(y)), load_prices())
    rows, msg, _ = fetch_shared(0)
    store.write("prices.shared", json.dumps(rows or [], ensure_ascii=False))
    kept = len(json.loads(store.read("prices.shared")))
    old = store.read("settings")
    store.wipe()
    wiped = store.read("settings") is None and store.read("prices.shared") is None
    (Path(sys.executable if FROZEN else __file__).parent / "check.txt").write_text(json.dumps(
        {"ru": has_russian_ocr(), "name": name, "found": [f[0] for f in found],
         "shared": msg, "rows": len(rows or []), "kept": kept, "words": fetch_words(), "settings": old, "wiped": wiped},
        ensure_ascii=False), encoding="utf-8")


def check_prices(data):
    """Проверить загружаемую таблицу. Возвращает строки или бросает ValueError."""
    if not isinstance(data, list) or not data:
        raise ValueError("нужен непустой список предметов")
    out = []
    for n, r in enumerate(data, 1):
        if not isinstance(r, dict) or not isinstance(r.get("name"), str) \
                or not key_of(r["name"]):
            raise ValueError(f"строка {n}: нет названия (name)")
        if "sell" not in r:
            raise ValueError(f"строка {n} «{r['name'][:25]}»: нет цены (sell)")
        v = r["sell"]
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
            raise ValueError(f"строка {n} «{r['name'][:25]}»: цена (sell) не число")
        out.append({**r, "sell": None if v is None else round(v),
                    "trader": str(r.get("trader") or "Торговец"),
                    "size": str(r.get("size") or "")})
    return out


def install_prices(path):
    """Проверить новый файл цен и сохранить у себя. Прежний тоже хранится."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeError):
        raise ValueError("это не файл JSON или он повреждён")
    rows = check_prices(data)
    old = store.read("prices")
    if old and FROZEN:
        store.write("prices.old", old)
    if FROZEN or store.DATA != HERE:  # исходный prices.json проекта не затираем
        store.write("prices", json.dumps(rows, ensure_ascii=False))
    return PriceBook(rows)


_ROWS = {16: "QWERTYUIOP[]", 30: "ASDFGHJKL;'", 44: "ZXCVBNM,./", 2: "1234567890-="}
SCAN_NAMES = {a + i: c for a, row in _ROWS.items() for i, c in enumerate(row)}
SCAN_NAMES.update({41: "`", 43: "\\", 57: "Пробел", 58: "Caps Lock", 15: "Tab", 28: "Enter",
                   14: "Backspace"})
# Shift двигает панель, остальные нужны для сочетаний в Windows и игре
BAD_SCANS = {29: "Ctrl", 42: "левый Shift", 54: "правый Shift", 56: "Alt", 91: "Win", 92: "Win"}


def key_title(scan, name, keypad=False):
    """Подпись клавиши, одинаковая в любой раскладке."""
    if keypad:
        return "Num " + ("/" if scan == 53 else (name or "?").capitalize())
    if scan in SCAN_NAMES:
        return SCAN_NAMES[scan]
    name = name or f"№{scan}"
    return name.upper() if len(name) <= 3 else name.capitalize()


def good_keys(saved):
    """Клавиши из настроек; испорченные записи заменяются обычными."""
    out = {}
    for act, default in KEYS.items():
        v = saved.get(act) if isinstance(saved, dict) else None
        ok = (isinstance(v, list) and len(v) in (2, 3) and isinstance(v[0], int)
              and isinstance(v[1], str))
        out[act] = list(v if ok else default)
    # новая клавиша не должна совпасть с той, что человек уже назначил сам
    taken = {v[0] for a, v in out.items() if a != "sync"}
    if out["sync"][0] in taken:
        out["sync"] = next([c, n] for c, n in ((65, "F7"), (64, "F6"), (63, "F5"), (62, "F4"),
                                               (61, "F3")) if c not in taken)
    return out


class App:
    def __init__(self):
        self.cfg = dict(DEFAULTS)
        try:
            self.cfg.update(json.loads(store.read("settings") or "{}"))
        except Exception:
            pass
        old = {"F11": 87, "F7": 65}.get(self.cfg.get("panel_key"))
        if old:  # настройки прошлой версии
            self.cfg["keys"] = {**KEYS, "panel": [old, self.cfg["panel_key"]]}
        self.cfg = {k: v for k, v in self.cfg.items() if k in DEFAULTS}
        self.cfg["keys"] = good_keys(self.cfg["keys"])
        if not isinstance(self.cfg["edge"], int) or not 0 <= self.cfg["edge"] <= EDGE_MAX:
            self.cfg["edge"] = DEFAULTS["edge"]
        self.cfg["clear"] = {
            k: v if isinstance(v, int) and 0 <= v <= CLEAR_MAX[k] else DEFAULTS["clear"][k]
            for k, v in ((k, (self.cfg["clear"] or {}).get(k) if isinstance(self.cfg["clear"], dict)
                          else None) for k in CLEAR_MAX)}
        own = self.cfg["colors"] if isinstance(self.cfg["colors"], dict) else {}
        self.cfg["colors"] = {k: v for k, v in own.items() if k in COLORS
                              and isinstance(v, str) and re.fullmatch("#[0-9a-f]{6}", v)}
        globals().update(theme(self.cfg["colors"]))
        self.picking = None      # какой цвет сейчас выбирают
        self.sample_until = 0    # до какого времени висит образец таблички
        self.look_job = None
        self.edge, self.edge_job = self.cfg["edge"], None
        for key in ("pos", "side"):
            v = self.cfg[key]
            ok = isinstance(v, list) and len(v) == 2 and all(isinstance(n, (int, float)) for n in v)
            self.cfg[key] = list(v if ok else DEFAULTS[key])
        nav = self.cfg.get("nav_pos")
        nav_ok = isinstance(nav, list) and len(nav) == 2 and all(isinstance(n, (int, float)) for n in nav)
        self.cfg["nav_pos"] = [int(nav[0]), int(nav[1])] if nav_ok else None
        for key, steps in HOLD.items():
            if self.cfg[key] not in steps:
                self.cfg[key] = DEFAULTS[key]
        self.book = load_prices(self.cfg["shared"])
        self.words = load_words()    # слова-исключения
        self.shared_rows = None      # что сейчас загружено из общей таблицы
        self.sync_now = threading.Event()
        self.wipe_armed = self.wiped = False
        self.sync_loud = False
        self.q = queue.Queue()
        self.busy = False
        self.heard = []  # что прочиталось у курсора без подсказки предмета
        self.popup_was_open = False
        self.hide_job = None
        self.last_job = None     # когда убрать находку с панели
        self.last_hidden = False
        self.started = self.tab_at = 0  # начало распознавания и последнее нажатие Tab
        self.last_pos = cursor_pos()
        self.still_since = time.time()
        self.done_pos = None  # где уже распознавали — не повторять
        self.last_sig = None
        self.next_world = 0

        self.interactive, self.tab, self.alarm = False, "main", False
        self.root = tk.Tk()
        self.build_panel()
        self.build_nav()
        self.build_popup()
        self.game = None          # окно игры, пока оно активно
        self.game_hwnd = None
        self.interactive = False  # панель принимает мышку
        self.opened_at = 0
        self.dialog = False
        self.drag = None
        self.swallow = self.movable = False
        self.nav_drag = None
        self.nav_movable = False
        self.nav_on = False
        self.nav_drawn = None
        self.nav_area = None
        self.nav_xy = (0, 0)
        self.tray = None
        self.update_busy = False
        self.update_lock = threading.Lock()
        self.hold_menu = False
        self.show_event = None

        self.held = set()        # зажатые клавиши: автоповтор не считается нажатием
        self.capture = None      # какую клавишу сейчас назначают
        self.skip_up = None
        keyboard.hook(self.on_key)
        if map_bridge:
            threading.Thread(target=self.watch_map_click, daemon=True, name="MapClick").start()

        if has_russian_ocr():
            self.status(f"Готово. В таблице {len(self.book.rows)} строк.")
        else:
            self.status("В Windows нет распознавания русского текста. Добавьте русский язык: "
                        "Параметры → Время и язык → Язык и регион, затем перезапустите "
                        "программу.", ACC)
        self.root.after(20, self.poll)
        self.root.after(40, self.watch_hover)
        self.root.after(60, self.watch_game)
        self.root.after(80, self.watch_shift)
        self.root.after(100, self.watch_nav)

    # ---------- панель-оверлей ----------
    # Два окна друг над другом: полупрозрачная подложка и поверх неё текст
    # с вырезанным фоном. Так фон прозрачный, а буквы остаются яркими.
    def build_panel(self):
        self.root.withdraw()  # главное окно только держит программу, его не видно
        self.back = tk.Toplevel(self.root, bg=PANEL_BG)
        self.panel = tk.Toplevel(self.root, bg=CLEAR)
        for w in (self.back, self.panel):
            w.withdraw()
            w.overrideredirect(True)
            w.attributes("-topmost", True)
        self.back.attributes("-alpha", self.opacity("panel"))
        self.panel.attributes("-transparentcolor", CLEAR)
        self.line = tk.Frame(self.panel, bg=ACC, height=2)
        self.line.pack(fill="x")
        f = self.inner = tk.Frame(self.panel, bg=CLEAR)
        f.pack(fill="both")

        self.tabs = tk.Frame(f, bg=CLEAR)
        self.tab_btn = {}
        for key, text in (("main", "Цены"), ("settings", "Настройки"),
                          ("keys", "Клавиши"), ("look", "Вид")):
            b = self.button(self.tabs, text, lambda k=key: self.set_tab(k))
            b.pack(side="left", fill="x", expand=True, padx=(0, 4) if key != "look" else 0)
            self.tab_btn[key] = b
        self.body = tk.Frame(f, bg=CLEAR)
        self.body.pack(fill="x", pady=(6, 0))

        # раздел 1: что нашлось и подсказки
        m = self.page_main = tk.Frame(self.body, bg=CLEAR)
        wrap = PANEL_W - 30
        self.lbl_last = tk.Label(m, text="Наведите на предмет", bg=CLEAR, fg=INK,
                                 font=("Segoe UI", 11, "bold"), anchor="w", justify="left",
                                 wraplength=wrap)
        self.lbl_last.pack(fill="x")
        self.lbl_status = tk.Label(m, text="", bg=CLEAR, fg=MUTE, font=("Segoe UI", 9),
                                   anchor="w", justify="left", wraplength=wrap)
        self.keys_full = tk.Label(
            m, bg=CLEAR, fg=MUTE, font=("Segoe UI", 9),
            anchor="w")
        self.btn_sync = self.button(m, "⟳  Обновить цены из таблицы", self.ask_sync)
        self.map_row = tk.Frame(m, bg=CLEAR)
        self.btn_map = self.button(self.map_row, "🗺  Карта", lambda: map_bridge and map_bridge.open_map())
        self.btn_map.pack(side="left", fill="x", expand=True, padx=(0, 3))
        self.btn_gps = self.button(self.map_row, "📡  Live GPS", self.toggle_map_gps)
        self.btn_gps.pack(side="left", fill="x", expand=True)
        self.lbl_sync = tk.Label(m, text="", bg=CLEAR, fg=MUTE, font=("Segoe UI", 9),
                                 anchor="w", justify="left", wraplength=wrap)
        # в игре вместо всего этого одна короткая строка
        self.mini = tk.Frame(m, bg=CLEAR)
        self.mini_dot = tk.Label(self.mini, text="●", bg=CLEAR, font=("Segoe UI", 8))
        self.mini_dot.pack(side="left")
        self.mini_keys = tk.Label(self.mini, bg=CLEAR, fg=MUTE, font=("Segoe UI", 8))
        self.mini_keys.pack(side="left")

        # раздел 2: настройки
        st = self.page_settings = tk.Frame(self.body, bg=CLEAR)
        self.checks = {}
        for key, text in (("auto", "Автоанализ при наведении"),
                          ("only_dayz", "Работать только в игре"),
                          ("hud", "Всегда показывать панель в игре"),
                          ("shared", "Цены из общей таблицы")):
            b = self.button(st, "", lambda k=key: self.flip(k), anchor="w")
            b.pack(fill="x", pady=(0, 3))
            self.checks[key] = (b, text)
        row = tk.Frame(st, bg=BTN)
        row.pack(fill="x", pady=(0, 3))
        self.lbl_delay = tk.Label(row, bg=BTN, fg=INK, font=("Segoe UI", 9), padx=8, pady=4)
        self.lbl_delay.pack(side="left")
        self.button(row, " + ", lambda: self.add_delay(100)).pack(side="right")
        self.button(row, " − ", lambda: self.add_delay(-100)).pack(side="right")
        row = tk.Frame(st, bg=BTN)
        row.pack(fill="x", pady=(0, 3))
        self.lbl_edge = tk.Label(row, bg=BTN, fg=INK, font=("Segoe UI", 9), padx=8, pady=4)
        self.lbl_edge.pack(side="left")
        self.button(row, " + ", lambda: self.add_edge(5)).pack(side="right")
        self.button(row, " − ", lambda: self.add_edge(-5)).pack(side="right")
        self.lbl_hold = {}
        for key in HOLD:
            row = tk.Frame(st, bg=BTN)
            row.pack(fill="x", pady=(0, 3))
            self.lbl_hold[key] = tk.Label(row, bg=BTN, fg=INK, font=("Segoe UI", 9), padx=8, pady=4)
            self.lbl_hold[key].pack(side="left")
            self.button(row, " + ", lambda k=key: self.add_hold(k, 1)).pack(side="right")
            self.button(row, " − ", lambda k=key: self.add_hold(k, -1)).pack(side="right")
        row = tk.Frame(st, bg=CLEAR)
        row.pack(fill="x", pady=(0, 3))
        self.button(row, "Обновить сейчас", self.ask_sync).pack(
            side="left", fill="x", expand=True, padx=(0, 3))
        self.button(row, "Открыть таблицу", self.open_sheet).pack(
            side="left", fill="x", expand=True)
        row = self.row_json = tk.Frame(st, bg=CLEAR)
        row.pack(fill="x", pady=(0, 3))
        self.button(row, "Загрузить свой JSON…", self.load_json, anchor="w").pack(
            side="left", fill="x", expand=True, padx=(0, 3))
        self.btn_sample = self.button(row, "Показать пример", self.flip_json)
        self.btn_sample.pack(side="left")
        self.json_box = tk.Frame(st, bg=CLEAR)
        tk.Label(self.json_box, text=SAMPLE_JSON, bg=BTN, fg=INK, font=("Consolas", 9), padx=8,
                 pady=6, anchor="w", justify="left").pack(fill="x")
        tk.Label(self.json_box, text=SAMPLE_HELP, bg=CLEAR, fg=MUTE, font=("Segoe UI", 9),
                 anchor="w", justify="left", wraplength=wrap).pack(fill="x")
        self.btn_copy = self.button(self.json_box, "Скопировать пример", self.copy_json, anchor="w")
        self.btn_copy.pack(fill="x", pady=(3, 0))
        self.lbl_prices = tk.Label(st, bg=CLEAR, fg=MUTE, font=("Segoe UI", 9),
                                   anchor="w", justify="left", wraplength=wrap)
        self.lbl_prices.pack(fill="x")
        from version import APP_VERSION
        self.lbl_update = tk.Label(st, text=f"Версия {APP_VERSION}. Обновления ставятся сами при следующем запуске.",
                                   bg=CLEAR, fg=MUTE, font=("Segoe UI", 9),
                                   anchor="w", justify="left", wraplength=wrap)
        self.lbl_update.pack(fill="x", pady=(3, 0))
        self.update_win = None
        self.update_msg, self.update_ask, self.update_job = (), False, None
        self.button(st, "Выключить программу", self.quit, fg=ACC,
                    anchor="w").pack(fill="x", pady=(3, 0))
        self.btn_wipe = self.button(st, WIPE_TEXT, self.wipe, fg=MUTE, anchor="w")
        self.btn_wipe.pack(fill="x", pady=(3, 0))

        # раздел 3: клавиши
        kp = self.page_keys = tk.Frame(self.body, bg=CLEAR)
        self.key_btn = {}
        for act, title in KEY_TITLES.items():
            row = tk.Frame(kp, bg=CLEAR)
            row.pack(fill="x", pady=(0, 3))
            tk.Label(row, text=title, bg=BTN, fg=INK, font=("Segoe UI", 9), padx=8, pady=4,
                     anchor="w").pack(side="left", fill="x", expand=True, padx=(0, 3))
            b = self.button(row, "", lambda a=act: self.start_capture(a))
            b.config(width=13)
            b.pack(side="left")
            self.key_btn[act] = b
        self.lbl_keys = tk.Label(kp, bg=CLEAR, fg=MUTE, font=("Segoe UI", 9), anchor="w",
                                 justify="left", wraplength=wrap)
        self.lbl_keys.pack(fill="x")
        self.button(kp, "Вернуть обычные клавиши", self.reset_keys,
                    anchor="w").pack(fill="x", pady=(3, 0))

        # раздел 4: вид
        lk = self.page_look = tk.Frame(self.body, bg=CLEAR)
        self.lbl_clear, self.swatch, self.fixed = {}, {}, set()
        for key in CLEAR_TITLES:
            row = tk.Frame(lk, bg=BTN)
            row.pack(fill="x", pady=(0, 3))
            self.lbl_clear[key] = tk.Label(row, bg=BTN, fg=INK, font=("Segoe UI", 9), padx=8, pady=4)
            self.lbl_clear[key].pack(side="left")
            self.button(row, " + ", lambda k=key: self.add_clear(k, 5)).pack(side="right")
            self.button(row, " − ", lambda k=key: self.add_clear(k, -5)).pack(side="right")
        for role, title in COLOR_TITLES.items():
            row = tk.Frame(lk, bg=CLEAR)
            row.pack(fill="x", pady=(0, 3))
            self.button(row, title, lambda r=role: self.pick(r), anchor="w").pack(
                side="left", fill="x", expand=True, padx=(0, 3))
            b = self.swatch[role] = tk.Label(row, width=6, font=("Segoe UI", 9), pady=4,
                                             cursor="hand2")
            b.bind("<ButtonRelease-1>", lambda e, r=role: self.pick(r))
            b.pack(side="left")
            self.fixed.add(b)
        self.palette = tk.Frame(lk, bg=CLEAR)
        for n, color in enumerate(PALETTE):
            b = tk.Label(self.palette, bg=color, width=3, font=("Segoe UI", 8), cursor="hand2")
            b.bind("<ButtonRelease-1>", lambda e, c=color: self.set_color(c))
            b.grid(row=n // 9, column=n % 9, padx=1, pady=1, sticky="ew")
            self.palette.columnconfigure(n % 9, weight=1)
            self.fixed.add(b)
        self.lbl_look = tk.Label(lk, bg=CLEAR, fg=MUTE, font=("Segoe UI", 9), anchor="w",
                                 justify="left", wraplength=wrap)
        self.lbl_look.pack(fill="x")
        self.button(lk, "Вернуть обычный вид", self.reset_look,
                    anchor="w").pack(fill="x", pady=(3, 0))
        self.hint = tk.Label(f, bg=CLEAR,
                             fg=MUTE, font=("Segoe UI", 9), anchor="w")

        self.prices_info()
        self.layout()
        self.set_tab("main")
        self.hold_last()
        for w in (self.back, self.panel):
            self.make_draggable(w)

    def nav_back_window(self):
        """Подложка блока маршрута: тот же чёрный фон, прозрачность как у панели цен."""
        win = tk.Toplevel(self.root, bg="#0b0b0b")
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-alpha", self.opacity("nav"))
        return win

    def build_nav(self):
        """Стрелка маршрута поверх игры. Подложка полупрозрачная, текст и стрелка яркие."""
        self.nav_back_man = self.nav_back_window()
        self.nav_back_plate = self.nav_back_window()
        self.nav = tk.Toplevel(self.root, bg=CLEAR)
        self.nav.withdraw()
        self.nav.overrideredirect(True)
        self.nav.attributes("-topmost", True)
        self.nav.attributes("-transparentcolor", CLEAR)
        row = tk.Frame(self.nav, bg=CLEAR)
        row.pack()
        self.nav_row = row
        self.nav_man = tk.Frame(row, bg=CLEAR, highlightbackground="#2a2a2a", highlightthickness=1)
        self.nav_arrow = tk.Canvas(self.nav_man, width=42, height=42, bg=CLEAR, highlightthickness=0)
        self.nav_arrow.pack(side="left", padx=(8, 2), pady=7)
        text = tk.Frame(self.nav_man, bg=CLEAR)
        text.pack(side="left", padx=(0, 10), pady=7)
        self.nav_dist = tk.Label(text, text="", bg=CLEAR, fg="#f2f2f2",
                                 font=("Segoe UI", 13, "bold"), anchor="w")
        self.nav_dist.pack(anchor="w")
        self.nav_text = tk.Label(text, text="", bg=CLEAR, fg="#d8d8d8",
                                 font=("Segoe UI", 9), anchor="w")
        self.nav_text.pack(anchor="w")
        plate = tk.Frame(row, bg=CLEAR, highlightbackground="#2a2a2a", highlightthickness=1)
        plate.pack(side="left")
        self.nav_plate = plate
        self.nav_line = tk.Canvas(plate, width=368, height=56, bg=CLEAR, highlightthickness=0)
        self.nav_line.pack(padx=(6, 10), pady=2)
        # Прозрачные места окна мышку не ловят, поэтому за фон блока тянут его подложку.
        for w in (self.nav, row, plate, self.nav_man, self.nav_arrow, text, self.nav_dist, self.nav_text, self.nav_line,
                  self.nav_back_man, self.nav_back_plate):
            w.bind("<Button-1>", self.nav_drag_start)
            w.bind("<B1-Motion>", self.nav_drag_move)
            w.bind("<ButtonRelease-1>", self.nav_drag_end)

    def draw_nav_arrow(self, ang):
        """Стрелка манёвра, как в навигаторе: прямая, плавная, поворот, резкая или разворот."""
        c = self.nav_arrow
        c.delete("all")
        mag = abs(ang)
        kind = "uturn" if mag >= 155 else "sharp" if mag > 115 else "turn" if mag >= 70 else "slight" if mag >= 25 else "straight"
        mirror = ang < 0

        def xy(x, y):
            x, y = x * 42 / 52, y * 42 / 52
            return (42 - x if mirror else x, y)

        def line(points):
            flat = []
            for x, y in points:
                flat.extend(xy(x, y))
            c.create_line(*flat, fill="#e8772a", width=4, capstyle="round", joinstyle="round", smooth=kind in ("slight", "uturn"))

        def head(points):
            flat = []
            for x, y in points:
                flat.extend(xy(x, y))
            c.create_polygon(*flat, fill="#e8772a", outline="#e8772a")

        if kind == "straight":
            line(((26, 44), (26, 18)))
            head(((26, 8), (18, 20), (34, 20)))
        elif kind == "slight":
            line(((19, 44), (19, 30), (22, 20), (34, 14)))
            head(((40, 10), (28, 12), (36, 22)))
        elif kind == "turn":
            line(((18, 44), (18, 22), (36, 22)))
            head(((46, 22), (34, 14), (34, 30)))
        elif kind == "sharp":
            line(((18, 44), (18, 28), (36, 36)))
            head(((42, 40), (30, 32), (38, 26)))
        else:
            line(((16, 44), (16, 18), (20, 10), (32, 10), (36, 18), (36, 34)))
            head(((36, 44), (28, 32), (44, 32)))

    def draw_nav_line(self, pct, left, ride, run, walk, mode):
        """Данные маршрута стоят на линии: оранжевый пройденный участок, ромбы и подписи как у полосы маршрута."""
        c = self.nav_line
        c.delete("all")
        x0, x1, y = 18, 268, 15
        fill = x0 + (x1 - x0) * max(0.0, min(100.0, float(pct or 0))) / 100.0
        c.create_line(x0, y, x1, y, fill="#3d3d3d", width=2)
        if fill > x0 + 0.5:
            c.create_line(x0, y, fill, y, fill="#e8772a", width=2)
        c.create_polygon(x0, y - 5, x0 + 5, y, x0, y + 5, x0 - 5, y, fill="#e8772a", outline="#e8772a")
        end_on = float(pct or 0) >= 99.5
        c.create_polygon(x1, y - 5, x1 + 5, y, x1, y + 5, x1 - 5, y,
                         fill="#e8772a" if end_on else CLEAR,
                         outline="#e8772a" if end_on else "#9a9a9a")
        c.create_polygon(fill, y - 4, fill + 4, y, fill, y + 4, fill - 4, y, fill="#e8772a", outline="#e8772a")
        c.create_text(360, 15, text=self.nav_hud_dist(left), fill="#e8772a", anchor="e",
                      font=("Segoe UI", 12, "bold"))
        face = tkfont.Font(font=("Segoe UI", 9))
        ride_kind = "run" if mode == "foot" else "car"
        ride_lbl = "бег" if mode == "foot" else "авто"
        self.draw_nav_mode(c, ride_kind, 8, f"{ride_lbl} {self.nav_time_text(ride)}", face, "#d8d8d8")
        run_txt = f"бег {self.nav_time_text(run)}"
        walk_txt = f"шаг {self.nav_time_text(walk)}"
        walk_x = 360 - 15 - face.measure(walk_txt)
        run_x = walk_x - 12 - 15 - face.measure(run_txt)
        self.draw_nav_mode(c, "run", run_x, run_txt, face, "#d0d0d0")
        self.draw_nav_mode(c, "walk", walk_x, walk_txt, face, "#d0d0d0")

    def draw_nav_mode(self, c, kind, x, text, face, fill):
        self.draw_nav_glyph(c, kind, x, 34)
        c.create_text(x + 15, 40, text=text, fill=fill, anchor="w", font=face)

    def draw_nav_glyph(self, c, kind, x, y):
        """Маленькая иконка режима тем же оранжевым, что и стрелка поворота."""
        color = "#e8772a"
        if kind == "car":
            c.create_polygon(x + 2, y + 6, x + 4, y + 2, x + 9, y + 2, x + 11, y + 6,
                             fill=color, outline=color)
            c.create_rectangle(x + 1, y + 6, x + 12, y + 8, fill=color, outline=color)
            c.create_oval(x + 2, y + 7, x + 5, y + 10, fill=CLEAR, outline=color)
            c.create_oval(x + 8, y + 7, x + 11, y + 10, fill=CLEAR, outline=color)
            return
        c.create_oval(x + 5, y + 1, x + 8, y + 4, fill=color, outline=color)
        if kind == "run":
            c.create_line(x + 6, y + 4, x + 4, y + 7, fill=color, width=2, capstyle="round")
            c.create_line(x + 5, y + 6, x + 1, y + 5, fill=color, width=2, capstyle="round")
            c.create_line(x + 5, y + 6, x + 9, y + 4, fill=color, width=2, capstyle="round")
            c.create_line(x + 4, y + 7, x + 8, y + 11, fill=color, width=2, capstyle="round")
            c.create_line(x + 4, y + 7, x + 1, y + 10, fill=color, width=2, capstyle="round")
        else:
            c.create_line(x + 6, y + 4, x + 6, y + 7, fill=color, width=2, capstyle="round")
            c.create_line(x + 6, y + 5, x + 3, y + 7, fill=color, width=2, capstyle="round")
            c.create_line(x + 6, y + 5, x + 9, y + 7, fill=color, width=2, capstyle="round")
            c.create_line(x + 6, y + 7, x + 8, y + 11, fill=color, width=2, capstyle="round")
            c.create_line(x + 6, y + 7, x + 4, y + 11, fill=color, width=2, capstyle="round")

    def place_nav(self):
        if not self.nav_area:
            return
        self.nav.update_idletasks()
        w, h = self.nav.winfo_reqwidth(), self.nav.winfo_reqheight()
        plate_w = self.nav_plate.winfo_reqwidth()
        turn_w = max(0, w - plate_w)
        gx, gy, gw, gh = self.nav_area
        pos = self.cfg.get("nav_pos")
        if isinstance(pos, list):
            plate_x, y = int(pos[0]), int(pos[1])
        else:
            plate_x, y = (gw - plate_w) // 2, 16
        plate_x = max(turn_w, min(plate_x, max(turn_w, gw - plate_w)))
        y = max(0, min(y, max(0, gh - h)))
        self.nav_xy = gx + plate_x - turn_w, gy + y
        self.nav.geometry(f"{w}x{h}+{self.nav_xy[0]}+{self.nav_xy[1]}")
        if self.nav.winfo_viewable():
            self.place_nav_back()

    def place_nav_back(self):
        """Подложки встают точно под блоки, зазор между ними остаётся прозрачным."""
        self.nav.update_idletasks()
        self.set_nav_alpha()
        pairs = [(self.nav_back_plate, self.nav_plate, True),
                 (self.nav_back_man, self.nav_man, self.nav_man.winfo_ismapped())]
        for back, widget, on in pairs:
            if not on:
                if back.winfo_viewable():
                    back.withdraw()
                continue
            x = self.nav_xy[0] + self.nav_row.winfo_x() + widget.winfo_x()
            y = self.nav_xy[1] + self.nav_row.winfo_y() + widget.winfo_y()
            back.geometry(f"{widget.winfo_width()}x{widget.winfo_height()}+{x}+{y}")
            # Без этого lift и -topmost ниже возвращают окно на старое место.
            back.update_idletasks()
            if not back.winfo_viewable():
                back.deiconify()
            back.lift()
            back.attributes("-topmost", True)
            make_overlay(back, not self.nav_movable, True)
        self.nav.lift()

    def set_nav_alpha(self):
        alpha = self.opacity("nav")
        self.nav_back_man.attributes("-alpha", alpha)
        self.nav_back_plate.attributes("-alpha", alpha)

    def show_nav(self):
        self.place_nav()
        if not self.nav.winfo_viewable():
            self.nav.deiconify()
        self.place_nav_back()
        self.nav.lift()
        self.nav.attributes("-topmost", True)
        make_overlay(self.nav, not self.nav_movable, True)

    def hide_nav(self):
        for win in (self.nav, self.nav_back_man, self.nav_back_plate):
            if win.winfo_viewable():
                win.withdraw()
        self.nav_movable = False

    def nav_drag_start(self, e):
        if not self.nav_movable or not self.left_shift(e):
            return None
        x, y = cursor_pos()
        self.nav_drag = (x - self.nav.winfo_x(), y - self.nav.winfo_y())
        self.nav_drag_tick()
        return "break"

    def nav_drag_tick(self):
        if not self.nav_drag or not self.nav_area:
            return
        x, y = cursor_pos()
        gx, gy, gw, gh = self.nav_area
        w, h = self.nav.winfo_width(), self.nav.winfo_height()
        nx = max(0, min(x - self.nav_drag[0] - gx, max(0, gw - w)))
        ny = max(0, min(y - self.nav_drag[1] - gy, max(0, gh - h)))
        self.cfg["nav_pos"] = [int(nx + self.nav_plate.winfo_x()), int(ny)]
        self.place_nav()
        if (user32.GetAsyncKeyState(1) | user32.GetAsyncKeyState(2)) & 0x8000:
            self.root.after(10, self.nav_drag_tick)
        else:
            self.nav_drag_stop()

    def nav_drag_stop(self):
        if self.nav_drag:
            self.nav_drag = None
            self.save()

    def nav_drag_move(self, e):
        return "break" if self.nav_drag else None

    def nav_drag_end(self, e):
        if not self.nav_drag:
            return None
        self.nav_drag_stop()
        return "break"

    def nav_dist_text(self, meters):
        meters = float(meters or 0)
        if meters >= 1000:
            return f"{meters / 1000:.2f} км"
        return f"{int(round(meters))} м"

    def nav_hud_dist(self, meters):
        meters = float(meters or 0)
        if meters < 1000:
            return f"{int(round(meters))} м"
        return f"{meters / 1000:.1f}".replace(".", ",") + " км"

    def nav_time_text(self, sec):
        s = max(1, int(round(float(sec or 0))))
        if s < 60:
            return f"{s} сек"
        m = s // 60
        if m < 60:
            return f"{m} мин"
        return f"{m // 60} ч {m % 60} мин"

    def show_nav_maneuver(self, on):
        if on:
            if not self.nav_man.winfo_ismapped():
                self.nav_man.pack(side="left", before=self.nav_plate, padx=(0, 6))
        else:
            self.nav_man.pack_forget()

    def nav_sample(self, state):
        """В настройках блоки видны всегда, чтобы их можно было двигать. Чего нет сейчас, показываем примером."""
        state = dict(state)
        if not state.get("on"):
            state.update(on=True, man=False, mode="car", left=2400, pct=35, car=180, run=480, walk=1200)
        if not state.get("man"):
            state.update(man=True, ang=90, dist=120, text="пример")
        return state

    def watch_nav(self):
        try:
            state = map_bridge.nav_state() if map_bridge else {"on": False}
            front = user32.GetForegroundWindow()
            # Стрелка только пока впереди игра или наше окно. Иначе она висит поверх чужих программ.
            over_game = game_rect() is not None or bool(front and is_ours(front))
            self.nav_area = dayz_rect() if over_game else None
            if map_bridge and self.interactive and self.tab != "main" and over_game:
                state = self.nav_sample(state)
                self.nav_area = self.nav_area or self.area()
            show = bool(state.get("on") and self.nav_area)
            if show:
                man = bool(state.get("man"))
                mode = "foot" if state.get("mode") == "foot" else "car"
                left = float(state.get("left") or 0)
                pct = float(state.get("pct") or 0)
                car = float(state.get("car") or 0)
                run = float(state.get("run") or 0)
                walk = float(state.get("walk") or 0)
                drawn = (man, mode,
                         round(float(state.get("ang") or 0), 1),
                         int(round(float(state.get("dist") or 0))),
                         state.get("text") or "",
                         int(round(left)), round(pct, 1),
                         int(round(car)), int(round(run)), int(round(walk)))
                if drawn != self.nav_drawn:
                    self.show_nav_maneuver(man)
                    if man:
                        self.draw_nav_arrow(drawn[2])
                        self.nav_dist.config(text="сейчас" if drawn[4] == "Развернитесь" and not drawn[3] else f"{drawn[3]} м")
                        self.nav_text.config(text=drawn[4])
                    ride = run if mode == "foot" else car
                    self.draw_nav_line(pct, left, ride, run, walk, mode)
                    self.nav_drawn = drawn
                self.nav_on = True
                if not self.nav_drag:
                    self.show_nav()
            elif self.nav_on or self.nav.winfo_viewable():
                self.nav_on = False
                self.nav_drawn = None
                self.hide_nav()
        except Exception as e:
            log(f"nav: {e}")
        self.root.after(100, self.watch_nav)

    def button(self, parent, text, cmd, fg=None, anchor="center"):
        """Кнопка в стиле оверлея."""
        b = tk.Label(parent, text=text, bg=BTN, fg=fg or INK, font=("Segoe UI", 9), padx=8, pady=4,
                     anchor=anchor, cursor="hand2")
        b.bind("<Enter>", lambda e: b.config(bg=BTN_HOT))
        b.bind("<Leave>", lambda e: b.config(bg=self.button_bg(b)))
        b.bind("<ButtonRelease-1>", lambda e: cmd()
               if 0 <= e.x < b.winfo_width() and 0 <= e.y < b.winfo_height() else None)
        return b

    def button_bg(self, b):
        return BTN_ON if b is self.tab_btn.get(self.tab) else BTN

    def set_tab(self, tab):
        self.tab = tab
        self.capture = None
        self.keys_info()
        self.picking = None
        self.palette.pack_forget()
        self.flip_json(False)
        pages = {"main": self.page_main, "settings": self.page_settings, "keys": self.page_keys,
                 "look": self.page_look}
        for page in pages.values():
            page.pack_forget()
        pages[tab].pack(fill="x")
        self.refresh()

    def layout(self):
        """В игре — только находка и строка клавиш, в меню — всё подробно."""
        for w in (self.lbl_last, self.lbl_status, self.keys_full, self.btn_sync, self.map_row, self.lbl_sync, self.mini):
            w.pack_forget()
        full = self.interactive
        self.inner.config(padx=12 if full else 8, pady=8 if full else 3)
        self.line.config(width=PANEL_W if full else 1)
        self.lbl_last.config(font=("Segoe UI", 11 if full else 10, "bold"))
        if full or not self.last_hidden:
            self.lbl_last.pack(fill="x")
        if full:
            self.lbl_status.pack(fill="x")
            self.keys_full.pack(fill="x", pady=(4, 0))
            self.btn_sync.pack(fill="x", pady=(6, 0))
            if map_bridge:
                self.map_row.pack(fill="x", pady=(4, 0))
            self.lbl_sync.pack(fill="x", pady=(2, 0))
        else:
            if self.alarm:  # серьёзное сообщение не прячем
                self.lbl_status.pack(fill="x")
            self.mini.pack(fill="x")
        self.body.pack_configure(pady=(6, 0) if full else 0)

    def refresh(self):
        """Привести надписи панели в соответствие с настройками."""
        on = self.cfg["auto"]
        self.mini_dot.config(text="●" if on else "○", fg=OK if on else ACC)
        k = {a: v[1] for a, v in self.cfg["keys"].items()}
        self.mini_keys.config(text=f"{k['cursor']} · {k['center']} · {k['auto']} · "
                                   f"{k['panel']} меню")
        self.keys_full.config(text=f"{k['cursor']} под курсором · {k['center']} на земле · "
                                   f"{k['auto']} авто · {k['sync']} цены")
        self.hint.config(text=f"Левый Shift + мышка — двигать · {k['panel']} — закрыть")
        for act, b in self.key_btn.items():
            b.config(text="нажмите…" if self.capture == act else k[act],
                     fg=WARN if self.capture == act else INK)
        for key, (b, text) in self.checks.items():
            b.config(text=("☑  " if self.cfg[key] else "☐  ") + text)
        self.lbl_delay.config(text=f"Задержка наведения: {self.cfg['hover_ms']} мс")
        for key, title in CLEAR_TITLES.items():
            self.lbl_clear[key].config(text=f"{title}: {self.cfg['clear'][key]}%")
        now = {"bg": BG, "ink": INK, "ok": OK, "acc": ACC, "warn": WARN, "mute": MUTE}
        for role, b in self.swatch.items():
            b.config(bg=now[role], text="▼" if self.picking == role else "",
                     fg="#000000" if contrast(now[role], "#000000") > 5 else "#ffffff")
        self.lbl_look.config(text="Выберите цвет из палитры." if self.picking else
                             "Нажмите на строку с цветом, чтобы сменить его.")
        self.lbl_edge.config(text=f"Отступ панели от края: {self.cfg['edge']}")
        for key, title in (("popup_s", "Табличка у предмета"), ("panel_s", "Цена на панели")):
            sec = self.cfg[key]
            self.lbl_hold[key].config(text=f"{title}: " + (f"{sec} сек" if sec else "не убирать"))
        for b in self.tab_btn.values():
            b.config(bg=self.button_bg(b))

    def prices_info(self, text=None, color=None):
        color = color or MUTE
        if not text:
            kind = ("сохранённая копия общей таблицы" if self.cfg["shared"] and store.read(SHARED)
                    else "ваш файл цен" if FROZEN and store.read("prices")
                    else "встроенные цены")
            text = f"{len(self.book.rows)} строк: {kind}"
        self.lbl_prices.config(fg=color, text=text)
        self.lbl_sync.config(fg=color, text=text)

    def wipe(self):
        """Перед удалением программы: первый щелчок спрашивает, второй стирает."""
        if not self.wipe_armed:
            self.wipe_armed = True
            self.btn_wipe.config(text="Точно? Нажмите ещё раз, чтобы стереть", fg=ACC)
            self.root.after(4000, self.wipe_cancel)
            return
        try:
            store.wipe()
        except OSError as e:
            log(f"wipe: {e}")
            self.wipe_cancel()
            self.prices_info("Не удалось стереть данные из реестра", ACC)
            return
        self.wiped = True  # до закрытия ничего больше не записывать
        self.quit()
        try:
            LOG.unlink(missing_ok=True)
        except OSError:
            pass

    def wipe_cancel(self):
        self.wipe_armed = False
        if not self.wiped:
            self.btn_wipe.config(text=WIPE_TEXT, fg=MUTE)

    def flip(self, key):
        self.cfg[key] = not self.cfg[key]
        self.save()
        if key == "shared":
            self.book = load_prices(self.cfg["shared"])
            self.shared_rows = None
            self.prices_info()
            if self.cfg["shared"]:
                self.ask_sync()

    # ---------- общая таблица ----------
    def ask_sync(self):
        if not self.cfg["shared"]:
            self.flip("shared")  # просят цены из таблицы — значит, включаем её
        self.prices_info("Проверяю общую таблицу…")
        self.sync_now.set()

    def open_sheet(self):
        # через проводник: браузер откроется с обычными правами, а не администратора
        subprocess.Popen(["explorer.exe", shared.SHEET_URL])

    def sync_loop(self):
        """Фоновый поток: раз в минуту забирает общую таблицу."""
        self.sync_now.wait(4)   # сначала панель и карта: сохранённые цены уже загружены
        self.sync_now.clear()
        while True:
            if self.cfg["shared"]:
                now = self.shared_rows
                size = len(now) if now else (len(self.book.rows) if store.read(SHARED) else 0)
                rows, msg, ok = fetch_shared(size)
                words = fetch_words() if rows is not None else None
                self.q.put(("shared", rows, msg, ok, words))
            self.sync_now.wait(SYNC_SECONDS)
            self.sync_now.clear()

    def take_shared(self, rows, msg, ok, words=None):
        if self.wiped or not self.cfg["shared"]:
            return  # выключили, пока скачивалось
        if rows is not None and rows != self.shared_rows:
            self.book = PriceBook(rows)
            self.shared_rows = rows
            self.last_sig = None
            try:
                store.write(SHARED, json.dumps(rows, ensure_ascii=False))
            except OSError as e:
                log(f"shared: {e}")
        if words is not None and words != self.words:
            self.words = words
            try:
                store.write("words", json.dumps(words, ensure_ascii=False))
            except OSError as e:
                log(f"words: {e}")
        if self.sync_loud:  # обновляли клавишей — ответить прямо на панели
            self.sync_loud = False
            self.say(f"Цены обновлены: {len(rows)}" if rows is not None else msg.split(":")[0],
                     OK if rows is not None else ACC)
        self.prices_info(msg, OK if ok else WARN)

    def add_delay(self, d):
        self.cfg["hover_ms"] = max(200, min(self.cfg["hover_ms"] + d, 2000))
        self.save()

    # ---------- вид ----------
    def opacity(self, what):
        return max(1 - self.cfg["clear"][what] / 100, 0.01)  # при 0 мышка проходит насквозь

    def set_alpha(self):
        self.back.attributes("-alpha", self.opacity("menu" if self.interactive else "panel"))
        self.win.attributes("-alpha", self.opacity("popup"))
        if getattr(self, "nav_back_plate", None):
            self.set_nav_alpha()

    def add_clear(self, key, d):
        self.cfg["clear"][key] = max(0, min(self.cfg["clear"][key] + d, CLEAR_MAX[key]))
        self.save()
        self.set_alpha()
        if self.look_job:
            self.root.after_cancel(self.look_job)
            self.look_job = None
        if key == "panel":  # показать на самом меню, какой будет панель в игре
            self.back.attributes("-alpha", self.opacity("panel"))
            self.look_job = self.root.after(1500, self.set_alpha)
        elif key == "popup":
            self.show_sample()
        elif key == "nav":
            self.set_nav_alpha()

    def pick(self, role):
        self.picking = None if self.picking == role else role
        if self.picking:
            self.palette.pack(fill="x", pady=(0, 3), before=self.lbl_look)
        else:
            self.palette.pack_forget()
        self.refresh()

    def set_color(self, color):
        if self.picking:
            self.cfg["colors"][self.picking] = color
            self.repaint()

    def reset_look(self):
        self.cfg["colors"] = {}
        self.cfg["clear"] = dict(DEFAULTS["clear"])
        self.set_alpha()
        self.repaint()

    def repaint(self):
        """Сменить цвета у всего, что уже нарисовано."""
        names = ("PANEL_BG", "BG", "CLEAR", "BTN", "BTN_HOT", "BTN_ON", "INK", "OK", "ACC", "WARN", "MUTE")
        new = theme(self.cfg["colors"])
        swap = {globals()[n]: new[n] for n in names}
        globals().update(new)

        def walk(w):
            if w not in self.fixed:
                for opt in ("bg", "fg", "highlightbackground"):
                    try:
                        old = str(w.cget(opt))
                    except tk.TclError:
                        continue
                    if old in swap:
                        w.config(**{opt: swap[old]})
            for c in w.winfo_children():
                walk(c)
        for w in (self.back, self.panel, self.win, self.nav):
            walk(w)
        self.panel.attributes("-transparentcolor", CLEAR)
        self.nav.attributes("-transparentcolor", CLEAR)
        self.save()
        self.show_sample()

    def show_sample(self):
        """Образец таблички рядом с меню — чтобы видеть, что получается."""
        if not self.interactive:
            return
        for w in self.frame.winfo_children():
            w.destroy()
        for text, fg, size in (("AR-15", INK, 12), ("Сержант: " + fmt(15000) + "   9x3", OK, 11),
                               ("Нет в таблице цен", ACC, 11), ("цена не указана", WARN, 11),
                               ("Так выглядит табличка", MUTE, 9)):
            tk.Label(self.frame, text=text, bg=BG, fg=fg, anchor="w",
                     font=("Segoe UI", size, "bold" if size == 12 else "normal")).pack(fill="x")
        self.win.update_idletasks()
        w, area = self.win.winfo_reqwidth(), self.area()
        x = self.panel.winfo_x() + self.panel.winfo_width() + 12
        if x + w > area[0] + area[2]:
            x = self.panel.winfo_x() - w - 12
        self.win.geometry(f"+{x}+{self.panel.winfo_y()}")
        self.sample_until = time.time() + 5
        self.win.deiconify()
        self.win.lift()
        make_overlay(self.win)
        if self.hide_job:
            self.root.after_cancel(self.hide_job)
        self.hide_job = self.root.after(5000, self.win.withdraw)

    def add_edge(self, d):
        self.cfg["edge"] = max(0, min(self.cfg["edge"] + d, EDGE_MAX))
        self.save()
        if self.edge_job:
            self.root.after_cancel(self.edge_job)
        # панель сдвигается чуть погодя, чтобы кнопка не убегала из-под мышки
        self.edge_job = self.root.after(700, self.apply_edge)

    def apply_edge(self):
        self.edge_job = None
        self.edge = self.cfg["edge"]
        self.place_panel()

    def add_hold(self, key, d):
        steps = HOLD[key]
        i = steps.index(self.cfg[key]) + d
        self.cfg[key] = steps[max(0, min(i, len(steps) - 1))]
        self.save()
        if key == "panel_s":
            self.hold_last()

    def say(self, text, fg):
        """Главная строка панели: что нашлось."""
        self.lbl_last.config(text=text, fg=fg)
        self.hold_last()

    def hold_last(self):
        """Показать находку на панели и завести время, когда её убрать."""
        if self.last_job:
            self.root.after_cancel(self.last_job)
            self.last_job = None
        if self.last_hidden:
            self.last_hidden = False
            self.layout()
        if self.cfg["panel_s"]:
            self.last_job = self.root.after(self.cfg["panel_s"] * 1000, self.drop_last)

    def drop_last(self):
        self.last_job = None
        self.last_hidden = True
        self.layout()

    # ---------- клавиши ----------
    def on_key(self, e):
        """Все нажатия на клавиатуре (отдельный поток): только ставит команды в очередь."""
        try:
            code = (e.scan_code, bool(e.is_keypad))
            down = e.event_type == "down"
            if down and code in self.held:
                return  # автоповтор
            (self.held.add if down else self.held.discard)(code)
            if not down and code == self.skip_up:
                self.skip_up = None
                return
            if self.capture:
                if down:
                    self.skip_up = code  # отпускание этой же клавиши — не команда
                    self.q.put(("key", *code, e.name))
                return
            if down and code[0] == 15:  # Tab закрывает инвентарь — табличка больше не нужна
                self.q.put("tab")
            for act, v in self.cfg["keys"].items():
                # у стандартных клавиш третьего числа нет: «/» работает и на цифровом блоке
                if v[0] != code[0] or (len(v) == 3 and bool(v[2]) != code[1]):
                    continue
                # меню — на отпускание, иначе игра не узнает, что клавишу отпустили
                if (act == "panel") != down:
                    self.q.put("toggle" if act == "auto" else act)
                return
        except Exception as ex:
            log(f"key: {ex}")

    def watch_map_click(self):
        """Ctrl + средняя кнопка мыши на открытой игровой карте: маршрут до точки под курсором."""
        was = False
        busy = threading.Event()

        def work(im, game_h):
            try:
                msg = map_bridge.route_to_cursor(im, game_h)
                if msg:
                    self.q.put(("cursor_route", msg))
            except Exception:
                log(traceback.format_exc())
            finally:
                busy.clear()

        while True:
            time.sleep(0.01)
            try:
                mid = bool(user32.GetAsyncKeyState(0x04) & 0x8000)
                pressed, was = mid and not was, mid
                if not pressed or busy.is_set() or self.interactive:
                    continue
                if not user32.GetAsyncKeyState(0x11) & 0x8000:
                    continue
                rect = game_rect()
                if not rect:
                    continue
                im = map_bridge.grab_map_footer(rect)
                busy.set()
                threading.Thread(target=work, args=(im, rect[3]), daemon=True).start()
            except Exception as ex:
                busy.clear()
                log(f"map click: {ex}")
                time.sleep(1)

    def keys_info(self, text=None, color=None):
        color = color or MUTE
        self.lbl_keys.config(fg=color, text=text or "Нажмите на кнопку справа, затем на клавишу.")

    def start_capture(self, act):
        self.capture = None if self.capture == act else act
        self.keys_info("Нажмите новую клавишу. Esc — отмена." if self.capture else None, WARN
                       if self.capture else MUTE)
        self.refresh()

    def take_key(self, scan, keypad, name):
        act, self.capture = self.capture, None
        if not act:
            return
        keys = self.cfg["keys"]
        title = key_title(scan, name, keypad)
        busy = next((a for a, v in keys.items() if a != act and v[0] == scan
                     and (len(v) == 2 or bool(v[2]) == keypad)), None)
        if scan == 1:
            self.keys_info()
        elif scan in BAD_SCANS:
            self.keys_info(f"{BAD_SCANS[scan]} назначить нельзя, выберите другую.", ACC)
        elif busy:
            self.keys_info(f"{title} уже занята: «{KEY_TITLES[busy]}».", ACC)
        else:
            self.cfg["keys"] = {**keys, act: [scan, title, keypad]}
            self.keys_info(f"Готово: «{KEY_TITLES[act]}» — {title}", OK)
            self.save()
            return
        self.refresh()

    def reset_keys(self):
        self.capture = None
        self.cfg["keys"] = good_keys(KEYS)
        self.keys_info("Обычные клавиши возвращены.", OK)
        self.save()

    def flip_json(self, show=None):
        """Показать или спрятать пример файла цен."""
        show = not self.json_box.winfo_manager() if show is None else show
        self.btn_sample.config(text="Скрыть пример" if show else "Показать пример")
        self.btn_copy.config(text="Скопировать пример")
        if show:
            self.json_box.pack(fill="x", pady=(0, 3), after=self.row_json)
        else:
            self.json_box.pack_forget()

    def copy_json(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(SAMPLE_JSON)
        self.btn_copy.config(text="Скопировано — вставьте в Блокнот (Ctrl+V)")

    def load_json(self):
        self.dialog = True
        try:
            path = filedialog.askopenfilename(
                parent=self.panel, title="Новая таблица цен",
                filetypes=[("Таблица цен JSON", "*.json")])
        finally:
            self.dialog = False
            self.opened_at = time.time()
        if path:
            self.use_prices(path)

    def use_prices(self, path):
        try:
            self.book = install_prices(path)
            self.last_sig = None
            note = ""
            if self.cfg["shared"]:  # иначе общая таблица тут же заменила бы этот файл
                self.cfg["shared"] = False
                self.save()
                note = " Общая таблица выключена."
            self.prices_info(f"Загружено: {len(self.book.rows)} строк.{note}", OK)
        except ValueError as e:
            self.prices_info(f"Не загружено: {e}. Цены остались прежние.", ACC)
        except OSError as e:
            log(f"prices: {e}")
            self.prices_info("Не удалось сохранить новые цены.", ACC)

    def save(self):
        if self.wiped:
            return
        self.refresh()
        try:
            store.write("settings", json.dumps(self.cfg, ensure_ascii=False))
        except Exception as e:
            log(f"settings: {e}")

    def status(self, text, color=None):
        color = color or MUTE
        self.lbl_status.config(text=text, fg=color)
        if self.alarm != (color == ACC):
            self.alarm = color == ACC
            self.layout()

    # ---------- перетаскивание с левым Shift ----------
    def make_draggable(self, w):
        w.bindtags(("Drag",) + w.bindtags())
        for c in w.winfo_children():
            self.make_draggable(c)
        self.root.bind_class("Drag", "<Button-1>", self.drag_start)
        self.root.bind_class("Drag", "<B1-Motion>", self.drag_move)
        self.root.bind_class("Drag", "<ButtonRelease-1>", self.drag_end)

    def left_shift(self, e=None):
        """Левый Shift: спрашиваем Windows, а если не ответила — событие мыши."""
        return bool(user32.GetAsyncKeyState(0xA0) & 0x8000) or bool(e and e.state & 1)

    def drag_start(self, e):
        self.swallow = False
        if not (self.interactive or self.movable) or not self.left_shift(e):
            return None
        x, y = cursor_pos()
        self.drag = (x - self.panel.winfo_x(), y - self.panel.winfo_y())
        self.swallow = True  # это перетаскивание, а не нажатие кнопки
        self.drag_tick()
        return "break"

    def drag_tick(self):
        """Панель идёт за курсором, пока зажата кнопка мыши. Положение берётся у Windows:
        в игре события движения до окна доходят не всегда."""
        if not self.drag:
            return
        x, y = cursor_pos()
        gx, gy = self.area()[:2]
        self.anchor(x - self.drag[0] - gx, y - self.drag[1] - gy)
        self.place_panel()
        if (user32.GetAsyncKeyState(1) | user32.GetAsyncKeyState(2)) & 0x8000:
            self.root.after(10, self.drag_tick)
        else:
            self.drag_stop()

    def drag_stop(self):
        if self.drag:
            self.drag = None
            self.save()  # место запоминается навсегда

    def drag_move(self, e):
        return "break" if self.swallow else None

    def drag_end(self, e):
        if not self.swallow:
            return None
        self.swallow = False
        self.drag_stop()
        return "break"

    def watch_shift(self):
        """Без меню: Shift над панелью делает её подвижной, фокус остаётся у игры."""
        try:
            x, y = cursor_pos()
            w = self.panel
            on = bool(not self.interactive and w.winfo_viewable()
                      and (self.drag or (self.left_shift() and not world_view()
                           and 0 <= x - w.winfo_rootx() < w.winfo_width()
                           and 0 <= y - w.winfo_rooty() < w.winfo_height())))
            if on != self.movable:
                self.movable = on
                if w.winfo_viewable():
                    self.panel_mode()
            nav = self.nav
            nav_on = bool(nav.winfo_viewable()
                          and (self.nav_drag or (self.left_shift() and (self.interactive or not world_view())
                               and 0 <= x - nav.winfo_rootx() < nav.winfo_width()
                               and 0 <= y - nav.winfo_rooty() < nav.winfo_height())))
            if nav_on != self.nav_movable:
                self.nav_movable = nav_on
                for win in (nav, self.nav_back_man, self.nav_back_plate):
                    if win.winfo_viewable():
                        make_overlay(win, not self.nav_movable, True)
        except Exception as e:
            log(f"shift: {e}")
        self.root.after(40, self.watch_shift)

    def panel_mode(self):
        for w in (self.back, self.panel):
            make_overlay(w, not (self.interactive or self.movable), not self.interactive)

    # ---------- показ панели ----------
    def area(self):
        """Окно игры, а без неё (меню открыли из значка у часов) — весь экран."""
        return self.game or (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())

    def anchor(self, x, y):
        """Запомнить место. У края — прижать к нему, иначе запомнить левый верхний угол:
        он общий у меню и у маленькой панели."""
        size = self.panel.winfo_reqwidth(), self.panel.winfo_reqheight()
        for i, (at, own, full) in enumerate(zip((x, y), size, self.area()[2:])):
            near, far = at - self.edge, full - own - self.edge - at
            docked = min(near, far) <= SNAP
            self.cfg["side"][i] = int(docked and far < near)
            self.cfg["pos"][i] = 0 if docked else int(at)

    def place_panel(self):
        self.panel.update_idletasks()
        size = self.panel.winfo_reqwidth(), self.panel.winfo_reqheight()
        area = self.area()
        at = []
        for i, (own, full) in enumerate(zip(size, area[2:])):
            if self.cfg["side"][i] and self.cfg["pos"][i]:  # прошлая версия: отступ справа
                self.cfg["pos"][i] = max(1, full - own - self.cfg["pos"][i])
                self.cfg["side"][i] = 0
            last = full - own - self.edge
            want = last if self.cfg["side"][i] else self.cfg["pos"][i]
            at.append(int(max(0, max(self.edge, min(want, last)))))
        for win in (self.back, self.panel):
            win.geometry(f"{size[0]}x{size[1]}+{area[0] + at[0]}+{area[1] + at[1]}")

    def show_panel(self):
        self.place_panel()
        if not self.panel.winfo_viewable():
            for w in (self.back, self.panel):
                w.deiconify()
                w.lift()
            # текст принадлежит подложке, поэтому всегда остаётся над ней
            user32.SetWindowLongPtrW(hwnd(self.panel), -8, hwnd(self.back))
        self.panel_mode()

    def hide_panel(self):
        for w in (self.panel, self.back):
            w.withdraw()

    def set_interactive(self, on):
        """Клавиша меню: панель начинает или перестаёт принимать мышку."""
        self.interactive = on
        self.opened_at = time.time()
        self.set_alpha()
        self.sample_until = 0
        self.win.withdraw()
        self.layout()
        if on:
            self.win.withdraw()
            self.tabs.pack(fill="x", before=self.body)
            self.hint.pack(fill="x", pady=(6, 0))
            self.refresh()
            self.show_panel()
            self.panel.update()
            take_focus(hwnd(self.panel))  # игра отпустит курсор
        else:
            self.drag = None
            self.nav_drag_stop()
            self.tabs.pack_forget()
            self.hint.pack_forget()
            self.set_tab("main")
            back_to_game = is_ours(user32.GetForegroundWindow()) and self.game_hwnd
            if self.game and self.cfg["hud"]:
                self.show_panel()
            else:
                self.hide_panel()
            if back_to_game:
                user32.SetForegroundWindow(self.game_hwnd)

    # ---------- значок у часов ----------
    def start_tray(self):
        try:
            import pystray
        except ImportError:
            return  # при запуске через Python значка может не быть, выход — в настройках
        try:
            # Включаем тёмную тему для системного меню трея на Windows 10/11
            ux = ctypes.windll.uxtheme
            ux[135](2)  # SetPreferredAppMode(ForceDark)
            ux[136]()   # FlushMenuThemes()
        except Exception:
            pass
        img = Image.new("RGB", (64, 64), PANEL)
        d = ImageDraw.Draw(img)
        d.rectangle((2, 2, 61, 61), outline=ACC, width=4)
        d.line((24, 14, 24, 52), fill=OK, width=6)
        d.arc((14, 14, 48, 36), 270, 90, fill=OK, width=6)
        d.line((24, 16, 34, 16), fill=OK, width=6)
        d.line((14, 34, 34, 34), fill=OK, width=6)
        d.line((14, 43, 36, 43), fill=OK, width=5)
        if map_bridge:
            map_bridge.start_server()
            # Windows проверяет большой exe перед запуском окна карты, панель этого не ждёт
            threading.Thread(target=map_bridge.open_map, daemon=True).start()
        self.tray = pystray.Icon("DayZavrPrices", img, "DayzHelper — цены и карта", pystray.Menu(
            pystray.MenuItem("Настройки", lambda: self.q.put("menu"), default=True),
            pystray.MenuItem("Открыть карту (2D / 3D)", lambda: map_bridge and map_bridge.open_map()),
            pystray.MenuItem("Выбрать область мини-карты", lambda: map_bridge and threading.Thread(target=map_bridge.start_gps, kwargs={"reselect": True}, daemon=True).start()),
            pystray.MenuItem("Проверить обновления", lambda: self.q.put("check_update")),
            pystray.MenuItem("Выключить", lambda: self.quit())))

        def ready(icon):
            icon.visible = True
            time.sleep(0.6)
            try:
                icon.notify(f"Программа работает. Панель появится в игре, меню — клавиша "
                            f"{self.cfg['keys']['panel'][1]}", "DayzHelper — цены и карта")
            except Exception:
                pass
        self.tray.run_detached(ready)
        self.root.after(4000, self.keep_tray)

    def keep_tray(self):
        """Windows иногда снимает значок, а программа продолжает работать. Возвращаем его на место."""
        try:
            icon = self.tray
            hwnd_tray = getattr(icon, "_hwnd", None) if icon else None
            if icon and hwnd_tray and icon.visible:
                from pystray._util import win32
                note = win32.NOTIFYICONDATAW()
                note.cbSize = ctypes.sizeof(note)
                note.hWnd = hwnd_tray
                # pystray передаёт номер значка мимо поля структуры, поэтому Windows знает его как 0.
                note.uID = 0
                note.uFlags = win32.NIF_TIP
                note.szTip = icon.title or ""
                if not win32.Shell_NotifyIcon(win32.NIM_MODIFY, note):
                    icon._show()
        except Exception as e:
            log(f"tray: {e}")
        if self.tray:
            self.root.after(4000, self.keep_tray)

    # ---------- всплывающее окошко ----------
    def toggle_map_gps(self):
        if not map_bridge:
            return
        def _run():
            on = map_bridge.toggle_gps()
            try:
                self.root.after(0, lambda: self.btn_gps.config(text="📡  GPS вкл" if on else "📡  Live GPS"))
            except Exception:
                pass
        threading.Thread(target=_run, daemon=True).start()

    def build_popup(self):
        self.win = tk.Toplevel(self.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", self.opacity("popup"))
        self.win.configure(bg=BG)
        self.frame = tk.Frame(self.win, bg=BG, padx=12, pady=10,
                              highlightthickness=2, highlightbackground=ACC)
        self.frame.pack()
        self.win.withdraw()

    def allowed(self):
        """Можно ли сейчас работать: игра активна (или ограничение снято)."""
        if self.interactive:
            return False
        return not self.cfg["only_dayz"] or game_rect() is not None

    def watch_game(self):
        """Всё, что рисуется поверх игры, живёт только пока окно игры активно."""
        try:
            rect, front = game_rect(), user32.GetForegroundWindow()
            if rect:
                self.game, self.game_hwnd = rect, front
            elif not (self.interactive and front and is_ours(front)):
                self.game = None
            foreign = bool(front and not is_ours(front) and not shell_window(front) and not rect)
            if self.interactive and not self.dialog and foreign and time.time() - self.opened_at > 2:
                self.hold_menu = False
                self.set_interactive(False)  # переключились в другую программу
            if (not self.allowed() and self.win.winfo_viewable()
                    and not (self.interactive and time.time() < self.sample_until)):
                self.win.withdraw()
            if self.drag or self.dialog:
                pass
            elif self.interactive or (self.game and self.cfg["hud"]):
                self.show_panel()
            elif self.panel.winfo_viewable():
                self.hide_panel()
            rects = []
            for w in (self.panel, self.nav):
                if w.winfo_viewable():
                    rects.append((w.winfo_rootx(), w.winfo_rooty(),
                                  w.winfo_rootx() + w.winfo_width(),
                                  w.winfo_rooty() + w.winfo_height()))
            OWN_RECTS[:] = rects
        except Exception as e:
            log(f"overlay: {e}")
        self.root.after(150, self.watch_game)

    # ---------- наведение ----------
    def watch_hover(self):
        try:
            pos = cursor_pos()
            dayz_ok = self.allowed()
            if self.cfg["auto"] and dayz_ok and world_view():
                # ходим по миру: курсора нет, раз в ~1,5 с смотрим, что в центре экрана
                if not self.busy and time.time() >= self.next_world:
                    self.next_world = time.time() + max(1.2, self.cfg["hover_ms"] / 400)
                    self.start("auto", hide=False)
                self.root.after(40, self.watch_hover)
                return
            if abs(pos[0] - self.last_pos[0]) + abs(pos[1] - self.last_pos[1]) > 6:
                self.last_pos, self.still_since = pos, time.time()
            elif (self.cfg["auto"] and not self.busy
                  and time.time() - self.still_since >= self.cfg["hover_ms"] / 1000
                  and (self.done_pos is None
                       or abs(pos[0] - self.done_pos[0]) + abs(pos[1] - self.done_pos[1]) > 20)
                  and dayz_ok):
                self.done_pos = pos
                self.start("auto")
        except Exception as e:
            log(f"hover: {e}")
        self.root.after(40, self.watch_hover)

    # ---------- очередь ----------
    def poll(self):
        try:
            while True:
                cmd = self.q.get_nowait()
                if cmd == "toggle":
                    if not (self.interactive or self.allowed()):
                        continue  # клавиша нажата в другой программе
                    self.flip("auto")
                    self.status("Автоанализ " + ("включён" if self.cfg["auto"] else "выключен"))
                elif cmd == "tab":
                    self.tab_at = time.time()
                    self.win.withdraw()
                elif cmd == "sync":
                    if self.interactive or self.allowed():
                        self.sync_loud = True
                        self.say("Обновляю цены…", MUTE)
                        self.ask_sync()
                elif isinstance(cmd, tuple) and cmd[0] == "key":
                    self.take_key(*cmd[1:])
                elif isinstance(cmd, tuple) and cmd[0] == "cursor_route":
                    self.say(cmd[1], OK if cmd[1].startswith("Маршрут") else WARN)
                elif isinstance(cmd, tuple) and cmd[0] == "update":
                    self.show_update(*cmd[1:])
                elif isinstance(cmd, tuple):
                    self.take_shared(*cmd[1:])
                elif cmd == "panel":
                    if self.dialog:
                        pass  # клавиша нажата в окне выбора файла
                    elif self.interactive:
                        self.hold_menu = False
                        self.set_interactive(False)
                    elif game_rect():
                        self.set_interactive(True)
                elif cmd == "menu":
                    self.hold_menu = True
                    if not self.interactive:
                        self.set_interactive(True)
                        self.set_tab("settings")
                    else:
                        self.show_panel()
                elif isinstance(cmd, str) and cmd.startswith("map_"):
                    if map_bridge:
                        map_bridge.push_cmd(cmd)
                elif cmd == "check_update":
                    threading.Thread(target=self.check_update, kwargs={"manual": True}, daemon=True).start()
                elif cmd == "quit":
                    self.quit()
                    return
                elif cmd == "done":
                    self.show(*self.result)
                elif self.allowed():
                    self.done_pos = cursor_pos()
                    self.last_sig = None
                    self.start("key" if cmd == "cursor" else cmd)
        except queue.Empty:
            pass
        except Exception:
            log(traceback.format_exc())
        self.root.after(20, self.poll)

    def start(self, mode, hide=True):
        self.started = time.time() if not self.busy else self.started
        if self.busy:
            return
        self.busy = True
        self.popup_was_open = hide and bool(self.win.winfo_viewable())
        if hide:
            self.win.withdraw()  # иначе программа прочитает своё же окошко
        self.status("Распознаю…")
        threading.Thread(target=self.work, args=(mode,), daemon=True).start()

    def work(self, mode):
        try:
            t = time.time()
            if self.popup_was_open:  # дать своей табличке исчезнуть с экрана
                time.sleep(0.06)
            img, pos, focus, where = grab(mode)
            lines, found, near, ru_near = [], [], [], []
            tip = box = None
            heard = []
            page = {}
            still = None
            if where == "cursor" and mode == "auto":
                def still(at=pos):
                    now = cursor_pos()
                    return abs(now[0] - at[0]) <= 20 and abs(now[1] - at[1]) <= 20
            if where == "cursor":
                looked = -1
                for n, deep in enumerate(TOOLTIP_TRIES):
                    if n:  # подсказка могла ещё не проявиться — новый снимок
                        time.sleep(0.12)
                        img2, pos2, focus2, where2 = grab(mode)
                        if (where2 != "cursor" or abs(pos2[0] - pos[0]) > 20
                                or abs(pos2[1] - pos[1]) > 20):
                            break  # мышку увели — этот предмет уже не нужен
                        if img2.size == img.size and img2.tobytes() == img.tobytes():
                            if tip:
                                break  # картинка та же — перечитывать незачем
                            if deep <= looked:
                                continue
                        img, pos, focus = img2, pos2, focus2
                    looked, page = deep, {}
                    tip, found, box = read_tooltip(img, focus, self.book, deep=deep, still=still, page=page)
                    if found or (tip and n):  # не нашли — проверить ещё одним снимком
                        break
                pos = (pos, (pos[0] - focus[0] + box[0], pos[1] - focus[1] + box[1])
                       if box else None)
            if tip:
                ru_near = [(tip, 0)]
            if DEBUG:
                lines = [(g[0], 0) for g in getattr(ocr_lines, "geom", [])]
            if where == "center":  # предмет на земле
                found, ru_near = read_world(img, focus, self.book, mode == "auto")
                heard = [x for x, _ in ru_near if plausible_name(x)]
            elif not box:  # подсказки нет: окно торговца
                pic = prepare(img)
                for lang in OCR_LANGS:
                    if still and not still():
                        raise Moved
                    got = page[lang] if lang in page else ocr_lines(pic, lang, focus)
                    lines += got
                    ms = 82
                    if lang == "ru":
                        heard = [x for x, _ in near_lines(got, where) if plausible_name(x)]
                        # без подсказки в инвентаре случайный текст за название не выдаём:
                        # он виден на панели, но табличка у мышки не выскакивает
                        if not (where == "cursor" and mode == "auto"):
                            ru_near = near_lines(got, where)
                    near = near_lines(lines, where)
                    # сначала только ближайшая подпись (и её перенос на вторую строку)
                    found = self.book.match(near[:2], min_score=ms)
                    if not found and not (near and plausible_name(near[0][0])):
                        found = self.book.match(near, min_score=ms)
                    if found:
                        break
            if DEBUG:
                d = (Path(sys.executable).parent if FROZEN else HERE) / "debug"
                d.mkdir(exist_ok=True)
                img.save(d / "last.png")
                (d / "last.txt").write_text(
                    "\n".join(f"{dist:5d}  {txt}" for txt, dist in lines), encoding="utf-8")
            seen = [txt for txt, _ in sorted(ru_near, key=lambda x: x[1])
                    if tip or plausible_name(txt)]  # из подсказки верим и коротким: «Мед»
            if mode == "auto":  # слова-исключения: ни таблички, ни строки на панели
                if any(excluded(x, self.words) for x in seen):
                    seen = []
                heard = [x for x in heard if not excluded(x, self.words)]
            close = bool(seen)
            self.heard = heard
            self.result = (found, pos, seen, mode, where, close, time.time() - t)
        except Moved:
            self.heard = []
            self.result = ([], cursor_pos(), [], mode, "cursor", False, 0)
        except Exception as e:
            log(traceback.format_exc())
            self.heard = []
            self.result = ([], cursor_pos(), [f"Ошибка: {e}"], mode, "cursor", True, 0)
        finally:
            self.busy = False
            self.q.put("done")

    def show(self, found, pos, seen, mode, where, close, took):
        if mode == "auto" and where == "center" and not found:
            # идём по миру: надписи без цены — только на панели, табличка не выскакивает
            if seen:
                self.say("Нет в таблице: " + seen[0][:60], ACC)
                self.status("Не найдено")
            return
        sig = found[0][0] if found else (seen[0] if seen else "")
        if found:
            r0 = found[0][2]
            best = max((r["sell"] or 0 for r in r0), default=0)
            unknown = any(r["sell"] == 0 for r in r0)
            self.say(f"{r0[0]['name'].split(' (')[0]} — "
                     + (fmt(best) if best else "цена не указана" if unknown else "не берут"),
                     OK if best else WARN)
            self.status(f"Найдено за {took:.1f} с")
        else:
            if seen or self.heard:
                self.say("Нет в таблице: " + (seen or self.heard)[0][:60], ACC)
                self.status("Не найдено")
            else:
                self.status("Рядом с курсором нет текста")
                self.lbl_last.config(fg=MUTE)  # это прошлая находка, не нынешняя
        if mode == "auto":
            if not found and not close:
                return  # рядом с курсором нет текста — молчим
            if where == "center" and sig == self.last_sig and self.win.winfo_viewable():
                self.extend_popup()
                return
            if where == "center" and sig == self.last_sig:
                return  # этот предмет уже показывали, он всё ещё перед глазами
        if not self.allowed() or self.tab_at > self.started:
            return  # пока распознавали, игру свернули или нажали Tab
        self.last_sig = sig

        for w in self.frame.winfo_children():
            w.destroy()

        def L(text, **kw):
            tk.Label(self.frame, text=text, bg=BG, anchor="w", justify="left", **kw).pack(fill="x")

        if not found:
            if seen:
                L(seen[0][:60], fg=INK, font=("Segoe UI", 12, "bold"))
                L("Нет в таблице цен", fg=ACC, font=("Segoe UI", 11))
            else:
                L("Текст не распознан", fg=ACC, font=("Segoe UI", 11, "bold"))
                L("Наведите курсор на предмет и дождитесь подсказки",
                  fg=MUTE, font=("Segoe UI", 9))
        if found and found[0][1] >= 97:
            found = found[:1]  # уверенное совпадение — без «или, возможно»
        else:
            found = [f for f in found if f[1] >= found[0][1] - 6][:2] if found else []
        for i, (key, score, rows) in enumerate(found):
            if i:
                tk.Frame(self.frame, height=1, bg="#323a32").pack(fill="x", pady=6)
                L("или, возможно:", fg=MUTE, font=("Segoe UI", 9))
            L(rows[0]["name"].split(" (")[0], fg=INK, font=("Segoe UI", 12, "bold"))
            notes = []
            for r in sorted(rows, key=lambda r: -(r["sell"] or -1)):
                if r["sell"] is None:
                    txt, col = f"{r['trader']}: не берёт", ACC
                elif r["sell"] == 0:
                    txt, col = f"{r['trader']}: цена не указана", WARN
                else:
                    txt, col = f"{r['trader']}: {fmt(r['sell'])}", OK
                extra = f"   {r['size']}" + (f" · вмещает {r['cap']}" if r.get("cap") else "")
                if len(rows) > 1 and "(" in r["name"]:
                    extra += "  " + r["name"][r["name"].index("("):]
                L(txt + extra, fg=col, font=("Segoe UI", 11))
                if r.get("note") and r["note"] not in notes:
                    notes.append(r["note"])
            for n in notes:
                L(n, fg=WARN, font=("Segoe UI", 10, "bold"))
            if any(w in key for w in USES_BAR):
                L("Продаётся только с полной полоской использований",
                  fg=MUTE, font=("Segoe UI", 9))

        self.win.update_idletasks()
        x, y = pos
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        if where == "cursor" and isinstance(x, tuple):
            x, y = place_popup(x, y, w, h, sw, sh)
        x, y = int(min(x, sw - w - 10)), int(min(y, sh - h - 10))
        self.win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.win.deiconify()
        self.win.lift()
        make_overlay(self.win)
        self.extend_popup()

    def extend_popup(self):
        if self.hide_job:
            self.root.after_cancel(self.hide_job)
        self.hide_job = self.root.after(self.cfg["popup_s"] * 1000, self.win.withdraw)

    def restart_for_update(self):
        """Закрыть программу: установщик дождётся выхода, подменит exe и запустит его снова."""
        try:
            import updater
            updater.release_and_install()
        except Exception:
            log(traceback.format_exc())
            self.show_update("Не удалось начать установку. Она пройдёт при следующем запуске.", None)
            return
        self.quit()

    def quit(self):
        if map_bridge:
            try:
                map_bridge.shutdown()
            except Exception:
                pass
        os._exit(0)  # трей и Tk не должны удерживать процесс после «Выключить»

    def wake(self):
        """Повторный запуск EXE: вернуть карту и настройки уже работающей копии."""
        if map_bridge:
            threading.Thread(target=map_bridge.focus_map, daemon=True).start()
        self.q.put("menu")

    def watch_show(self):
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.WaitForSingleObject.restype = ctypes.c_uint
        while self.show_event:
            if kernel32.WaitForSingleObject(self.show_event, 0xFFFFFFFF) == 0:
                self.wake()

    def run(self):
        if map_bridge:
            # Сообщение об обновлении хранится в файле. Прошлый запуск мог оставить «скачано»,
            # хотя новая версия уже установлена.
            map_bridge.set_update("")
        self.start_tray()
        threading.Thread(target=self.sync_loop, daemon=True).start()
        # Обновление качается сотнями мегабайт: пусть запуск сначала закончится
        self.root.after(20000, lambda: threading.Thread(target=self.check_update, daemon=True).start())
        threading.Thread(target=self.watch_show, daemon=True).start()
        threading.Thread(target=self.clean_leftovers, daemon=True).start()
        self.root.mainloop()

    def clean_leftovers(self):
        """Старые временные папки убираем, когда запуск уже позади и диск свободен."""
        time.sleep(45)
        try:
            import updater
            updater.cleanup()
        except Exception:
            log(traceback.format_exc())

    def show_update(self, text, pct=None, ready=False, manual=False):
        """Показать ход обновления: строка в меню, полоска на карте и отдельное окно."""
        self.lbl_update.config(text=text)
        if map_bridge:
            map_bridge.set_update(text, pct, ready)
        if not text:
            return
        news = ready and self.update_msg[2:3] != (True,)
        self.update_msg = (text, pct, ready)
        # Загрузка в фоне идёт молча. Окно — если проверку просили или пора перезапускать.
        self.update_ask = self.update_ask or manual or news
        self.update_window()
        if news and self.tray:
            try:
                self.tray.notify(text, "DayzHelper — цены и карта")
            except Exception:
                pass

    def update_window(self):
        """Посреди игры окно не выскакивает: ждём, пока человек из неё выйдет или откроет меню."""
        if self.update_job:
            self.root.after_cancel(self.update_job)
            self.update_job = None
        if not self.update_ask:
            return
        shown = self.update_win is not None and self.update_win.alive()
        if not shown and game_rect() and not self.interactive:
            self.update_job = self.root.after(1500, self.update_window)
            return
        if not shown:
            import updater
            self.update_win = updater.UpdateDialog(self.root, on_restart=self.restart_for_update)
        elif self.update_win.hidden and self.update_msg[2] and not self.update_win.ready and game_rect():
            self.update_job = self.root.after(1500, self.update_window)
            return
        self.update_win.set(*self.update_msg)

    def check_update(self, manual=False):
        with self.update_lock:
            if self.update_busy:
                busy = True
            else:
                self.update_busy = True
                busy = False
        if busy:
            if manual:
                self.q.put(("update", *(self.update_msg or ("Проверка обновлений уже идёт…", None, False)), True))
            return

        def report(text, pct=None, ready=False):
            self.q.put(("update", text, pct, ready, manual))

        try:
            import updater
            updater.check_and_download(report, manual=manual)
        except Exception:
            log(traceback.format_exc())
            if manual:
                self.q.put(("update", "Не удалось проверить обновления.", None, False, True))
        finally:
            self.update_busy = False


if __name__ == "__main__":
    try:
        if len(sys.argv) == 5 and sys.argv[1] == "--check":
            store.adopt_old_files()
            self_check(*sys.argv[2:])
        else:
            # окна у программы нет, второй запуск легко не заметить
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CreateEventW.restype = ctypes.c_void_p
            kernel32.OpenEventW.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_wchar_p]
            kernel32.OpenEventW.restype = ctypes.c_void_p
            kernel32.SetEvent.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            mutex = kernel32.CreateMutexW(None, False, "DayZavrPrices-one")
            if ctypes.get_last_error() == 183:
                # Новая копия слушает DayZavrPrices-show и сама открывает карту.
                # Старая сборка событие не создаёт — тогда остаётся прежнее окно.
                show = None
                for _ in range(20):
                    show = kernel32.OpenEventW(0x0002, False, "DayZavrPrices-show")
                    if show:
                        break
                    time.sleep(0.05)
                if show:
                    kernel32.SetEvent(show)
                    kernel32.CloseHandle(show)
                else:
                    user32.MessageBoxW(None, "Программа уже работает: значок у часов.\n"
                                             "Панель появится, когда вы вернётесь в игру.",
                                       "DayzHelper", 0x40040)
            else:
                import updater
                if updater.launch_pending():
                    if map_bridge:
                        map_bridge.release_exe()
                    os._exit(0)
                show = kernel32.CreateEventW(None, False, False, "DayZavrPrices-show")
                store.adopt_old_files()
                app = App()
                app.show_event = show
                app.run()
    except Exception:
        log(traceback.format_exc())
        try:
            import tkinter.messagebox as mb
            mb.showerror("DayzHelper", f"Программа не запустилась. Подробности в файле:\n{LOG}")
        except Exception:
            pass
