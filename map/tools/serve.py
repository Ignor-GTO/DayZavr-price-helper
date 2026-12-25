"""Веб-сервер карты (2D и 3D) для доступа из сети.

  py -3 tools\\serve.py [порт]          (по умолчанию 80; запускать из любой папки)

В отличие от «py -m http.server» держит соединения открытыми (HTTP/1.1 keep-alive) и разрешает браузеру
кешировать данные 3D-мира и тайлы — 3D-карта при первом открытии грузится в разы быстрее, а повторно почти сразу.
"""
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHED = ("/data/3d/", "/tiles/", "/app/vendor/")


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json",
        ".webp": "image/webp", ".glb": "model/gltf-binary", ".bin": "application/octet-stream",
    }

    def end_headers(self):
        path = self.path.split("?", 1)[0]
        self.send_header("Cache-Control", "public, max-age=604800" if path.startswith(CACHED) else "no-cache")
        super().end_headers()

    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    request_queue_size = 256
    daemon_threads = True


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 80
    srv = Server(("0.0.0.0", port), partial(Handler, directory=str(ROOT)))
    print(f"карта: http://localhost:{port}/   3D: http://localhost:{port}/3d.html   (Ctrl+C — остановить)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
