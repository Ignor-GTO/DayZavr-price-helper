"""Снимает 3D-карту строго сверху и складывает подложку «3D» для 2D-карты: tiles/<карта>/3d/{z}/{x}/{y}.webp.

  py -3 tools\\render_2d.py [карта]          (по умолчанию chernarus; нужны данные tools\\export_3d.py)

Рисует сам 3D-просмотрщик (3d.html?render=2d) в Edge/Chrome без окна; этот скрипт отдаёт ему файлы,
принимает готовые тайлы самого подробного уровня и потом собирает из них уменьшенные уровни.
Прерванную съёмку можно продолжить тем же запуском: готовые тайлы пропускаются.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
PORT = 8791
TOP = 7                      # самый подробный уровень 2D-карты: тайл 256 px = 128 м
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True


def make_handler(out, done, failed=None):
    class H(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/render/have":
                have = [f"{p.parent.name}_{p.stem}" for p in (out / str(TOP)).glob("*/*.webp")]
                body = json.dumps(have).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            m = re.fullmatch(r"/render/tile/(\d+)/(\d+)/(\d+)", self.path)
            if m:
                z, x, y = m.groups()
                f = out / z / x / f"{y}.webp"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(data)
            elif self.path == "/render/log":
                msg = data.decode("utf-8", "replace")
                log(msg)
                if failed is not None and msg.startswith("ОШИБКА"):
                    failed.set()
            elif self.path == "/render/done":
                done.set()
            self.send_response(204)
            self.end_headers()
    return H


def pyramid(out, n_top):
    """Уровни TOP-1 … 0: каждый тайл — уменьшенные вдвое четыре тайла уровня ниже."""
    n = n_top
    for z in range(TOP - 1, -1, -1):
        n = (n + 1) // 2
        for x in range(n):
            for y in range(n):
                im = Image.new("RGB", (512, 512), (29, 43, 51))
                any_ = False
                for dx in (0, 1):
                    for dy in (0, 1):
                        f = out / str(z + 1) / str(2 * x + dx) / f"{2 * y + dy}.webp"
                        if f.exists():
                            im.paste(Image.open(f).convert("RGB"), (dx * 256, dy * 256))
                            any_ = True
                if any_:
                    f = out / str(z) / str(x) / f"{y}.webp"
                    f.parent.mkdir(parents=True, exist_ok=True)
                    im.resize((256, 256), Image.LANCZOS).save(f, "WEBP", quality=86, method=4)
        log(f"  уровень {z}: {n}×{n}")


def add_base(key):
    """Добавляет «3d» в список подложек карты в data/<карта>.js (без полной пересборки)."""
    f = ROOT / "data" / f"{key}.js"
    s = f.read_text(encoding="utf-8")
    m = re.search(r'"bases":\[([^\]]*)\]', s)
    if m and '"3d"' not in m.group(1):
        f.write_text(s[:m.end(1)] + ',"3d"' + s[m.end(1):], encoding="utf-8")


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else "chernarus"
    world = json.loads((ROOT / "data" / "3d" / key / "world.json").read_text(encoding="utf-8"))
    out = ROOT / "tiles" / key / "3d"
    n_top = -(-int(world["size"]) // 128)
    done, failed = threading.Event(), threading.Event()
    srv = Server(("127.0.0.1", PORT), partial(make_handler(out, done, failed), directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    exe = next((b for b in BROWSERS if Path(b).exists()), None)
    if not exe:
        sys.exit("не найден Edge или Chrome")
    url = f"http://127.0.0.1:{PORT}/3d.html?map={key}&render=2d"
    log(f"{key}: снимаю {n_top}×{n_top} тайлов уровня {TOP} через {Path(exe).name}")
    try:
        for attempt in range(1, 11):
            prof = tempfile.mkdtemp(prefix="dz_render_")
            failed.clear()
            proc = subprocess.Popen([exe, "--headless=new", f"--user-data-dir={prof}", "--use-angle=d3d11",
                                     "--enable-gpu", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader",
                                     "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                                     "--disable-backgrounding-occluded-windows", "--window-size=1100,1100", url],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                while not done.wait(5) and not failed.is_set() and proc.poll() is None:
                    pass
            finally:
                proc.terminate()
                proc.wait(10)
                shutil.rmtree(prof, ignore_errors=True)
            if done.is_set():
                break
            log(f"браузер остановился, перезапуск ({attempt}) — готовые тайлы пропускаются")
        else:
            sys.exit("съёмка не удалась")
    finally:
        srv.shutdown()
    log("съёмка готова, собираю уменьшенные уровни")
    pyramid(out, n_top)
    add_base(key)
    log("готово: на 2D-карте появилась подложка «3D»")


if __name__ == "__main__":
    main()
