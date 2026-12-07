import tempfile
import unittest
from pathlib import Path
from integrations.open_spectra import massbank, massbank_text, msp

class TestOpenSpectra(unittest.TestCase):
    def test_massbank_explicit_ei(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"record.txt"
            p.write_text("ACCESSION: TEST1\nLICENSE: CC BY\nAC$MASS_SPECTROMETRY: IONIZATION EI\nAC$MASS_SPECTROMETRY: MS_TYPE MS\nPK$PEAK: m/z int. rel.int.\n  31 100 999\n  45 40 400\n//\n")
            r=massbank(p)
            self.assertEqual(r["record_id"],"TEST1")
            self.assertEqual(r["peaks"],[[31.,100.],[45.,40.]])
            p.write_text(p.read_text().replace("IONIZATION EI","IONIZATION ESI"))
            self.assertIsNone(massbank(p))
    def test_massbank_requires_explicit_ms1_and_ei(self):
        header="ACCESSION: SYNTHETIC\nLICENSE: CC BY\nAC$MASS_SPECTROMETRY: "
        peaks="\nPK$PEAK: m/z int. rel.int.\n  78 100 999\n//\n"
        for fields in [
            "IONIZATION_ENERGY EI 70 eV\nAC$MASS_SPECTROMETRY: MS_TYPE MS",
            "IONIZATION EI",
            "IONIZATION EI\nAC$MASS_SPECTROMETRY: MS_TYPE MS4",
            "IONIZATION EI\nAC$MASS_SPECTROMETRY: MS_TYPE MSn",
            "IONIZATION EI\nAC$MASS_SPECTROMETRY: IONIZATION CI\nAC$MASS_SPECTROMETRY: MS_TYPE MS",
        ]:
            with self.subTest(fields=fields):
                self.assertIsNone(massbank_text(header+fields+peaks))
        self.assertIsNotNone(massbank_text(header+"IONIZATION EI\nAC$MASS_SPECTROMETRY: MS_TYPE MS"+peaks))

    def test_msp_no_gc_inference(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"sample.msp"
            p.write_text("Name: A\nIonization: EI\nNum Peaks: 2\n31 100; 45 40\n\nName: B\nInstrument Type: GC-MS\nNum Peaks: 1\n31 90\n")
            rows=list(msp(p))
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["record_id"],"A")
            self.assertEqual(rows[0]["peaks"],[[31.,100.],[45.,40.]])
if __name__=="__main__": unittest.main()
