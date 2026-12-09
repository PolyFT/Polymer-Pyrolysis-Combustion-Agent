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
