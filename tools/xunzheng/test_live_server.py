"""Offline fixtures and short-lived loopback tests for the replay API."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from live_server import Journal, Server, encode, load_events

EVENTS = [dict(seq=1, kind='call'), dict(seq=2, kind='vote', text='评审'),
          dict(seq=3, kind='done')]
PAGE = b"<meta content=\"connect-src 'none'\">"


class ReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def journal(self, **kwargs):
        journal = Journal(EVENTS, folder=self.folder, **kwargs)
        self.addCleanup(journal.close)
        return journal

    def serve(self, journal, timed=False):
        server = Server(journal, PAGE)
        self.addCleanup(server.server_close)
        target = (lambda: server.replay(0.02)) if timed else server.serve_forever
        worker = threading.Thread(target=target, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)
        self.server = server
        return server

    def request(self, route, *, status=200, headers=None, method='GET'):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            conn.request(method, route, headers=headers or {})
            response = conn.getresponse()
            self.assertEqual(response.status, status)
            self.assertIsNone(response.getheader('Access-Control-Allow-Origin'))
            return response.read()
        finally:
            conn.close()

    def test_archive_is_data_only(self):
        source = self.folder / 'events.js'
        for bad in (EVENTS[::-1], EVENTS[:-1], [EVENTS[0], EVENTS[2]], []):
            source.write_bytes(b'window.LIVE_EVENTS=' + encode(bad) + b';')
            with self.assertRaises(ValueError):
                load_events(source)
        source.write_bytes(b'window.LIVE_EVENTS = ' + encode(EVENTS) + b';\n')
        self.assertEqual(load_events(source), EVENTS)
        with source.open('ab') as f:
            f.write(b'alert(1);')
        with self.assertRaises(ValueError):
            load_events(source)

    def test_journal_reconnect_after_missed_polls(self):
        journal = self.journal()
        route = self.serve(journal).base + 'events?after='
        initial = json.loads(self.request(route + '0'))
        self.assertEqual(initial, dict(run=journal.run, cursor=0, total=3, done=False, events=[]))
        journal.advance()
        first = json.loads(self.request(route + '0'))
        self.assertEqual(first['events'], EVENTS[:1])
        journal.advance()
        journal.advance()
        final = json.loads(self.request(route + str(first['cursor'])))
        self.assertEqual(final, dict(run=first['run'], cursor=3, total=3, done=True, events=EVENTS[1:]))
        self.assertEqual(json.loads(self.request(route + '3'))['events'], [])

    def test_partial_line_duplicate_and_resume(self):
        journal = self.journal(start=1)
        with journal.path.open('ab') as f:
            f.write(encode(EVENTS[0]) + b'\n' + encode(EVENTS[1])[:-4])
        self.assertEqual(journal.snapshot(0)['events'], EVENTS[:1])
        journal.close()
        prefix = journal.path.read_bytes()
        resumed = self.journal(resume=journal.path)
        self.assertEqual(resumed.run, journal.run)
        resumed.advance()
        self.assertTrue(journal.path.read_bytes().startswith(prefix))
        self.assertEqual(resumed.snapshot(0)['events'], EVENTS[:2])
        self.assertNotEqual(self.journal().run, journal.run)
        with self.assertRaises(OSError):
            self.journal(resume=journal.path)

    def test_missing_conflicting_and_unrelated_files(self):
        missing = self.folder / 'missing.jsonl'
        with self.assertRaises(FileNotFoundError):
            self.journal(resume=missing)
        self.assertFalse(missing.exists())
        for extra in (b'not an event', encode(EVENTS[2]) + b'\n',
                      encode(dict(EVENTS[0], kind='unexpected')) + b'\n'):
            journal = self.journal(start=1)
            journal.close()
            with journal.path.open('ab') as f:
                f.write(extra)
            before = journal.path.read_bytes()
            with self.assertRaises(ValueError):
                self.journal(resume=journal.path)
            self.assertEqual(before, journal.path.read_bytes())
        missing.write_bytes(b'{"unrelated":true}\n')
        with self.assertRaises(ValueError):
            self.journal(resume=missing)
        self.assertEqual(missing.read_bytes(), b'{"unrelated":true}\n')

    def test_resume_requires_same_archive(self):
        journal = self.journal(start=1)
        journal.close()
        before = journal.path.read_bytes()
        different = [EVENTS[0], dict(EVENTS[1], text='other'), EVENTS[2]]
        with self.assertRaises(ValueError):
            Journal(different, resume=journal.path)
        self.assertEqual(journal.path.read_bytes(), before)

    def test_read_only_loopback_routes(self):
        journal = self.journal()
        server = self.serve(journal)
        self.assertEqual(server.server_address[0], '127.0.0.1')
        before = journal.path.read_bytes()
        self.assertEqual(self.request(server.base), PAGE.replace(b"'none'", b"'self'"))
        for path in ('/', '/events?after=0', '/'+server.base, server.base+'../live-events.js',
                     server.base+'%2e%2e%2f', server.base+'Xunzheng.html'):
            self.request(path, status=404)
        for headers in ({'Host': 'invalid'}, {'Origin': 'null'}, {'Sec-Fetch-Site': 'cross-site'}):
            self.request(server.base, status=403, headers=headers)
        self.request(server.base+'events?after=-1', status=400)
        self.request(server.base+'events?after=0&action=next', status=400)
        self.request(server.base+'events?after=0', status=501, method='POST')
        self.assertEqual(journal.path.read_bytes(), before)
        with journal.path.open('ab') as f:
            f.write(encode(EVENTS[1]) + b'\n')
        self.request(server.base+'events?after=0', status=503)

    def test_clock_advances_without_requests_and_keeps_serving(self):
        journal = self.journal(start=1)
        server = self.serve(journal, timed=True)
        deadline = time.monotonic() + 3
        while journal.cursor != len(EVENTS) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(journal.cursor, len(EVENTS))
        body = json.loads(self.request(server.base+'events?after=0'))
        self.assertEqual(body['events'], EVENTS)
        self.assertTrue(body['done'])


if __name__ == '__main__':
    unittest.main()
