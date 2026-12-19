"""Read-only localhost preview. Only explicit CAD builds update it."""

import json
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
                state = status.read_text() if status.exists() else "Waiting for the first build"
                model = None
                if stamp and stamp != self.headers.get("X-Model"):
                    page = preview.read_text(encoding="utf8")
                    model = json.loads(page.split("const data=", 1)[1].split(", gl=c.getContext", 1)[0])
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
