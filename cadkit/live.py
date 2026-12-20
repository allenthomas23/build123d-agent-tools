"""Read-only localhost preview. Only explicit CAD builds update it."""

import json
import subprocess
import sys
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .library import directory


def serve(args):
    folder = directory(args.name)
    if not (folder / (args.name + ".py")).is_file():
        raise ValueError("Create the design first.")
    output = folder / "files"
    preview = output / "preview.html"
    status = folder / ".status"
    # The build publishes preview.html atomically. Don't launch an empty tab.
    if not args.no_open:
        deadline = time.monotonic() + 1800
        while not preview.is_file():
            if time.monotonic() >= deadline:
                raise ValueError("No finished model yet. Run cad live again after building.")
            time.sleep(0.4)
    if not args.no_open and not args.browser:
        from .graphics import needs_software

        if needs_software():
            print(f"Desktop access needed. Run cad live {args.name} with graphics access once. "
                  f"Or open {preview} to view this build.")
            return 1
        if sys.platform.startswith("linux") and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
            print(f"No desktop. Open {preview} on your computer.")
            return 0
        # Isolate native driver failures so a working HTML preview remains available.
        result = subprocess.run([sys.executable, "-m", "cadkit.native", str(folder)])
        if result.returncode == 0:
            return 0
        print("Desktop graphics unavailable. Opening the browser preview.")
    nonce = secrets.token_urlsafe(24)
    route = "/" + nonce + "/"
    last_seen = time.monotonic()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            nonlocal last_seen
            if self.headers.get("Host") != host or self.path not in (route, route + "state"):
                self.send_error(404)
                return
            last_seen = time.monotonic()
            if self.path == route:
                from .preview import HTML

                body = HTML.replace("DATA_HERE", "null")
                mime = "text/html"
            else:
                stamp = str(preview.stat().st_mtime_ns) if preview.is_file() else ""
                state = (
                    status.read_text(encoding="utf8")
                    if status.exists()
                    else ("Ready" if stamp else "Waiting for the first build…")
                )
                if state.endswith("…") and status.exists() and time.time() - status.stat().st_mtime > 1200:
                    state = "Update interrupted · Check the agent"
                model = None
                if stamp and stamp != self.headers.get("X-Model"):
                    page = preview.read_text(encoding="utf8")
                    model = json.loads(page.split("const data=", 1)[1].split(", gl=c.getContext", 1)[0])
                    if "image" not in model and (output / "views.png").is_file():
                        import base64

                        model["image"] = base64.b64encode((output / "views.png").read_bytes()).decode()
                body = json.dumps(dict(stamp=stamp, status=state, model=model))
                mime = "application/json"
            content = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        host = "127.0.0.1:" + str(server.server_port)
        url = "http://" + host + route
        print(url, flush=True)
        if not args.no_open:
            webbrowser.open(url)
        server.timeout = 2
        while time.monotonic() - last_seen < 120:
            server.handle_request()
    return 0
