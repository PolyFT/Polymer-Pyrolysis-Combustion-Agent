"""Real loopback HTTP tests using synthetic history only."""
import json
from http.server import HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen
import unittest

from orchestrator.workbench import Handler


class WorkbenchHistory(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.history = root / 'history'
        self.history.mkdir()
        self.record = dict(scope='synthetic', question='查编号 A', records=[])
        self.good = 'a' * 20
        self.link = 'b' * 20
        self.bad = 'c' * 20
        for key in (self.good, self.link, self.bad):
            (self.history / key).mkdir()
        (self.history / self.good / 'task.json').write_text(
            json.dumps(self.record), encoding='utf8')
        external = root / 'synthetic-sentinel.json'
        external.write_text(json.dumps(self.record), encoding='utf8')
        (self.history / self.link / 'task.json').symlink_to(external)
        (self.history / self.bad / 'task.json').write_text('{', encoding='utf8')
        self.http = HTTPServer(('127.0.0.1', 0), Handler)
        self.http.history = self.history.resolve()
        self.http.address = '127.0.0.1:' + str(self.http.server_port)
        self.base = 'http://' + self.http.address
        thread = Thread(target=self.http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def get(self, path):
        with urlopen(self.base + path, timeout=5) as response:
            return response.read()

    def test_regular_history(self):
        self.assertIn(self.good, json.loads(self.get('/history')))
        result = json.loads(self.get('/task/' + self.good))
        self.assertEqual(result['result'], self.record)
        self.assertTrue(self.get('/task/' + self.good + '.zip').startswith(b'PK'))

    def test_symlink_task_is_not_listed_or_served(self):
        self.assertNotIn(self.link, json.loads(self.get('/history')))
        for suffix in ('', '.zip'):
            with self.subTest(suffix=suffix):
                with self.assertRaises(HTTPError) as caught:
                    self.get('/task/' + self.link + suffix)
                self.assertEqual(caught.exception.code, 404)

    def test_invalid_history_returns_controlled_error(self):
        with self.assertRaises(HTTPError) as caught:
            self.get('/task/' + self.bad)
        self.assertEqual(caught.exception.code, 422)
        self.assertEqual(json.loads(self.get('/task/' + self.good))['result'],
                         self.record)
