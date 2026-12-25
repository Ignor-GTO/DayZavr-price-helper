"""Собирает персонажа для режима прогулки 3D-карты: data/3d/character/character.glb.

  py -3 tools\\build_character.py [бег.fbx] [ходьба.fbx]

По умолчанию берёт Running.fbx и «Walking Left Turn.fbx» из папки «Загрузки». Конвертирует сам браузер
(Edge/Chrome без окна, страница tools/char_build.html): модель с бегом + анимация ходьбы → один GLB,
текстуры ужимаются до 1024 px, движение корня убирается (персонаж идёт на месте, поворот ходьбы выпрямлен).
"""
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

from render_2d import BROWSERS, ROOT, Server, log

PORT = 8792
DL = Path.home() / "Downloads"


def make_handler(src, out, done, failed):
    class H(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path in src:
                data = src[self.path].read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            super().do_GET()

        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path == "/char/glb":
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
                done.set()
            elif self.path == "/char/log":
                msg = data.decode("utf-8", "replace")
                log(msg)
                if msg.startswith("ОШИБКА"):
                    failed.set()
            self.send_response(204)
            self.end_headers()
    return H


def main():
    run = Path(sys.argv[1]) if len(sys.argv) > 1 else DL / "Running.fbx"
    walk = Path(sys.argv[2]) if len(sys.argv) > 2 else DL / "Walking Left Turn.fbx"
    idle = Path(sys.argv[3]) if len(sys.argv) > 3 else DL / "Breathing Idle.fbx"
    jump = Path(sys.argv[4]) if len(sys.argv) > 4 else DL / "Jump.fbx"
    for f in (run, walk, idle, jump):
        if not f.exists():
            sys.exit(f"нет файла {f}")
    out = ROOT / "data" / "3d" / "character" / "character.glb"
    done, failed = threading.Event(), threading.Event()
    src = {"/src/run.fbx": run, "/src/walk.fbx": walk, "/src/idle.fbx": idle, "/src/jump.fbx": jump}
    srv = Server(("127.0.0.1", PORT), partial(make_handler(src, out, done, failed), directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    exe = next((b for b in BROWSERS if Path(b).exists()), None)
    if not exe:
        sys.exit("не найден Edge или Chrome")
    prof = tempfile.mkdtemp(prefix="dz_char_")
    log(f"конвертирую {run.name} + {walk.name} + {idle.name} + {jump.name} через {Path(exe).name}")
    proc = subprocess.Popen([exe, "--headless=new", f"--user-data-dir={prof}", "--use-angle=d3d11", "--enable-gpu",
                             "--enable-unsafe-swiftshader", f"http://127.0.0.1:{PORT}/tools/char_build.html"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    try:
        while not done.wait(2) and not failed.is_set() and proc.poll() is None and time.time() - t0 < 600:
            pass
    finally:
        proc.terminate()
        proc.wait(10)
        shutil.rmtree(prof, ignore_errors=True)
        srv.shutdown()
    if not done.is_set():
        sys.exit("конвертация не удалась")
    log(f"готово: {out} ({out.stat().st_size / 1e6:.1f} МБ)")


if __name__ == "__main__":
    main()
