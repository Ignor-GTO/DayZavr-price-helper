"""Рендерит 3D-превью всех построек лута с фоном (небо + трава): img/buildings/<ProtoName>.webp.

  py -3 tools\\render_buildings.py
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
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

from render_2d import BROWSERS, ROOT, Server, log

PORT = 8794


def make_handler(out, done, failed):
    class H(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/bldg/have":
                have = [p.stem for p in out.glob("*.webp")] if out.exists() else []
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
            m = re.fullmatch(r"/bldg/img/([A-Za-z0-9_.\-]+)", self.path)
            if m:
                out.mkdir(parents=True, exist_ok=True)
                (out / f"{m.group(1)}.webp").write_bytes(data)
            elif self.path == "/bldg/log":
                msg = data.decode("utf-8", "replace")
                log(msg)
                if msg.startswith("ОШИБКА"):
                    failed.set()
            elif self.path == "/bldg/done":
                done.set()
            self.send_response(204)
            self.end_headers()
    return H


def main():
    out = ROOT / "img" / "buildings"
    done, failed = threading.Event(), threading.Event()
    srv = Server(("127.0.0.1", PORT), partial(make_handler(out, done, failed), directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    exe = next((b for b in BROWSERS if Path(b).exists()), None)
    if not exe:
        sys.exit("не найден Edge или Chrome")
    prof = tempfile.mkdtemp(prefix="dz_bldg_")
    log(f"рендер превью зданий через {Path(exe).name}")
    proc = subprocess.Popen([
        exe, "--headless=new", f"--user-data-dir={prof}", "--use-angle=d3d11",
        "--enable-gpu", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader",
        "--window-size=440,300", f"http://127.0.0.1:{PORT}/tools/bldg_render.html",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    try:
        while not done.wait(3) and not failed.is_set() and proc.poll() is None and time.time() - t0 < 600:
            pass
    finally:
        proc.terminate()
        proc.wait(10)
        shutil.rmtree(prof, ignore_errors=True)
        srv.shutdown()
    if not done.is_set():
        sys.exit("рендер не завершился")
    cnt = len(list(out.glob("*.webp")))
    log(f"готово: {cnt} превью в {out}")


if __name__ == "__main__":
    main()
