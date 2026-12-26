"""Synthetic metadata controls only; no measured labels are asserted."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from integrations.tgftir_preflight import preflight


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.a, self.b, self.m = (root / x for x in ('a.csv', 'b.csv', 'pair.json'))
        header = 'Temp,Gram-Schmidt,TG,DTG,800,900\n'
        self.a.write_text(header + '150,0,0,0,1,0\n')
        self.b.write_text(header + '150,0,0,0,0,2\n')
        self.meta = {}
        for role, path in [('observed', self.a), ('reference', self.b)]:
            self.meta[role] = dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                source_id='synthetic-' + role, member_id=path.name,
                acquisition_id='fixture-' + role, license_evidence='fixture-only',
                label_scope='gas_components', components=['A'], label_evidence='fixture-only',
                condition_evidence='fixture-only', spectral_quantity='absorbance',
                gas_cell_temperature_k=300, gas_cell_pressure_pa=100000, resolution_cm1=4)

    def report(self):
        self.m.write_text(json.dumps(self.meta))
        r = preflight(self.a, self.b, manifest=self.m)
        self.assertFalse(r['identification_performed'])
        self.assertIsNone(r['performance_metrics'])
        self.assertEqual(r['status'], 'unresolved')
        return r

    def test_complete_metadata_still_requires_review(self):
        r = self.report()
        self.assertEqual(r['reason'], 'manifest_requires_source_review')
        self.assertEqual(r['manifest_checks']['condition_differences'], [])
        self.assertFalse(r['manifest_checks']['source_verified'])
        self.assertFalse(r['manifest_checks']['independence_verified'])

    def test_wrong_file_hash(self):
        self.meta['reference']['sha256'] = '0' * 64
        self.assertEqual(self.report()['reason'], 'manifest_file_hash_mismatch')

    def test_feedstock_is_not_gas_truth(self):
        self.meta['observed']['label_scope'] = 'feedstock'
        self.assertEqual(self.report()['reason'], 'manifest_missing_gas_component_labels')

    def test_same_acquisition(self):
        self.meta['reference']['acquisition_id'] = self.meta['observed']['acquisition_id']
        self.assertEqual(self.report()['reason'], 'manifest_shared_acquisition')

    def test_conditions_and_missing_evidence(self):
        self.meta['reference']['gas_cell_temperature_k'] = 350
        r = self.report()
        self.assertEqual(r['reason'], 'manifest_condition_differences_require_review')
        self.assertEqual(r['manifest_checks']['condition_differences'], ['gas_cell_temperature_k'])
        del self.meta['reference']['license_evidence']
        self.assertEqual(self.report()['reason'], 'manifest_incomplete_or_invalid')

    def test_invalid_numeric_and_duplicate_keys(self):
        for value in [True, float('nan'), -1]:
            self.meta['observed']['resolution_cm1'] = value
            self.assertEqual(self.report()['reason'], 'manifest_incomplete_or_invalid')
        self.m.write_text('{"observed":{},"observed":{}}')
        r = preflight(self.a, self.b, manifest=self.m)
        self.assertEqual(r['reason'], 'manifest_incomplete_or_invalid')
        self.assertIsNone(r['performance_metrics'])

    def test_manifest_cannot_bypass_duplicate_spectrum(self):
        self.b.write_bytes(self.a.read_bytes())
        self.assertEqual(self.report()['reason'], 'identical_acquisition_not_independent')
