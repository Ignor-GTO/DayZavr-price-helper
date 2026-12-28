"""Встроенный сервер 2D/3D карты и Live GPS для единого DayZavrPrices.exe.

В собранном EXE файлы карты лежат внутри самого EXE (см. mappack.py)
и отдаются браузеру напрямую, без распаковки на диск.
При запуске из исходников файлы берутся из папки ./map/.
"""
from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 28765

# Путь к live_tracker.py при запуске из исходников
_ROOT = Path(__file__).resolve().parent
if str(_ROOT / "map" / "tools") not in sys.path:
    sys.path.insert(0, str(_ROOT / "map" / "tools"))

lt = None


def _load_tracker() -> None:
    global lt
    import live_tracker
    lt = live_tracker
    # В собранном EXE сохраняем выбранную область мини-карты рядом с EXE
    if getattr(sys, "frozen", False):
        lt.CFG_PATH = Path(sys.executable).resolve().parent / "live_tracker.json"


# Окну карты GPS не нужен: без него оно не тянет numpy и распознавание (0,3 с и десятки МБ памяти)
if "--map-window" not in sys.argv:
    _load_tracker()

_MIME_EXTRA = {
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
    ".wasm": "application/wasm",
    ".bin": "application/octet-stream",
}


class _AssetStore:
    """Читает файлы карты либо из самого EXE, либо из папки ./map/.

    EXE открывается при первом обращении: процессам без сервера он не нужен.
    """

    def __init__(self) -> None:
        self._pack = None
        self._lock = threading.Lock()
        self._dir = None if getattr(sys, "frozen", False) else _ROOT / "map"

    def _open(self):
        with self._lock:
            if self._pack is None:
                import mappack
                self._pack = mappack.Pack(Path(sys.executable))
            return self._pack

    def close(self) -> None:
        with self._lock:
            if self._pack is not None:
                self._pack.close()
                self._pack = None

    def read(self, rel_path: str) -> bytes | None:
        rel = rel_path.lstrip("/")
        if not rel or rel.endswith("/"):
            rel += "index.html"
        # Защита от выхода за пределы каталога
        parts = [p for p in rel.split("/") if p and p != "."]
        if any(p == ".." for p in parts):
            return None
        clean = "/".join(parts)

        if self._dir is None:
            return self._open().read(clean)
        p = self._dir / Path(*parts)
        return p.read_bytes() if p.is_file() else None


_ASSETS = _AssetStore()
_SERVER: ThreadingHTTPServer | None = None
_CMDS: list[str] = []                # клавиши для карты на этом компьютере
_REMOTE_CMDS: list[tuple] = []       # (номер, время, команда) для устройств с трансляцией
_CMD_SEQ = 0
_LOCAL_SEEN = _REMOTE_SEEN = 0.0     # когда карта последний раз спрашивала команды
_CMDS_LOCK = threading.Lock()
_MAP_TITLES = ("DayzHelper — карта", "DayZavr — карта")
_UPDATE = {"text": "", "pct": None, "ready": False}
_UPDATE_LOCK = threading.Lock()
_SHARE = {"on": False, "token": ""}
_SHARE_LOCK = threading.Lock()
_SHARE_READY = False
_FIREWALL_RULE = "DayzHelper map"


def _update_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DayZavrPrices"
    base.mkdir(parents=True, exist_ok=True)
    return base / "update.json"


