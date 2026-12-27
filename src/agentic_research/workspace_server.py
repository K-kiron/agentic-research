"""Local-only Xunzheng workspace. Serve explicit assets and committed project events."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
from socketserver import TCPServer
import sqlite3
import sys
from threading import Event
import time

from .contracts import strict_loads
from .paper_workflow import PaperError

_REPORT_NAME = re.compile(r"(?:[\w-][\w.-]*/)*[\w-][\w.-]*", re.ASCII)
_REPORT_TYPES = {".html": "text/html", ".md": "text/plain", ".txt": "text/plain", ".json": "text/plain"}


def _report_html(content, name, files):
    """Limit the local report renderer's plain-text links to this served view."""
    prefix = name.rpartition("/")[0]
    anchors = set(re.findall(r' id="([^"]+)"', content))

    def link(match):
        href, label = match.groups()
        if href.startswith("#"):
            available = href[1:] in anchors
        else:
            available = (f"{prefix}/{href}" if prefix else href) in files
        return match[0] if available else label

    # study_report emits only this anchor form, with escaped labels and quoted paths.
    return re.sub(r'<a href="([^"]*)">([^<]*)</a>', link, content).encode("utf-8")


def _assets(launcher=False):
    module = Path(__file__).resolve()
    if module.parents[1].name == "src" and (module.parents[2] / "pyproject.toml").is_file():
        root = module.parents[2] / "tools" / "xunzheng"
    elif (module.parent / "xunzheng").is_dir():
        root = module.parent / "xunzheng"
    else:
        root = Path(sys.prefix) / "share" / "agentic-research" / "xunzheng"
    files = {
        "": root / "workspace/index.html",
        "workspace.css": root / "workspace/workspace.css",
        "workspace.js": root / "workspace/workspace.js",
        "paper.js": root / "workspace/paper.js",
        "claims.js": root / "workspace/claims.js",
        "paper.css": root / "workspace/paper.css",
        "team.js": root / "workspace/team.js",
        "team.css": root / "workspace/team.css",
        "experiments.js": root / "workspace/experiments.js",
        "isolated.js": root / "workspace/isolated.js",
        "experiments.css": root / "workspace/experiments.css",
        "style.css": root / "style.css",
        "scene.js": root / "scene.js",
        **{f"art/{name}.png": root / f"art/{name}.png" for name in ("station", "detail", "icons")},
    }
    if launcher:
        files.update({"": root / "workspace/launcher.html",
                      "launcher.js": root / "workspace/launcher.js",
                      "launcher.css": root / "workspace/launcher.css"})
    types = {".css": "text/css", ".js": "text/javascript", ".html": "text/html", ".png": "image/png"}
    return {name: (types[path.suffix], path.read_bytes()) for name, path in files.items()}


