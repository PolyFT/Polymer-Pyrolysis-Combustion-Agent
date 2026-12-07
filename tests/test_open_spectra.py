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
    def test_mona_quoted_comments_and_reference_class(self):
        # Synthetic peak data, metadata layout observed in public MoNA MSP exports.
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"sample.msp"
            def record(name,comment,extra=""):
                return f'Name: {name}\nComments: {comment}\n{extra}Num Peaks: 2\n31 100; 45 40\n\n'
            p.write_text(
                record("A",'"accession=TEST-A" "instrument type=EI-B" "ms level=MS1" "license=CC BY-NC-SA" "ionization mode=positive"')+
                record("B","Spectrum_type=Experimental EI spectrum")+
                record("C",'"Spectrum_type=Predicted EI spectrum"')+
                record("D",'"instrument type=EI-B" "ms level=MS4"')+
                record("E","EI was considered but not established","Instrument Type: GC-MS\n")+
                record("F",'"Spectrum_type=Experimental EI spectrum" "Spectrum_type=Predicted EI spectrum"')+
                record("G",'"instrument type=EI-B" "ms level=MS1"',"Ionization: ESI\n"))
            rows=list(msp(p))
            self.assertEqual([r["record_id"] for r in rows],["TEST-A","B","C","F"])
            self.assertEqual([r["reference_type"] for r in rows],["unreviewed","experimental_reported","predicted_reported","unreviewed"])
            self.assertEqual(rows[0]["license"],["CC BY-NC-SA"])
    def test_msp_declared_peak_count(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"sample.msp"
            p.write_text("Name: A\nIonization: EI\nNum Peaks: 2\n31 100\n")
            self.assertEqual(list(msp(p)),[])
    def test_msp_conflicting_ci_and_zero_signal(self):
        # Synthetic metadata and arbitrary peaks; not a scientific validation set.
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"sample.msp"
            for extra,signal in [
                ("Ionization: CI\n","31 100"),
                ("Ionization: chemical ionisation\n","31 100"),
                ("","31 0"),
            ]:
                with self.subTest(extra=extra,signal=signal):
                    p.write_text("Name: SYNTHETIC\nInstrument Type: EI-B\n"+extra+"Num Peaks: 1\n"+signal+"\n")
                    self.assertEqual(list(msp(p)),[])
            p.write_text("Name: SYNTHETIC\nInstrument Type: EI-B\nNum Peaks: 1\n31 100\n")
            self.assertEqual(len(list(msp(p))),1)

    def test_massbank_zero_signal(self):
        row="ACCESSION: SYNTHETIC\nAC$MASS_SPECTROMETRY: IONIZATION EI\nAC$MASS_SPECTROMETRY: MS_TYPE MS\nPK$PEAK: m/z int. rel.int.\n  31 0 0\n//\n"
        self.assertIsNone(massbank_text(row))

if __name__=="__main__": unittest.main()
