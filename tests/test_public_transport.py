"""Transport regression: mocked endpoints, no network or scientific claims."""
import base64
from hashlib import sha256
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from cases.public_catalog import fetch, fetch_empa

NAME = 'MSBNK-Empa_Air_Pollution-EAP__PROPANE.txt'
PATH = 'Empa_Air_Pollution/' + NAME
RAW = b'fixture bytes\n'
SHA = sha256(RAW).hexdigest()


def error(code):
    return HTTPError('https://example.invalid', code, 'fixture', {}, None)


class PublicTransportTests(unittest.TestCase):
    @patch('cases.public_catalog.fetch', return_value=RAW)
    def test_raw_integrity(self, request):
        self.assertEqual(fetch_empa(NAME, SHA), RAW)
        self.assertEqual(request.call_count, 1)
        self.assertIn('/2026.11/', request.call_args.args[0])

    @patch('cases.public_catalog.fetch', side_effect=[error(503), RAW])
    def test_503_fallback_raw(self, request):
        self.assertEqual(fetch_empa(NAME, SHA), RAW)
        self.assertEqual(request.call_count, 2)
        self.assertIn('api.github.com', request.call_args.args[0])
        self.assertIn('?ref=2026.11', request.call_args.args[0])

    def test_fallback_json(self):
        envelope = dict(encoding='base64', path=PATH, name=NAME,
                        size=len(RAW), content=base64.b64encode(RAW).decode())
        with patch('cases.public_catalog.fetch',
                   side_effect=[URLError('offline'), json.dumps(envelope).encode()]):
            self.assertEqual(fetch_empa(NAME, SHA), RAW)
        for field, value in [('path', 'other.txt'), ('size', 1), ('content', '!!!!')]:
            bad = dict(envelope, **{field: value})
            with patch('cases.public_catalog.fetch',
                       side_effect=[error(503), json.dumps(bad).encode()]):
                with self.assertRaises(ValueError):
                    fetch_empa(NAME, SHA)

    @patch('cases.public_catalog.fetch', return_value=b'changed')
    def test_corruption_does_not_trigger_alternate(self, request):
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            fetch_empa(NAME, SHA)
        request.assert_called_once()

    def test_alternate_must_match_hash(self):
        with patch('cases.public_catalog.fetch', side_effect=[error(503), b'wrong']):
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                fetch_empa(NAME, SHA)

    def test_rate_limit_or_denial_does_not_trigger_alternate(self):
        for code in (401, 403, 404, 429):
            with patch('cases.public_catalog.fetch', side_effect=error(code)) as req:
                with self.assertRaises(HTTPError):
                    fetch_empa(NAME, SHA)
                req.assert_called_once()

    @patch('cases.public_catalog.fetch')
    def test_unpinned_or_unsafe_path(self, request):
        for name, checksum in [('../secret', SHA), (NAME, 'bad')]:
            with self.assertRaises(ValueError):
                fetch_empa(name, checksum)
        request.assert_not_called()

    @patch('cases.public_catalog.time.sleep')
    @patch('cases.public_catalog.urlopen', side_effect=error(429))
    def test_transport_rate_limit_no_retry(self, request, sleep):
        with self.assertRaises(HTTPError):
            fetch('https://example.invalid')
        request.assert_called_once()
        sleep.assert_not_called()

    @patch('cases.public_catalog.time.sleep')
    @patch('cases.public_catalog.urlopen', side_effect=error(503))
    def test_transport_retries_bounded(self, request, sleep):
        with self.assertRaises(HTTPError):
            fetch('https://example.invalid', attempts=2)
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(1)
