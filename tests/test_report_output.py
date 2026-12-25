"""Filesystem publication regressions with artificial text only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from orchestrator.report_output import publish_directory


class ReportOutput(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / 'out'

    @staticmethod
    def build(stage):
        stage.mkdir()
        (stage / 'report.json').write_text('{}', encoding='utf-8')
        (stage / 'nested').mkdir()
        (stage / 'nested' / 'trace.txt').write_text('test', encoding='utf-8')

    def test_success_and_staging_cleanup(self):
        publish_directory(self.out, self.build)
        self.assertEqual((self.out / 'report.json').read_text(), '{}')
        self.assertEqual((self.out / 'nested' / 'trace.txt').read_text(), 'test')
        self.assertEqual(list(self.root.iterdir()), [self.out])

    def test_build_failure_leaves_no_destination(self):
        def broken(stage):
            self.build(stage)
            raise OSError('injected write failure')
        with self.assertRaisesRegex(OSError, 'injected write failure'):
            publish_directory(self.out, broken)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_existing_destination_unchanged(self):
        self.out.mkdir()
        (self.out / 'sentinel').write_bytes(b'preserve')
        with self.assertRaises(FileExistsError):
            publish_directory(self.out, lambda _: self.fail('must not build'))
        self.assertEqual((self.out / 'sentinel').read_bytes(), b'preserve')

    def test_competing_destination_preserved(self):
        def competing(stage):
            self.build(stage)
            self.out.mkdir()
            (self.out / 'sentinel').write_bytes(b'concurrent')
        with self.assertRaises(FileExistsError):
            publish_directory(self.out, competing)
        self.assertEqual((self.out / 'sentinel').read_bytes(), b'concurrent')
        self.assertEqual(list(self.root.iterdir()), [self.out])

    def test_publication_failure_rolls_back(self):
        rename = Path.rename
        calls = []
        def fail_second(path, target):
            calls.append(path)
            if len(calls) == 2:
                raise OSError('injected publication failure')
            return rename(path, target)
        with patch.object(Path, 'rename', fail_second):
            with self.assertRaisesRegex(OSError, 'injected publication failure'):
                publish_directory(self.out, self.build)
        self.assertEqual(len(calls), 2)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_empty_bundle_rejected(self):
        with self.assertRaisesRegex(ValueError, 'did not produce a bundle'):
            publish_directory(self.out, lambda stage: stage.mkdir())
        self.assertEqual(list(self.root.iterdir()), [])
