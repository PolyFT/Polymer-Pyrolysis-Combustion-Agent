import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from cases.synthetic import catalog_demo
from orchestrator.agent import execute
from integrations.qualitative import review_gc_repeats

class GCReview(unittest.TestCase):
    def test_same_reference_at_distinct_maxima(self):
        rows=[dict(status='candidate',scan=i,candidates=[{'id':k}],flags=[]) for i,k in [(5,'X'),(50,'Y'),(200,'X')]]
        review_gc_repeats(rows)
        self.assertEqual([r['status'] for r in rows], ['unresolved','candidate','unresolved'])
        self.assertEqual(rows[0]['candidates'][0]['id'],'X')
        self.assertEqual(rows[2]['flags'],['repeated_gc_reference'])

    def test_observations_only(self):
        with TemporaryDirectory() as d:
            case,lib=catalog_demo(Path(d))
            data=json.loads(case.read_text())
            gc=data['runs'][0]
            gc.pop('energy_ev')
            gc.pop('ionization')
            gc['peaks_only']=True
            gc['source_qc'] = {'above_one_pct': [2]}
            case.write_text(json.dumps(data))
            r=execute('分析 Py-GC/MS',case,lib)
            run=r['final']['runs']['gc']
            self.assertEqual(run['compatible_count'],0)
            self.assertGreater(len(run['events']),0)
            self.assertFalse(r['final']['candidate_index'])
            self.assertIn('peaks_only',run['flags'])
            self.assertIn('source_tic_disagreement', run['flags'])
            self.assertFalse(r['trace']['invoked'])

    def test_public_tic_qc(self):
        from cases.public_gc import compare
        qc = compare([0, 5, 0, 6, 0], [0, 5, 0, 150, 0])
        self.assertEqual(qc['above_ten_pct'], [3])
        self.assertEqual((qc['from_arrays'], qc['from_metadata']), (2, 1))

    def test_unverified_input_is_rejected_before_parsing(self):
        from cases.public_gc import convert
        with TemporaryDirectory() as d:
            p = Path(d)/'input'
            p.write_bytes(b'unsupported')
            with self.assertRaisesRegex(ValueError, 'digest'):
                convert('17B', p, Path(d)/'output')

    def test_group_holdout_rejects_no_independent_references(self):
        from cases.ei_holdout import challenge
        # Synthetic controls for the validation logic only.
        rows = [dict(id=i, cid=i, inchikey=str(i), sha256=str(i), acquisition='same',
                     kind='MS', origin='measured', ionization='EI', energy_ev=70,
                     ms_level=1, profile=[[40,1],[41,1]]) for i in (1,2)]
        with self.assertRaisesRegex(ValueError, 'common condition'):
            challenge(rows)
