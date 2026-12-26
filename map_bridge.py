"""Встроенный сервер 2D/3D карты и Live GPS для единого DayZavrPrices.exe.

В собранном EXE файлы карты приклеены в конец самого EXE как ZIP-архив (map/...),
и отдаются браузеру напрямую из памяти без распаковки на диск.
При запуске из исходников файлы берутся из папки ./map/.
"""
from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import shutil
import sys
import threading
import time
import urllib.parse
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 28765

# Путь к live_tracker.py при запуске из исходников
_ROOT = Path(__file__).resolve().parent
if str(_ROOT / "map" / "tools") not in sys.path:
    sys.path.insert(0, str(_ROOT / "map" / "tools"))

import live_tracker as lt  # noqa: E402

# В собранном EXE сохраняем выбранную область мини-карты рядом с EXE
if getattr(sys, "frozen", False):
    lt.CFG_PATH = Path(sys.executable).resolve().parent / "live_tracker.json"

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
    """Читает файлы карты либо из ZIP в конце EXE, либо из папки ./map/."""

    def __init__(self) -> None:
        self._zf: zipfile.ZipFile | None = None
        self._lock = threading.Lock()
        self._dir: Path | None = None
        if getattr(sys, "frozen", False) and zipfile.is_zipfile(sys.executable):
            self._zf = zipfile.ZipFile(sys.executable, "r")
        else:
            self._dir = _ROOT / "map"

    def read(self, rel_path: str) -> bytes | None:
        rel = rel_path.lstrip("/")
        if not rel or rel.endswith("/"):
            rel += "index.html"
        # Защита от выхода за пределы каталога
        parts = [p for p in rel.split("/") if p and p != "."]
        if any(p == ".." for p in parts):
            return None
        clean = "/".join(parts)

        if self._zf is not None:
            key = "map/" + clean
            with self._lock:
                try:
                    return self._zf.read(key)
                except KeyError:
                    return None
        if self._dir is not None:
            p = self._dir / Path(*parts)
            if p.is_file():
                return p.read_bytes()
        return None


_ASSETS = _AssetStore()
_SERVER: ThreadingHTTPServer | None = None
_CMDS: list[str] = []
_CMDS_LOCK = threading.Lock()
_UPDATE = {"text": "", "pct": None}
_UPDATE_LOCK = threading.Lock()


def _update_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DayZavrPrices"
    base.mkdir(parents=True, exist_ok=True)
    return base / "update.json"


def set_update(text: str, pct=None) -> None:
    payload = {"text": text or "", "pct": pct}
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
            return {"text": data.get("text") or "", "pct": data.get("pct")}
    except (OSError, json.JSONDecodeError):
        pass
    with _UPDATE_LOCK:
        return dict(_UPDATE)


def push_cmd(cmd: str) -> None:
    with _CMDS_LOCK:
        _CMDS.append(cmd)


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
    def log_message(self, fmt, *args):
        return

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        no_cache = ctype.startswith(("application/json", "text/html", "text/css", "application/javascript"))
        self.send_header("Cache-Control", "no-store" if no_cache else "public, max-age=3600")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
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

        if path == "/api/prices":
            raw_prices = _load_prices_bytes()
            self._send(200, raw_prices, "application/json; charset=utf-8")
            return

        if path == "/api/cmds":
            with _CMDS_LOCK:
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


def start_server() -> bool:
    """Поднимает локальный HTTP-сервер карты и /pos (безопасно вызывать повторно)."""
    global _SERVER
    if _SERVER is not None:
        return True
    try:
        _SERVER = ThreadingHTTPServer(("127.0.0.1", PORT), _Handler)
        threading.Thread(target=_SERVER.serve_forever, daemon=True, name="MapServer").start()
        return True
    except OSError:
        # Порт уже занят (например, запущен отдельный live_tracker.py)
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


def _kill_tree(pid: int) -> None:
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    for child in list(_descendant_pids(pid)) + [pid]:
        handle = kernel32.OpenProcess(0x0001, False, child)  # PROCESS_TERMINATE
        if handle:
            kernel32.TerminateProcess(handle, 0)
            kernel32.CloseHandle(handle)


def open_map() -> None:
    """Открывает карту отдельным окном приложения (WebView2); при ошибке — в браузере."""
    global _MAP_PROC
    start_server()
    if _MAP_PROC is not None and _MAP_PROC.poll() is None:
        return
    import subprocess
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--map-window"]
    else:
        cmd = [sys.executable, str(_ROOT / "map_bridge.py"), "--map-window"]
    try:
        import updater
        _MAP_PROC = subprocess.Popen(cmd, env=updater.child_env())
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
        if buf.value in ("DayzHelper — карта", "DayZavr — карта") and user32.IsWindowVisible(hwnd):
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
    for name in ("Cache", "Code Cache", "GPUCache"):
        for d in base.rglob(name):
            if d.is_dir():
                shutil.rmtree(d, ignore_errors=True)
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
    subprocess.run(cmd, env=updater.child_env())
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
    return start_gps(reselect=False)


if __name__ == "__main__":
    if "--select-region" in sys.argv:
        select_region_cli()
    elif "--map-window" in sys.argv:
        map_window_main()