def _json(data):
    return json.dumps(data, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class _Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        pass  # Keep the capability URL and request paths out of logs.

    def _allowed(self):
        origin = self.server.origin
        # A launcher navigation crosses loopback ports. Allow only the landing page.
        landing = self.command == "GET" and self.path == self.server.base
        return (self.headers.get_all("Host") == [self.server.host]
                and self.headers.get_all("Origin", [origin]) == [origin]
                and (self.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none")
                     or (landing and self.headers.get("Sec-Fetch-Site") == "same-site"))
                and self.requestline.split()[1] == self.path and self.path.startswith(self.server.base))

    def _headers(self, status, mime, size=None, *, preview=False, download=None):
        self.send_response(status)
        self.send_header("Content-Type", mime if mime in ("image/png", "application/zip") else mime + "; charset=utf-8")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        if size is not None:
            self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "SAMEORIGIN" if preview else "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        policy = ("default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'; "
                  "base-uri 'none'; form-action 'none'; sandbox")
        self.send_header("Content-Security-Policy", policy if preview or download else
                         "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self'; connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()

    def _reply(self, status, data, mime="application/json", **options):
        payload = _json(data) if mime == "application/json" else data
        self._headers(status, mime, len(payload), **options)
        try:
            self.wfile.write(payload)
        except ConnectionError:
            pass

    def _events(self, suffix):
        match = re.fullmatch(r"api/events(?:\?after=([0-9]{1,18}))?", suffix)
        cursors = self.headers.get_all("Last-Event-ID", [match[1] or "0"] if match else [])
        if not match or len(cursors) != 1 or not re.fullmatch("[0-9]{1,18}", cursors[0]):
            return self._reply(400, {"error": "Invalid event cursor"})
        after = int(cursors[0])
        store = self.server.store
        try:
            events = store.events(after)
        except ValueError:
            return self._reply(409, {"error": "Reload the current snapshot"})
        except sqlite3.Error:
            return self._reply(503, {"error": "Project unavailable"})
        self._headers(200, "text/event-stream")
        heartbeat = time.monotonic()
        try:
            while not self.server.stopping.is_set():
                for item in events:
                    after = item["seq"]
                    self.wfile.write(b"id: %d\ndata: " % after + _json(item) + b"\n\n")
                if events or time.monotonic() >= heartbeat:
                    if not events:
                        self.wfile.write(b": online\n\n")
                    self.wfile.flush()
                    heartbeat = time.monotonic() + 10
                if not events and self.server.stopping.wait(0.3):
                    break
                events = store.events(after)
        except (OSError, sqlite3.Error, ValueError):
            # A reconnect replays from the last complete ID, never an in-memory guess.
            return

    def _report(self, name):
        files = {}
        for key, target in self.server.reports().items():
            path = Path(target)
            if (_REPORT_NAME.fullmatch(key) and path.suffix in _REPORT_TYPES and path.is_file()
                    and not path.is_symlink() and path.resolve().is_relative_to(self.server.store.root)):
                files[key] = path
        if name not in files:
            return self._reply(404, {"error": "Report unavailable"})
        path = files[name]
        data = path.read_bytes()
        if path.suffix == ".html":
            data = _report_html(data.decode("utf-8"), name, files)
        return self._reply(200, data, _REPORT_TYPES[path.suffix])

    def _paper(self, route, body=None):
        desk = self.server.paper
        try:
            if route == "api/paper":
                result = desk.command(body) if self.command == "POST" else desk.snapshot()
                return self._reply(200, result)
            if match := re.fullmatch(r"api/paper/article/(L[1-9][0-9]*[AB])", route):
                return self._reply(200, desk.article(match[1]))
            name = route.removeprefix("paper/")
            if re.fullmatch(r"v[1-9][0-9]*\.html", name):
                return self._reply(200, desk.file(name), "text/html", preview=True)
            types = {"paper.html": "text/html", "paper.md": "text/plain",
                     "history.json": "text/plain", "manuscript.zip": "application/zip"}
            if name in types:
                return self._reply(200, desk.file(name), types[name], download=name)
            return self._reply(404, {"error": "Not found"})
        except PaperError as exc:
            return self._reply(409, {"error": str(exc)})
        except (ValueError, OSError, KeyError, TypeError, RuntimeError, sqlite3.Error):
            return self._reply(409, {"error": "无法核验存档或稿件，请检查项目。"})

    def do_GET(self):
        if not self._allowed():
            return self._reply(403, {"error": "Access denied"})
        route = self.path[len(self.server.base):]
        if route in self.server.assets:
            mime, payload = self.server.assets[route]
            return self._reply(200, payload, mime)
        if self.server.launcher:
            if route != "api/setup":
                return self._reply(404, {"error": "Not found"})
            return self._reply(200, dict(self.server.store.snapshot(), csrf=self.server.csrf))
        if route.startswith("api/events"):
            return self._events(route)
        try:
            if route == "api/snapshot":
                snapshot = self.server.enrich(self.server.store.snapshot())
                if self.server.paper:
                    snapshot["paper_available"] = self.server.paper.available(snapshot)
                return self._reply(200, dict(snapshot, csrf=self.server.csrf))
            if self.server.paper and (route == "api/paper" or route.startswith(("paper/", "api/paper/article/"))):
                return self._paper(route)
            if route == "api/analysis-review":
                from .analysis_review import review
                try:
                    return self._reply(200, review(self.server.store))
                except (ValueError, OSError, KeyError, TypeError, RuntimeError):
                    return self._reply(409, {"error": "仅可核验完整归档，证据缺失或不一致。"})
            if match := re.fullmatch(r"api/papers/([0-9]{4}\.[0-9]{4,5})", route):
                from .discovery import article_text
                text = article_text(self.server.store, match[1])
                if text is not None:
                    return self._reply(200, {"text": text})
            if route.startswith("reports/"):
                return self._report(route.removeprefix("reports/"))
        except (sqlite3.Error, OSError, ValueError, RuntimeError):
            return self._reply(503, {"error": "Project unavailable"})
        self._reply(404, {"error": "Not found"})

    def do_POST(self):
        if (not self._allowed() or self.headers.get_all("Origin") != [self.server.origin]
                or self.headers.get_all("X-CSRF-Token") != [self.server.csrf]):
            return self._reply(403, {"error": "Access denied"})
        paper = self.server.paper and self.path == self.server.base + "api/paper"
        if not paper and self.path != self.server.base + ("api/setup" if self.server.launcher else "api/commands"):
            return self._reply(404, {"error": "Not found"})
        sizes = self.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in self.headers or len(sizes) != 1 or not re.fullmatch("[0-9]{1,5}", sizes[0])
                or not 0 < int(sizes[0]) <= 65536 or self.headers.get_content_type() != "application/json"):
            return self._reply(400, {"error": "Expected a bounded JSON request"})
        try:
            raw = self.rfile.read(int(sizes[0]))
            if len(raw) != int(sizes[0]):
                raise ValueError("Incomplete request")
            body = strict_loads(raw.decode("utf-8"))
            _json(body)  # Reject unpaired surrogate escapes before the transition.
        except (OSError, ValueError, RecursionError):
            return self._reply(400, {"error": "Invalid JSON"})
        if self.server.launcher:
            result = self.server.store.command(body)
            return self._reply(409 if "error" in result else 200, result)
        if paper:
            return self._paper("api/paper", body)
        try:
            result = self.server.store.command(body, self.server.apply)
        except ValueError as exc:
            return self._reply(409, {"error": str(exc)})
        except (sqlite3.Error, RuntimeError, OSError):
            return self._reply(503, {"error": "Project unavailable"})
        self._reply(200, result)


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        # No hostname or DNS lookup is needed for the fixed loopback address.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def __init__(self, store, *, port, apply, enrich, reports, launcher=False, paper=None):
        self.launcher = launcher
        self.paper = paper
        self.store = store
        self.apply = apply
        self.enrich = enrich
        self.reports = reports
        self.stopping = Event()
        self.assets = _assets(launcher)
        self.csrf = secrets.token_urlsafe(32)
        self.base = "/" + secrets.token_urlsafe(24) + "/"
        super().__init__(("127.0.0.1", port), _Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host
        self.url = self.origin + self.base

    def server_close(self):
        self.stopping.set()
        if self.paper:
            self.paper.close()
        super().server_close()


def serve(store, *, port, apply, enrich, reports, paper=None):
    """Bind the server. The caller owns serve_forever, shutdown and server_close."""
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("Invalid loopback port")
    return _Server(store, port=port, apply=apply, enrich=enrich, reports=reports, paper=paper)


def serve_launcher(library):
    """Use the same private URL, loopback binding and request checks as an individual study."""
    return _Server(library, port=0, apply=None, enrich=None, reports=None, launcher=True)
