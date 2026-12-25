"""Synthetic input-contract regressions, not spectroscopy validation."""
import tempfile
import unittest
from pathlib import Path

from integrations.tgftir_preflight import preflight


class NRCContractTests(unittest.TestCase):
    def test_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            a, b = root / 'a.csv', root / 'b.csv'
            prefix = 'Temp,Gram-Schmidt,TG,DTG,800,'
            a.write_text(prefix + '900\n150,0,0,0,1,0\n', encoding='utf-8')
            for reference, reason in [
                (None, 'missing_reference'),
                (a, 'identical_acquisition_not_independent'),
            ]:
                with self.subTest(reason=reason):
                    r = preflight(a, reference)
                    self.assertEqual(r['reason'], reason)
                    self.assertFalse(r['identification_performed'])
                    self.assertIsNone(r['performance_metrics'])
            b.write_text(prefix + '901\n150,0,0,0,2,0\n', encoding='utf-8')
            self.assertEqual(preflight(a, b)['reason'], 'incompatible_wavenumber_grid')
            b.write_text(prefix + '900\n150,0,0,0,2,0\n', encoding='utf-8')
            self.assertEqual(preflight(a, b)['reason'],
                             'no_validated_component_identity_and_condition_contract')

    def test_reformatted_spectral_series_not_independent(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / 'a.csv', Path(d) / 'b.csv'
            a.write_bytes(b'Temp,Gram-Schmidt,TG,DTG,800,900\n150,0,0,0,1,0\n151,0,0,0,0,2\n')
            b.write_bytes(b'Temp,Gram-Schmidt,TG,DTG,800.0,9e2\r\n155,5,7,8,1.0,-0.0\r\n156,9,3,4,0,2e0\r\n')
            r = preflight(a, b)
            self.assertNotEqual(r['observed']['sha256'], r['reference']['sha256'])
            self.assertEqual(r['observed']['spectral_series_sha256'], r['reference']['spectral_series_sha256'])
            self.assertEqual(r['status'], 'unresolved')
            self.assertEqual(r['reason'], 'identical_spectral_series_not_independent')
            self.assertFalse(r['identification_performed'])
            self.assertIsNone(r['performance_metrics'])

    def test_rejects_malformed_or_zero_files(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'bad.csv'
            for line, reason in [
                ('151,0,0,0,1', 'ragged'),
                ('151,0,0,0,nan,0', 'nonfinite'),
                ('151,0,0,0,0,0', 'wholly zero'),
            ]:
                with self.subTest(reason=reason):
                    p.write_text('Temp,Gram-Schmidt,TG,DTG,800,900\n'+line+'\n', encoding='utf-8')
                    with self.assertRaisesRegex(ValueError, reason):
                        preflight(p)

    def test_partial_numeric_frame_overlap_requires_review(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / 'a.csv', Path(d) / 'b.csv'
            a.write_text('Temp,Gram-Schmidt,TG,DTG,800,900\n150,0,0,0,1,0\n151,0,0,0,0,2\n')
            b.write_text('Temp,Gram-Schmidt,TG,DTG,800.0,9e2\n160,5,7,8,0,3\n161,5,7,8,1.0,-0.0\n162,5,7,8,1e0,0\n')
            r = preflight(a, b)
            self.assertEqual(r['reason'], 'overlapping_nonzero_frames_require_provenance_review')
            self.assertEqual(r['shared_unique_nonzero_frames'], 1)
            self.assertEqual(r['status'], 'unresolved')
            self.assertFalse(r['identification_performed'])
            self.assertIsNone(r['performance_metrics'])

    def test_shared_zero_frame_is_not_overlap_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / 'a.csv', Path(d) / 'b.csv'
            header = 'Temp,Gram-Schmidt,TG,DTG,800,900\n150,0,0,0,0,0\n'
            a.write_text(header + '151,0,0,0,1,0\n')
            b.write_text(header + '151,0,0,0,2,0\n')
            r = preflight(a, b)
            self.assertEqual(r['shared_unique_nonzero_frames'], 0)
            self.assertEqual(r['reason'], 'no_validated_component_identity_and_condition_contract')
            self.assertFalse(r['identification_performed'])
            self.assertIsNone(r['performance_metrics'])
