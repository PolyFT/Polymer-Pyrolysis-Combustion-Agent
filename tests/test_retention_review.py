"""No measured labels. Simulated data checks for scan-specific retention review."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cases.synthetic import catalog_demo
from cases.empa_ri import reviewed
from integrations.catalog import review_indices
from orchestrator.agent import execute, check, summary
from orchestrator.analyze import render


class PeakReview(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.case, self.lib = catalog_demo(Path(tmp.name))
        self.cfg = json.loads(self.case.read_text())
        self.gc = self.cfg['runs'][0]['chromatography']
        self.obs = dict(scan=27, index=550, source='simulation')
        self.gc.update(observations=[self.obs], tolerance=10, tolerance_source='simulation')

    def analyze(self, expanded=None):
        self.case.write_text(json.dumps(self.cfg))
        return execute('分析 GC-MS 未归属峰', self.case, self.lib, expanded, budget=2)

    def test_conflict_and_reports(self):
        r = self.analyze()
        self.assertNotIn('A', r['assessment']['claims'])
        self.assertIn('B', r['assessment']['claims'])
        self.assertIn('绝对差 50', summary(r))
        self.assertIn('超出容差', render(r['final']))
        self.assertEqual(r['trace']['tool_calls'], 0)

    def test_no_tolerance_or_incomparable(self):
        del self.gc['tolerance']
        for column, expected in [('simulation','no_tolerance'), ('other','conditions_differ'),
                                 (None, 'missing_conditions')]:
            self.gc['column'] = column
            result = self.analyze()
            proof = result['assessment']['claims']['A'][0]['ri_check']
            self.assertEqual(proof['status'], expected)
            self.assertEqual('absolute_difference' in proof, expected=='no_tolerance')

    def test_within_limit_does_not_promote(self):
        self.obs['index'] = 510
        event = dict(scan=27, status='unresolved', flags=['large_residual'], candidates=[dict(id='A')])
        review_indices([event], self.cfg['runs'][0], json.loads(self.lib.read_text())['records'])
        self.assertEqual(event['ri_check']['status'], 'within_tolerance')
        self.assertEqual(event['status'], 'unresolved')
        self.assertIn('A', self.analyze()['assessment']['claims'])

    def test_invalid_binding_and_limits(self):
        for changes in [dict(index=True), dict(index=float('inf')), dict(scan=28),
                        dict(scan=27.0), dict(source='')]:
            self.gc['observations'] = [dict(self.obs, **changes)]
            with self.assertRaises(ValueError):
                self.analyze()
        self.gc['observations'] = [self.obs, self.obs]
        with self.assertRaises(ValueError):
            self.analyze()
        self.gc['observations'] = [self.obs]
        for tolerance in (None, True, -5, 0, '10'):
            self.gc['tolerance'] = tolerance
            with self.assertRaises(ValueError):
                self.analyze()
        self.gc['tolerance'] = 5
        del self.gc['tolerance_source']
        with self.assertRaises(ValueError):
            self.analyze()

    def test_audit_detects_tampering(self):
        r = self.analyze()
        r['final']['runs']['gc']['events'][0]['ri_check']['observed'] = 500
        with self.assertRaisesRegex(ValueError, 'retention review mismatch'):
            check(r['final'], r['assessment'], json.loads(self.lib.read_text())['records'])

    def test_expansion_only_if_comparable_new_evidence(self):
        # Suppress unrelated synthetic unknowns, leaving only the conflict as a trigger.
        path = self.case.parent/self.cfg['runs'][0]['file']
        path.write_text(''.join(path.read_text().splitlines(keepends=True)[:68]))
        expanded = self.lib.with_name('larger.json')
        data = json.loads(self.lib.read_text())
        first = next(r for r in data['records'] if r['id']=='A' and r['kind']=='MS')
        new = dict(first, id='E', name='alternative', record_id='E',
                   ri=dict(first['ri'], index=550, column='other'))
        data['records'].append(new)
        for column, expected in [('other',0),('simulation',1)]:
            new['ri']['column'] = column
            expanded.write_text(json.dumps(data))
            r = self.analyze(expanded)
            self.assertNotIn('A', r['initial']['candidate_index'])
            self.assertEqual(r['trace']['tool_calls'], expected)
            if expected:
                self.assertEqual(r['trace']['rounds'][0]['action'], 'expand_catalog')
            self.assertNotIn('E', r['assessment']['claims'])

    def test_unknown_geometry_without_stereo_name(self):
        # Deliberately unspecified double-bond geometry in a metadata fixture.
        from rdkit import Chem
        molecule = Chem.MolFromSmiles('CC=CC')
        with self.assertRaisesRegex(ValueError, 'unspecified double bond'):
            reviewed(dict(name='control', smiles='CC=CC', formula='C4H8',
                          record_id='test', inchi=Chem.MolToInchi(molecule)))

    def test_no_record_and_method_mismatch(self):
        self.obs['scan'] = 56
        result = self.analyze()
        self.assertEqual(result['assessment']['claims']['B'][0]['ri_check']['status'], 'no_record')
        self.obs['scan'] = 27
        for key, value in [('temperature_c', 130), ('index_type', 'other')]:
            before = self.gc[key]
            self.gc[key] = value
            check = self.analyze()['assessment']['claims']['A'][0]['ri_check']
            self.assertEqual(check['status'], 'conditions_differ')
            self.assertNotIn('absolute_difference', check)
            self.gc[key] = before
