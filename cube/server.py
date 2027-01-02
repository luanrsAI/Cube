"""Loopback JSON service."""
import json
import socket
import subprocess
from ipaddress import ip_address
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .store import Store


WEB = Path(__file__).resolve().parent.parent / "web"
PAGES = {"/": "index.html", "/cube": "cube.html", "/widget": "widget.html"}
ASSETS = {"app.js", "cube3d.js", "i18n.js", "styles.css", "favicon.svg", "manifest.webmanifest"}
MIME = {".html": "text/html", ".js": "text/javascript", ".css": "text/css",
        ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json"}


class Handler(BaseHTTPRequestHandler):
    def reject_request(self, status, message):
        self.close_connection = True
        self.reply(status, {"error": message})
        # Closing with unread POST bytes can reset the connection on Windows
        # before the client sees the error. Discard only a bounded body.
        if self.command == "POST":
            try:
                size = int(self.headers.get("Content-Length", 0))
                if 0 < size <= 65536:
                    self.connection.settimeout(0.25)
                    self.rfile.read(size)
            except (ValueError, OSError):
                pass

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
        super().end_headers()

    def parse_request(self):
        if not super().parse_request():
            return False
        # The accepted socket identifies the local interface on a wildcard listener.
        allowed = {"localhost", "127.0.0.1", "[::1]", self.connection.getsockname()[0]}
        hosts = self.headers.get_all("Host", [])
        host = hosts[0].lower() if len(hosts) == 1 else ""
        port = self.server.server_port
        if host not in allowed and host not in {f"{name}:{port}" for name in allowed}:
            self.reject_request(403, "invalid host")
            return False
        if self.command == "POST":
            origins = self.headers.get_all("Origin", [])
            sites = self.headers.get_all("Sec-Fetch-Site", [])
            if (origins and (len(origins) != 1 or origins[0].lower() != "http://" + host)
                    or any(site.lower().strip() == "cross-site" for site in sites)):
                self.reject_request(403, "cross-site request")
                return False
        return True

    def do_GET(self):
        route = urlsplit(self.path).path
        name = PAGES.get(route, route[1:])
        if route == "/api/addresses":
            host, port = self.server.server_address[:2]
            try:
                hosts = socket.gethostbyname_ex(socket.gethostname())[2] if host == "0.0.0.0" else [host]
            except OSError:
                hosts = [host]
            return self.reply(200, [f"http://{ip}:{port}" for ip in hosts])
        if route not in PAGES and name not in ASSETS | set(PAGES.values()):
            return self.handle_api()
        path = WEB / name
        try:
            body = path.read_bytes()
        except OSError:
            return self.reply(404, {"error": "missing asset"})
        self.send_response(200)
        self.send_header("Content-Type", MIME[path.suffix] + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def reply(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def handle_api(self):
        try:
            url = urlsplit(self.path)
            if self.command == "GET":
                if url.path != "/api/state":
                    raise KeyError("unknown route")
                query = parse_qs(url.query, keep_blank_values=True)
                demo = query.get("demo", ["0"])[0]
                lang = query.get("lang", ["zh"])[0]
                if demo not in ("0", "1") or lang not in ("zh", "en"):
                    raise ValueError("invalid demo or lang")
                result = self.server.store.snapshot(demo == "1", lang)
            else:
                if not url.path.startswith("/api/"):
                    raise KeyError("unknown route")
                if self.headers.get_content_type() != "application/json":
                    return self.reject_request(415, "application/json required")
                size = int(self.headers.get("Content-Length", 0))
                if not 0 <= size <= 65536:
                    return self.reply(413, {"error": "request too large"})
                body = self.rfile.read(size)
                data = json.loads(body.decode("utf8") or "{}")
                if url.path == "/api/tasks" and isinstance(data, dict) and data.get("run") is True:
                    if not ip_address(self.client_address[0]).is_loopback:
                        return self.reply(403, {"error": "runner requires loopback"})
                    from .cli import web_dispatch
                    result = web_dispatch(self.server.store, data)
                else:
                    result = self.server.store.post(url.path[5:], data)
            self.reply(200, result)
        except KeyError as exc:
            self.reply(404, {"error": exc.args[0]})
        except (UnicodeError, RecursionError, OverflowError):
            self.reply(400, {"error": "invalid input"})
        except ValueError as exc:
            self.reply(400, {"error": str(exc)})
        except subprocess.TimeoutExpired:
            self.reply(504, {"error": "runner lookup timed out"})
        except OSError:
            self.reply(500, {"error": "local I/O failed"})

    do_POST = handle_api


def make_server(host="127.0.0.1", port=8765, store=None):
    server = ThreadingHTTPServer((host, port), Handler)
    server.store = store or Store()
    return server


def serve(host, port, store=None):
    with make_server(host, port, store) as server:
        print(f"Cube http://{host}:{server.server_port}/api/state")
        server.serve_forever()