def set_update(text: str, pct=None, ready=False) -> None:
    payload = {"text": text or "", "pct": pct, "ready": bool(ready)}
    with _UPDATE_LOCK:
        _UPDATE.update(payload)
    try:
        _update_path().write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def read_update() -> dict:
    # Окно карты — отдельный процесс и может держать порт само, поэтому статус
    # скачивания читается из общего файла, а не только из памяти этого процесса.
    try:
        data = json.loads(_update_path().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {"text": data.get("text") or "", "pct": data.get("pct"), "ready": bool(data.get("ready"))}
    except (OSError, json.JSONDecodeError):
        pass
    with _UPDATE_LOCK:
        return dict(_UPDATE)


def _map_window() -> str:
    """Окно карты на этом компьютере: "open", "min" (свёрнуто) или "" (закрыто)."""
    try:
        import ctypes
        user32 = ctypes.WinDLL("user32")
        user32.FindWindowW.restype = ctypes.c_void_p
        user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        user32.IsIconic.argtypes = user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        for title in _MAP_TITLES:
            hwnd = user32.FindWindowW(None, title)
            if hwnd and user32.IsWindowVisible(hwnd):
                return "min" if user32.IsIconic(hwnd) else "open"
    except Exception:
        pass
    return ""


def _remote_leads(window: str) -> bool:
    """Карты на экране компьютера нет: клавиши достаются устройству с трансляцией."""
    if window:
        return window == "min"
    return time.time() - _LOCAL_SEEN > 1.5      # карту могли открыть и в обычном браузере


def _push_remote(cmd: str) -> None:
    global _CMD_SEQ
    with _CMDS_LOCK:
        _CMD_SEQ += 1
        _REMOTE_CMDS.append((_CMD_SEQ, time.time(), cmd))
        del _REMOTE_CMDS[:-32]


def push_cmd(cmd: str) -> None:
    window = _map_window()
    if _remote_leads(window) and time.time() - _REMOTE_SEEN < 2.5:
        if cmd != "map_gps":
            _push_remote(cmd)
            return
        if not window:
            # Мини-карту читает компьютер, поэтому GPS переключаем здесь, устройству — только сообщение
            threading.Thread(target=lambda: _push_remote("gps_on" if toggle_gps() else "gps_off"),
                             daemon=True).start()
            return
    elif not window and _remote_leads(window):
        return      # карты нет нигде: не копим, иначе всё выполнится разом при открытии
    with _CMDS_LOCK:
        _CMDS.append(cmd)


def grab_map_footer(rect):
    """Снимок подвала игровой карты. Делается сразу при нажатии, пока курсор не сдвинулся."""
    from PIL import Image
    import mss
    with mss.MSS() as sct:
        raw = sct.grab(lt.cursor_box(rect))
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")


def route_to_cursor(im, game_h: int) -> str:
    """Строит на нашей карте маршрут от игрока до точки под курсором игровой карты.
    "" — игровая карта закрыта, иначе текст для панели."""
    me, pos = asyncio.run(lt.read_cursor_coords(im, game_h))
    if me is None:
        return ""
    if pos is None:
        return "Не удалось прочитать координаты курсора"
    window = _map_window()
    if not window and _remote_leads(window) and time.time() - _REMOTE_SEEN >= 2.5:
        return "Сначала открой карту DayzHelper"
    x, z = (int(round(v)) for v in pos)
    mx, mz = (int(round(v)) for v in me)
    push_cmd(f"route_to:{x}:{z}:{mx}:{mz}")
    return f"Маршрут до {x} {z}"


def _remote_cmds(query: dict) -> dict:
    """Команды для устройства с трансляцией. Каждое помнит свой номер, поэтому их может быть несколько."""
    global _REMOTE_SEEN
    try:
        after = int((query.get("after") or ["-1"])[0])
    except ValueError:
        after = -1
    lead = _remote_leads(_map_window())
    now = time.time()
    with _CMDS_LOCK:
        _REMOTE_SEEN = now
        cmds = [c for n, ts, c in _REMOTE_CMDS if n > after >= 0 and now - ts < 3]
        seq = _CMD_SEQ
    return {"cmds": cmds, "seq": seq, "lead": lead, "shared": _SHARED["v"]}


# Ник, обмен с друзьями, маршрут, метки и фильтры с карты компьютера: второе устройство показывает их же.
_SHARED = {"v": 0}


_SHARED_TIMER: threading.Timer | None = None


def _share_filters(raw) -> dict:
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key in ("places", "grid", "tiers", "marks"):
        if key in raw:
            out[key] = bool(raw[key])
    if "tiersOpacity" in raw:
        try:
            out["tiersOpacity"] = max(20, min(100, int(raw["tiersOpacity"])))
        except (TypeError, ValueError):
            pass
    for key in ("events", "zones", "usages", "cats", "folded"):
        val = raw.get(key)
        if isinstance(val, list):
            out[key] = [str(x)[:48] for x in val[:240]]
    if isinstance(raw.get("lootHi"), str):
        out["lootHi"] = raw["lootHi"][:80]
    return out


def set_shared(data: dict) -> None:
    global _SHARED, _SHARED_TIMER
    keep = {k: data.get(k) for k in ("name", "url", "on", "marks", "routes")}
    keep["filters"] = _share_filters(data.get("filters"))
    _SHARED = {**keep, "v": time.time_ns() // 1_000_000}
    # Маршрут «от меня» меняется каждую секунду: пишем на диск не чаще раза в 5 секунд
    if _SHARED_TIMER is None or not _SHARED_TIMER.is_alive():
        _SHARED_TIMER = threading.Timer(5, _save_shared)
        _SHARED_TIMER.daemon = True
        _SHARED_TIMER.start()


def _save_shared() -> None:
    try:
        _share_path().with_name("shared.json").write_text(
            json.dumps(_SHARED, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _load_shared() -> None:
    """После перезапуска программы карту на компьютере могут не открыть: берём сохранённое."""
    global _SHARED
    try:
        data = json.loads(_share_path().with_name("shared.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(data, dict) and data.get("v") and not _SHARED["v"]:
        _SHARED = data


def _map_alive() -> bool:
    """Карта на этом компьютере есть: открыта, свёрнута или работает в обычном браузере."""
    return bool(_map_window()) or time.time() - _LOCAL_SEEN < 1.5


def nick_set() -> bool:
    """Ник игрока задан. Его присылает карта этого компьютера, см. share_sync.js."""
    return bool(str(_SHARED.get("name") or "").strip())


# Кнопки «Следить», «Курс» и выбранный друг общие для всех карт. Состояние лежит в _SHARE_VIEW, его читают устройства.
_ADOPT = False      # нажали на устройстве, а карта на компьютере об этом ещё не знает


def _button_cmds() -> list[str]:
    view = share_view()
    # «Курс» раньше: он сам включает слежение, и порядок наоборот испортил бы «Следить»
    who = [f"who:{view['who']}"] if "who" in view else []
    return who + [f"{k}_{'on' if view[k] else 'off'}" for k in ("rot", "follow") if k in view]


def set_buttons(query: dict, local: bool) -> dict:
    global _ADOPT
    new = {k: query[k][0] == "1" for k in ("follow", "rot") if query.get(k)}
    if query.get("who"):
        new["who"] = query["who"][0][:40]       # пустая строка — следим за собой
    with _SHARE_VIEW_LOCK:
        _SHARE_VIEW.update(new)
    if new and not local:
        _ADOPT = True
        if _map_alive():
            with _CMDS_LOCK:
                _CMDS.extend(_button_cmds())
    return share_view()


def remote_gps(on: bool) -> dict:
    """Включить или выключить GPS по просьбе второго устройства."""
    if on and not nick_set():
        return {"ok": False, "why": "nick"}
    if on and _read_region() is None:
        return {"ok": False, "why": "region"}   # область мини-карты выделяют мышкой на компьютере
    if on != _GPS_ON:
        if _map_alive():
            with _CMDS_LOCK:
                _CMDS.append("gps_start" if on else "gps_stop")     # карта переключит сама, и её кнопка не соврёт
        elif on:
            threading.Thread(target=start_gps, daemon=True).start()
        else:
            stop_gps()
    return {"ok": True}


_SHARE_VIEW = {}
_SHARE_VIEW_LOCK = threading.Lock()

# Подсказка поворота для окна поверх игры. Карта присылает её, пока ведёт маршрут.
_NAV_LOCK = threading.Lock()
_NAV = {
    "on": False, "man": False, "dist": 0.0, "ang": 0.0, "text": "",
    "left": 0.0, "pct": 0.0, "car": 0.0, "run": 0.0, "walk": 0.0, "mode": "car", "ts": 0.0,
}


def _nav_num(query: dict, name: str) -> float:
    try:
        return float((query.get(name) or ["0"])[0])
    except ValueError:
        return 0.0


def set_nav(query: dict) -> dict:
    on = (query.get("on") or ["0"])[0] == "1"
    man = (query.get("man") or ["0"])[0] == "1"
    dist = _nav_num(query, "dist")
    ang = _nav_num(query, "ang")
    left = _nav_num(query, "left")
    pct = _nav_num(query, "pct")
    car = _nav_num(query, "car")
    run = _nav_num(query, "run")
    walk = _nav_num(query, "walk")
    mode = str((query.get("mode") or ["car"])[0])[:8]
    text = str((query.get("text") or [""])[0])[:48]
    if mode not in ("car", "foot"):
        mode = "car"
    if not on or not (0.0 <= left <= 80000.0) or min(car, run, walk) < 0.0 or max(car, run, walk) > 200000.0:
        on, man, dist, ang, text, left, pct, car, run, walk, mode = False, False, 0.0, 0.0, "", 0.0, 0.0, 0.0, 0.0, 0.0, "car"
    elif not man or not (0.0 <= dist <= 500.0) or not (-180.0 <= ang <= 180.0):
        man, dist, ang, text = False, 0.0, 0.0, ""
    if on and not (0.0 <= pct <= 100.0):
        pct = 0.0
    with _NAV_LOCK:
        _NAV.update({
            "on": on, "man": man, "dist": round(dist, 1), "ang": round(ang, 1), "text": text,
            "left": round(left, 1), "pct": round(pct, 1), "car": round(car, 1), "run": round(run, 1), "walk": round(walk, 1),
            "mode": mode, "ts": time.time(),
        })
        return dict(_NAV)


def nav_state() -> dict:
    with _NAV_LOCK:
        state = dict(_NAV)
    age = round(time.time() - state["ts"], 2) if state["ts"] else None
    state["age"] = age
    if age is None or age > 3.5:
        state["on"] = False
    return state


def share_view() -> dict:
    with _SHARE_VIEW_LOCK:
        return dict(_SHARE_VIEW)


def set_share_view(query: dict) -> dict:
    def one(name):
        return (query.get(name) or [""])[0]

    try:
        view = {
            "map": one("map")[:24],
            "zoom": float(one("zoom")),
            "x": float(one("x")),
            "z": float(one("z")),
            "base": one("base")[:12],
            "follow": one("follow") != "0",
            "rot": one("rot") == "1",
            "who": one("who")[:40],
        }
    except ValueError:
        return share_view()
    if not view["map"]:
        return share_view()
    global _ADOPT
    with _SHARE_VIEW_LOCK:
        _ADOPT = False
        _SHARE_VIEW.clear()
        _SHARE_VIEW.update(view)
        return dict(_SHARE_VIEW)


def _share_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DayZavrPrices"
    base.mkdir(parents=True, exist_ok=True)
    return base / "share.json"


def _load_share() -> None:
    global _SHARE_READY
    if _SHARE_READY:
        return
    _SHARE_READY = True
    _load_shared()
    try:
        data = json.loads(_share_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    token = str(data.get("token") or "")
    if len(token) < 8:
        token = secrets.token_urlsafe(9)
    with _SHARE_LOCK:
        _SHARE["token"] = token
        _SHARE["on"] = bool(data.get("on"))
    _save_share()
    if _SHARE["on"]:
        # netsh отвечает секунду и дольше, запуск программы его не ждёт
        threading.Thread(target=_firewall, args=(True,), daemon=True).start()


def _save_share() -> None:
    with _SHARE_LOCK:
        payload = {"on": bool(_SHARE["on"]), "token": _SHARE["token"]}
    try:
        _share_path().write_text(json.dumps(payload), encoding="utf-8")
    except OSError:
        pass


def _firewall(allow: bool) -> bool:
    subprocess.run(
        ["netsh", "advfirewall", "firewall", "delete", "rule", f"name={_FIREWALL_RULE}"],
        capture_output=True, text=True,
    )
    if not allow:
        return True
    done = subprocess.run(
        ["netsh", "advfirewall", "firewall", "add", "rule", f"name={_FIREWALL_RULE}",
         "dir=in", "action=allow", "protocol=TCP", f"localport={PORT}", "profile=any"],
        capture_output=True, text=True,
    )
    return done.returncode == 0


def _lan_ips() -> list[str]:
    found: list[str] = []

    def add(ip: str) -> None:
        if ip and not ip.startswith("127.") and not ip.startswith("169.254.") and ip not in found:
            found.append(ip)

    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.settimeout(0.2)
        probe.connect(("1.1.1.1", 80))
        add(probe.getsockname()[0])
        probe.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except OSError:
        pass
    return found


def share_info() -> dict:
    _load_share()
    with _SHARE_LOCK:
        on = bool(_SHARE["on"])
        token = _SHARE["token"]
    urls = [f"http://{ip}:{PORT}/?k={urllib.parse.quote(token)}" for ip in _lan_ips()] if on else []
    return {"on": on, "url": urls[0] if urls else "", "urls": urls, "firewall": True}


def set_share(on: bool) -> dict:
    _load_share()
    with _SHARE_LOCK:
        if not _SHARE["token"]:
            _SHARE["token"] = secrets.token_urlsafe(9)
        _SHARE["on"] = bool(on)
    _save_share()
    fw = _firewall(bool(on))
    info = share_info()
    info["firewall"] = fw
    return info


def _is_local(host: str) -> bool:
    return host in ("127.0.0.1", "::1", "::ffff:127.0.0.1") or host.startswith("127.")


def _cookie(header: str, name: str) -> str:
    for part in (header or "").split(";"):
        if "=" not in part:
            continue
        key, value = part.strip().split("=", 1)
        if key == name:
            return urllib.parse.unquote(value)
    return ""


def _share_allowed(handler) -> tuple[bool, str | None]:
    _load_share()
    with _SHARE_LOCK:
        on = bool(_SHARE["on"])
        token = _SHARE["token"]
    if not on or not token:
        return False, None
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(handler.path).query)
    given = (query.get("k") or [""])[0] or _cookie(handler.headers.get("Cookie") or "", "dzshare")
    if given != token:
        return False, None
    cookie = None
    if (query.get("k") or [""])[0] == token:
        cookie = f"dzshare={urllib.parse.quote(token)}; Path=/; SameSite=Lax"
    return True, cookie


def _load_prices_bytes() -> bytes:
    """Возвращает актуальный prices.json (сначала из хранилища синхронизации, затем встроенный)."""
    try:
        import store
        for key in ("prices.shared", "prices"):
            data = store.read(key)
            if isinstance(data, str) and data.lstrip().startswith("["):
                return data.encode("utf-8")
            if isinstance(data, list) and data:
                return json.dumps(data, ensure_ascii=False).encode("utf-8")
    except Exception:
        pass
    for base in (Path(getattr(sys, "_MEIPASS", _ROOT)), _ROOT):
        p = base / "prices.json"
        if p.is_file():
            return p.read_bytes()
    return b"[]"
_GPS_THREAD: threading.Thread | None = None
_GPS_STOP = threading.Event()
_GPS_ON = False


class _Handler(BaseHTTPRequestHandler):
    # Карта спрашивает позицию и команды 20 раз в секунду. Без постоянного соединения
    # на каждый вопрос создавались новый сокет и новый поток.
    protocol_version = "HTTP/1.1"
    timeout = 60                      # молчащее соединение закрываем, поток не висит
    wbufsize = 64 * 1024              # заголовки и ответ уходят одним куском
    disable_nagle_algorithm = True

    def log_message(self, fmt, *args):
        return

    def _send(self, code: int, body: bytes, ctype: str, cookie: str | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        no_cache = ctype.startswith(("application/json", "text/html", "text/css", "application/javascript"))
        self.send_header("Cache-Control", "no-store" if no_cache else "public, max-age=3600")
        cookie = cookie or getattr(self, "_share_cookie", None)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        # Только карта на этом компьютере. JSON-заголовок чужой сайт в браузере подставить не может.
        path = urllib.parse.urlsplit(self.path).path
        size = int(self.headers.get("Content-Length") or 0)
        is_json = (self.headers.get("Content-Type") or "").startswith("application/json")
        if path != "/api/shared" or not _is_local(self.client_address[0]) or not is_json or not 0 < size < 4_000_000:
            self.close_connection = True      # тело не читали, соединение дальше не годится
            self._send(403, b'{"ok":false}', "application/json; charset=utf-8")
            return
        try:
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("не объект")
        except ValueError:
            self._send(400, b'{"ok":false}', "application/json; charset=utf-8")
            return
        set_shared(data)
        self._send(200, b'{"ok":true}', "application/json; charset=utf-8")

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        local = _is_local(self.client_address[0])
        cookie = None
        if not local:
            allowed, cookie = _share_allowed(self)
            if not allowed:
                msg = "Трансляция карты выключена или ссылка неверная. Включите её в настройках карты на компьютере."
                self._send(403, msg.encode("utf-8"), "text/plain; charset=utf-8")
                return
            # Менять трансляцию может только компьютер. Клавиши устройство получает,
            # когда карта на компьютере закрыта или свёрнута.
            if path == "/api/cmds":
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                self._send(200, json.dumps(_remote_cmds(query)).encode("utf-8"), "application/json; charset=utf-8", cookie)
                return
            if path in ("/api/gps/start", "/api/gps/stop"):
                self._send(200, json.dumps(remote_gps(path.endswith("start"))).encode("utf-8"),
                           "application/json; charset=utf-8", cookie)
                return
            if path in ("/api/share", "/api/share/start", "/api/share/stop"):
                self._send(403, b'{"ok":false}', "application/json; charset=utf-8", cookie)
                return
        if path == "/api/nav":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            if local and (query.get("set") or [""])[0] == "1":
                body = json.dumps(set_nav(query), ensure_ascii=False).encode("utf-8")
            else:
                body = json.dumps(nav_state(), ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return
        if path == "/api/share":
            self._send(200, json.dumps(share_info(), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return
        if path == "/api/share/start":
            self._send(200, json.dumps(set_share(True), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return
        if path == "/api/share/stop":
            self._send(200, json.dumps(set_share(False), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return
        self._share_cookie = cookie
        if path == "/api/shared":
            self._send(200, json.dumps(_SHARED, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return
        if path == "/pos":
            with lt.STATE_LOCK:
                d = dict(lt.STATE)
            d["age"] = round(time.time() - d["ts"], 2) if d.get("ts") else None
            d["running"] = _GPS_ON
            self._send(200, json.dumps(d, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        if path == "/api/update":
            body = json.dumps(read_update(), ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return

        if path == "/api/version":
            from version import APP_VERSION
            body = json.dumps({"version": APP_VERSION}, ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return

        if path == "/api/buttons":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True)
            body = json.dumps(set_buttons(query, local), ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return

        if path == "/api/view":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            # Вид карты задаёт только компьютер с игрой. Телефон его читает.
            if local and (query.get("set") or [""])[0] == "1":
                body = json.dumps(set_share_view(query), ensure_ascii=False).encode("utf-8")
            else:
                body = json.dumps(share_view(), ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return

        if path == "/api/prices":
            raw_prices = _load_prices_bytes()
            self._send(200, raw_prices, "application/json; charset=utf-8")
            return

        if path == "/api/cmds":
            global _LOCAL_SEEN
            with _CMDS_LOCK:
                _LOCAL_SEEN = time.time()
                cmds = list(_CMDS)
                _CMDS.clear()
            self._send(200, json.dumps({"cmds": cmds}).encode("utf-8"), "application/json; charset=utf-8")
            return

        if path == "/api/gps/start":
            threading.Thread(target=start_gps, kwargs={"reselect": False}, daemon=True).start()
            self._send(200, b'{"ok":true}', "application/json; charset=utf-8")
            return

        if path == "/api/gps/stop":
            stop_gps()
            self._send(200, b'{"ok":true}', "application/json; charset=utf-8")
            return

        data = _ASSETS.read(path)
        if data is None:
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        ext = os.path.splitext(path if path and not path.endswith("/") else "index.html")[1].lower()
        ctype = _MIME_EXTRA.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream"
        self._send(200, data, ctype)


class _MapServer(ThreadingHTTPServer):
    # На Windows повторное использование порта пускает второй сервер на тот же 28765.
    # Карта тогда читает чужой /pos, и метка прыгает между двумя состояниями.
    allow_reuse_address = False


def _local_server_ready() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/version", timeout=0.4) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_server() -> bool:
    """Поднимает локальный HTTP-сервер карты и /pos (безопасно вызывать повторно)."""
    global _SERVER
    if _SERVER is not None:
        return True
    try:
        _load_share()
        # 0.0.0.0 — чтобы карту можно было открыть с телефона в той же сети.
        # Запросы не с этого компьютера проходят только при включённой трансляции и верной ссылке.
        _SERVER = _MapServer(("0.0.0.0", PORT), _Handler)
        threading.Thread(target=_SERVER.serve_forever, daemon=True, name="MapServer").start()
        return True
    except OSError:
        # Порт уже занят основным процессом или отдельным live_tracker.py
        return False


_MAP_PROC = None


def owns_pid(pid: int) -> bool:
    """Окно карты запущено этим процессом, в том числе дочерний процесс сборщика EXE."""
    if not pid or _MAP_PROC is None or _MAP_PROC.poll() is not None:
        return False
    if pid == _MAP_PROC.pid:
        return True
    return pid in _descendant_pids(_MAP_PROC.pid)


def _descendant_pids(root_pid: int) -> set[int]:
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return set()
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    parent_of = {}
    try:
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            parent_of[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    found = set()
    changed = True
    while changed:
        changed = False
        for pid, parent in parent_of.items():
            if pid not in found and (parent == root_pid or parent in found):
                found.add(pid)
                changed = True
    return found


def _kill_tree(pid: int, wait: float = 4.0) -> None:
    """Закрыть процесс с потомками и дождаться их выхода.

    Пока они живы, файлы в папке распаковки заняты, и Windows не даёт её удалить.
    """
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handles = []
    for child in [pid] + list(_descendant_pids(pid)):
        handle = kernel32.OpenProcess(0x0001 | 0x00100000, False, child)  # TERMINATE | SYNCHRONIZE
        if handle:
            kernel32.TerminateProcess(handle, 0)
            handles.append(handle)
    end = time.monotonic() + wait
    for handle in handles:
        kernel32.WaitForSingleObject(handle, max(0, int((end - time.monotonic()) * 1000)))
        kernel32.CloseHandle(handle)


def open_map() -> None:
    """Открывает карту отдельным окном приложения (WebView2); при ошибке — в браузере."""
    global _MAP_PROC
    start_server()
    if _MAP_PROC is not None and _MAP_PROC.poll() is None:
        return
    with _CMDS_LOCK:
        _CMDS.clear()       # нажатия, которые прошлое окно не успело забрать
        if _ADOPT:
            _CMDS.extend(_button_cmds())    # пока карты не было, кнопки переключили на втором устройстве
        if _GPS_ON:
            _CMDS.append("gps_start")       # GPS уже работает: кнопка на карте должна это показать
    import subprocess
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--map-window"]
    else:
        cmd = [sys.executable, str(_ROOT / "map_bridge.py"), "--map-window"]
    try:
        import updater
        _MAP_PROC = subprocess.Popen(cmd, env=updater.shared_env())
    except Exception:
        webbrowser.open(f"http://127.0.0.1:{PORT}/")


def focus_map() -> None:
    """Повторный запуск: открыть карту или вывести уже открытое окно вперёд."""
    import ctypes
    from ctypes import wintypes

    open_map()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _each(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(hwnd, buf, 64)
        if buf.value in _MAP_TITLES and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
            return False
        return True

    for _ in range(40):
        found.clear()
        user32.EnumWindows(_each, 0)
        if found:
            user32.ShowWindow(found[0], 9)  # SW_RESTORE
            user32.SetForegroundWindow(found[0])
            return
        time.sleep(0.1)


def release_exe() -> None:
    """Отпустить файл программы, чтобы установщик мог его подменить."""
    _ASSETS.close()


def shutdown() -> None:
    """Закрывает окно карты и GPS при выходе из программы."""
    global _MAP_PROC
    stop_gps()
    if _MAP_PROC is not None and _MAP_PROC.poll() is None:
        try:
            _kill_tree(_MAP_PROC.pid)
        except Exception:
            try:
                _MAP_PROC.terminate()
            except Exception:
                pass
    _MAP_PROC = None


def map_window_main() -> None:
    """Точка входа процесса окна карты."""
    # Сервер и GPS живут в основном процессе. Свой сервер окну карты не нужен:
    # второй слушатель на том же порту отдаёт другую позицию, и метка улетает.
    # Ждём с запасом: при запуске вместе с игрой основной процесс отвечает не сразу.
    for _ in range(150):
        if _local_server_ready():
            break
        time.sleep(0.1)
    else:
        _load_tracker()
        start_server()
    try:
        import webview
    except Exception:
        webbrowser.open(f"http://127.0.0.1:{PORT}/")
        return
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DayZavrPrices" / "webview"
    base.mkdir(parents=True, exist_ok=True)
    # Сбрасываем только кэш страниц (HTML/JS/CSS), localStorage с метками и настройками не трогаем.
    # Иначе WebView2 может показать старые скрипты, и кнопки перестают реагировать.
    # Скрипты меняются только с версией программы, на каждом запуске чистить незачем.
    from version import APP_VERSION
    stamp = base / "cache_version.txt"
    try:
        fresh = stamp.read_text(encoding="utf-8") == APP_VERSION
    except OSError:
        fresh = False
    if not fresh or not getattr(sys, "frozen", False):
        for name in ("Cache", "Code Cache", "GPUCache"):
            for d in list(base.rglob(name)):
                if d.is_dir():
                    shutil.rmtree(d, ignore_errors=True)
        try:
            stamp.write_text(APP_VERSION, encoding="utf-8")
        except OSError:
            pass

    class _WinApi:
        # Имена с «_» pywebview не обходит. Публичная ссылка на окно давала бесконечную
        # рекурсию (w.native.AccessibilityObject...) и окно карты зависало при запуске.
        def __init__(self):
            self._w = None
            self._max = False
        def minimize(self):
            if self._w: self._w.minimize()
        def toggle_max(self):
            if not self._w: return
            if self._max: self._w.restore(); self._max = False
            else: self._w.maximize(); self._max = True
        def close(self):
            if self._w: self._w.destroy()

    # Если есть второй монитор — открываем карту на нём, иначе на основном
    target, width, height = None, 1500, 920
    try:
        screens = list(webview.screens or [])
        if screens:
            target = screens[1] if len(screens) > 1 else screens[0]
            width = max(900, min(1500, target.width - 80))
            height = max(600, min(920, target.height - 80))
    except Exception:
        target = None

    api = _WinApi()
    api._w = webview.create_window("DayzHelper — карта", f"http://127.0.0.1:{PORT}/?v={int(time.time())}",
                                  width=width, height=height, min_size=(900, 600),
                                  screen=target,
                                  frameless=True, easy_drag=False,
                                  background_color="#15191b", js_api=api)
    # private_mode=False — метки, маршруты и настройки (localStorage) сохраняются между запусками
    webview.start(private_mode=False, storage_path=str(base))


def gps_on() -> bool:
    return _GPS_ON


def _gps_worker(region: dict):
    global _GPS_ON
    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        task = loop.create_task(lt.tracker_loop(region, 0.35))

        async def _watch():
            while not _GPS_STOP.is_set():
                await asyncio.sleep(0.2)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        loop.run_until_complete(_watch())
        loop.close()
    except Exception as e:
        with lt.STATE_LOCK:
            lt.STATE["err"] = str(e)
    finally:
        _GPS_ON = False


def select_region_cli() -> None:
    """Точка входа отдельного процесса: окно выбора области мини-карты (свой Tk, свой поток)."""
    try:
        cfg = lt.select_region_gui()
    except SystemExit:
        return
    lt.CFG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def _read_region() -> dict | None:
    try:
        cfg = json.loads(lt.CFG_PATH.read_text(encoding="utf-8"))
        if all(k in cfg for k in ("left", "top", "width", "height")):
            return cfg
    except Exception:
        pass
    return None


def _select_region_subprocess() -> dict | None:
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--select-region"]
    else:
        cmd = [sys.executable, str(_ROOT / "map_bridge.py"), "--select-region"]
    import subprocess
    import updater
    subprocess.run(cmd, env=updater.shared_env())
    return _read_region()


def start_gps(reselect: bool = False) -> bool:
    global _GPS_THREAD, _GPS_ON
    start_server()
    if _GPS_ON and not reselect:
        return True
    stop_gps()
    region = None if reselect else _read_region()
    if region is None:
        region = _select_region_subprocess()
    if region is None:
        return False
    _GPS_STOP.clear()
    _GPS_ON = True
    _GPS_THREAD = threading.Thread(target=_gps_worker, args=(region,), daemon=True, name="LiveGPS")
    _GPS_THREAD.start()
    return True


def stop_gps() -> None:
    global _GPS_ON
    _GPS_STOP.set()
    _GPS_ON = False
    with lt.STATE_LOCK:
        lt.STATE["ok"] = False


def toggle_gps() -> bool:
    if _GPS_ON:
        stop_gps()
        return False
    if not nick_set():
        # Ник спрашивает карта. Она же включит GPS, когда его зададут
        if not _map_alive():
            open_map()
        with _CMDS_LOCK:
            _CMDS.append("gps_start")
        return False
    return start_gps(reselect=False)


if __name__ == "__main__":
    if "--select-region" in sys.argv:
        select_region_cli()
    elif "--map-window" in sys.argv:
        map_window_main()
