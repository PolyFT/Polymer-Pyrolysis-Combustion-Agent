"""Synthetic transport fixtures for cross-snapshot record identity only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from cases.curate_empa import enrich
from orchestrator.agent import execute, summary


class Overlap(unittest.TestCase):
    def query(self, first=None, second=None):
        base = dict(id='A', record_id='fixture-A', name='fixture', formula='C2H4',
                    reviewed=True, release='v1', acquisition='scan-A', kind='MS',
                    license='test', source='fixture', origin='measured',
                    profile=[[27, 1]], sha256='a'*64)
        with TemporaryDirectory() as tmp:
            paths = []
            for i, edits in enumerate([first, second]):
                p = Path(tmp)/f'{i}.json'
                p.write_text(json.dumps(dict(schema='ppca.references.1', release=f'snapshot-{i}',
                             scope='authorized_public', records=[{**base, **(edits or {})}])))
                paths.append(p)
            return execute('查分子式 C2H4', None, *paths)

    def test_keep_both_snapshot_digests(self):
        out = self.query(second={'inchikey':'fixture-key'})
        self.assertEqual(len(out['records']), 1)
        self.assertEqual(out['records'][0]['catalog_sha256s'], out['catalogs'])
        self.assertEqual(out['records'][0]['inchikey'], 'fixture-key')
        self.assertEqual(summary(out).count('fixture-A'), 1)
        self.assertIsNone(out['accuracy'])

    def test_no_collapse_on_identity_or_acquisition_alone(self):
        for change in [dict(record_id='B'),dict(acquisition='other'),dict(sha256='b'*64),
                       dict(source='other'),dict(kind='IR'),dict(release='v2')]:
            with self.subTest(change=change):
                self.assertEqual(len(self.query(second=change)['records']), 2)

    def test_stereo_label_without_geometry(self):
        for name in ['(E)-but-2-ene', 'buteneZ', 'cis-2-butene']:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'geometry'):
                enrich(dict(record_id='fixture', name=name, inchi='InChI=1S/C4H8/c1-3-4-2/h3-4H,1-2H3'))

    def test_absent_digest_is_not_evidence(self):
        for h in [None, 'bad']:
            self.assertEqual(len(self.query({'sha256':h},{'sha256':h})['records']), 2)

    def test_inconsistent_duplicates_fail_closed(self):
        for change in [dict(profile=[[27,2]]),dict(id='different'),dict(inchikey='conflict')]:
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,'conflicting'):
                self.query(dict(inchikey='fixture-key'),change)
