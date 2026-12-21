"""Serve the packaged page and a local, append-only replay of archived events."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

ROOT = Path(__file__).resolve().parent


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True,
                      allow_nan=False).encode('utf-8')


def load_events(path):
    # Parse the JSON literal only. Never evaluate JavaScript.
    match = re.fullmatch(r'\s*window\.LIVE_EVENTS\s*=\s*(\[.*\])\s*;?\s*',
                         path.read_text(encoding='utf-8-sig'), re.S)
    events = json.loads(match[1]) if match else []
    if not events:
        raise ValueError('Expected a nonempty window.LIVE_EVENTS array')
    for seq, row in enumerate(events, 1):
        if (not isinstance(row, dict) or type(row.get('seq')) is not int or
                row['seq'] != seq or (row.get('kind') == 'done') != (seq == len(events))):
            raise ValueError(f'Unexpected sequence or completion at event {seq}')
    return events


def lock_writer(file):
    if os.name == 'nt':
        import msvcrt
        # A Windows byte-range lock also blocks other readers. Lock past EOF.
        file.seek(1 << 30)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        file.seek(0)
    else:
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


class Journal:
    def __init__(self, events, *, start=0, resume=None, folder=None):
        if not 0 <= start <= len(events) or (start and resume is not None):
            raise ValueError('Invalid starting event count')
        self.lock = threading.Lock()
        self.lines = [encode(row) for row in events]
        digest = hashlib.sha256(b'\n'.join(self.lines)).hexdigest()
        if resume is None:
            fd, name = tempfile.mkstemp(prefix='xunzheng-', suffix='.jsonl', dir=folder)
            self.path = Path(name)
        else:
            self.path = Path(resume).absolute()
            if (str(self.path).startswith(('\\\\', '//')) or self.path.suffix != '.jsonl'
                    or not stat.S_ISREG(self.path.lstat().st_mode)):
                raise ValueError('Expected a local replay journal')
            fd = os.open(self.path, os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0))
        self.file = os.fdopen(fd, 'r+b', buffering=0)
        try:
            lock_writer(self.file)
            self.run = secrets.token_hex(16)
            if resume is not None:
                header = json.loads(self.file.readline(512))
                self.run = header.get('run') if isinstance(header, dict) else None
                if not isinstance(self.run, str) or not re.fullmatch('[a-f0-9]{32}', self.run):
                    raise ValueError('Invalid replay ID')
            self.header = encode(dict(format='xunzheng-1', run=self.run, archive=digest))
            if resume is None:
                self.file.write(b'\n'.join([self.header] + self.lines[:start]) + b'\n')
            self.cursor = 0
            self._read(resuming=True)
        except BaseException:
            self.file.close()
            raise

    def close(self):
        self.file.close()

    def _read(self, resuming=False):
        info = os.fstat(self.file.fileno())
        if info.st_nlink != 1 or not os.path.samestat(info, self.path.lstat()):
            raise ValueError('Journal replaced or linked')
        self.file.seek(0)
        header, *lines = self.file.read().split(b'\n')
        if not lines or header != self.header:
            raise ValueError('Not a journal for this archive')
        tail = lines.pop()  # No newline yet. Never expose an uncommitted record.
        rows = []
        for line in lines:
            row = json.loads(line)
            seq = row.get('seq') if isinstance(row, dict) else None
            if (type(seq) is not int or not 1 <= seq <= min(len(rows) + 1, len(self.lines))
                    or (line != self.lines[seq-1] and encode(row) != self.lines[seq-1])):
                raise ValueError('Journal gap or conflicting event')
            if seq == len(rows) + 1:
                rows.append(row)
        if len(rows) < self.cursor:
            raise ValueError('Journal moved backwards')
        if resuming and tail and (len(rows) == len(self.lines)
                                 or not self.lines[len(rows)].startswith(tail)):
            raise ValueError('Partial record does not match the next event')
        if resuming:
            self.cursor = len(rows)
        return rows, tail

    def snapshot(self, after):
        with self.lock:
            rows, _ = self._read()
        return dict(run=self.run, total=len(self.lines), cursor=len(rows),
                    events=rows[after:], done=len(rows) == len(self.lines))

    def advance(self):
        with self.lock:
            _, tail = self._read(resuming=True)
            if self.cursor < len(self.lines):
                remaining = self.lines[self.cursor][len(tail):] + b'\n'
                self.file.seek(0, os.SEEK_END)
                if self.file.write(remaining) != len(remaining):
                    raise OSError('Incomplete journal write')
                self.cursor += 1


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Do not log the random URL or event cursors.

    def do_GET(self):
        srv = self.server
        if (self.headers.get_all('Host') != [srv.host]
                or self.headers.get_all('Origin', [srv.origin]) != [srv.origin]
                or self.headers.get('Sec-Fetch-Site', 'none') not in ('none', 'same-origin')):
            return self.send_error(403)
        if self.requestline.split()[1] != self.path:
            return self.send_error(404)
        if self.path == srv.base:
            payload, content = srv.page, 'text/html'
        elif self.path.startswith(srv.base + 'events?'):
            match = re.fullmatch(r'events\?after=([0-9]{1,12})', self.path[len(srv.base):])
            if not match:
                return self.send_error(400)
            try:
                payload = encode(srv.journal.snapshot(int(match[1])))
            except (OSError, ValueError):
                return self.send_error(503)
            content = 'application/json'
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', content + '; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        try:
            self.wfile.write(payload)
        except ConnectionError:
            pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        # HTTPServer otherwise looks up a hostname. Only the loopback IP is used.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def __init__(self, journal, page, port=0):
        if page.count(b"connect-src 'none'") != 1:
            raise ValueError('Missing or ambiguous offline content policy')
        self.page = page.replace(b"connect-src 'none'", b"connect-src 'self'")
        self.journal = journal
        self.base = '/' + secrets.token_urlsafe(24) + '/'
        super().__init__(('127.0.0.1', port), Handler)
        self.host = '127.0.0.1:' + str(self.server_port)
        self.origin = 'http://' + self.host

    def replay(self, interval):
        due = time.monotonic() + interval
        while self.journal.cursor < len(self.journal.lines):
            remaining = due - time.monotonic()
            if remaining <= 0:
                self.journal.advance()
                due += interval
            else:
                self.timeout = min(remaining, 0.5)
                self.handle_request()
        self.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interval', type=float, default=0.35)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--open', action='store_true', help='Open the loopback monitor in your browser')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--start', type=int, default=0)
    group.add_argument('--resume', type=Path)
    args = parser.parse_args()
    if not math.isfinite(args.interval) or args.interval <= 0 or not 0 <= args.port <= 65535:
        parser.error('Expected a positive interval and a port from 0 to 65535')
    try:
        page = (ROOT / 'Xunzheng.html').read_bytes()
        journal = Journal(load_events(ROOT / 'live-events.js'), start=args.start, resume=args.resume)
        try:
            with Server(journal, page, args.port) as server:
                print('URL', server.origin + server.base, flush=True)
                print('Journal', journal.path, flush=True)
                if args.open:
                    import webbrowser
                    webbrowser.open(server.origin + server.base)
                server.replay(args.interval)
        finally:
            journal.close()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
