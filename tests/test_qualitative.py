"""Synthetic files only. No chemical validation and no network calls."""
import csv
import json
from pathlib import Path
import tempfile
import unittest

try:
    import numpy as np
    from scipy.io import netcdf_file
except ModuleNotFoundError as exc:
    if exc.name not in {'numpy','scipy'}:
        raise
    raise unittest.SkipTest('Run after installing requirements-baseline.txt') from exc

from cases.synthetic import make_demo
from integrations.acquisition import read_run
from orchestrator.analyze import analyze, write_report


class ScreeningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.case = make_demo(self.root)
        self.cfg = json.loads(self.case.read_text(encoding='utf8'))

    def check(self):
        self.case.write_text(json.dumps(self.cfg), encoding='utf8')
        return analyze(self.case)

    def test_three_methods_and_unmatched(self):
        r = self.check()
        self.assertEqual(set(r['candidate_index']), {'A','B'})
        self.assertIsNone(r['accuracy'])
        for run in r['runs'].values():
            known = {c['id'] for e in run['events'] if e['status']=='candidate' for c in e['candidates']}
            self.assertEqual(known, {'A','B'})
            self.assertEqual(run['counts']['unresolved'], 1)
            self.assertEqual(run['events'][-1]['status'], 'unresolved')
            self.assertEqual(run['events'][-1]['candidates'], [])
        self.assertEqual(r['runs']['gc']['events'][0]['scan'], 27)
        self.assertTrue(any(len(e['candidates'])==2 for e in r['runs']['ftir']['events']))
        for k in ('tgms','ftir'):
            series = r['runs'][k]['profiles']
            self.assertEqual([np.argmax(series[c]) for c in ('A','B')], [27,42])
        out = self.root/'out'
        write_report(r, out)
        self.assertEqual(json.loads((out/'report.json').read_text(encoding='utf8')), r)
        self.assertIn('未归属', (out/'report.md').read_text(encoding='utf8'))
        self.assertTrue((out/'profiles.csv').stat().st_size)
        with self.assertRaises(FileExistsError):
            write_report(r, out)

    def test_empty_library_keeps_peaks(self):
        self.cfg['references'] = []
        r = self.check()
        self.assertFalse(r['candidate_index'])
        self.assertIn('no_compatible_reference', r['runs']['gc']['events'][0]['flags'])

    def test_incompatible_settings(self):
        self.cfg['runs'][0]['energy_ev'] = 20
        self.cfg['runs'][1]['resolution_cm1'] = 2
        r = self.check()
        for k in ('gc','ftir'):
            self.assertEqual(r['runs'][k]['compatible_count'], 0)
            self.assertEqual(len(r['runs'][k]['excluded']), 2)

    def test_duplicate_alternative(self):
        a = self.cfg['references'][0]
        self.cfg['references'].append(dict(a, id='other', name='alternative'))
        r = self.check()
        self.assertIn('ambiguous_library_hits',r['runs']['gc']['events'][0]['flags'])
        self.assertIn('indistinguishable_profiles',r['runs']['tgms']['events'][0]['flags'])

    def test_element_warning(self):
        self.cfg['elements'] = ['C','H']
        for item in self.cfg['references']:
            if item['id']=='A':
                item['formula']='C2H6O'
        r = self.check()
        self.assertNotIn('A',r['candidate_index'])
        self.assertIn('check_element_sources',r['runs']['gc']['events'][0]['flags'])

    def test_msp_adapter(self):
        p = self.root/'test.msp'
        p.write_text('Name: A\nIonization: EI\nNum Peaks: 3\n31 1\n42 .5\n43 .6\n')
        a = self.cfg['references'][0]
        del a['profile']
        a.update(file=p.name, record_id='A', reviewed=True)
        self.assertEqual(self.check()['runs']['gc']['events'][0]['status'],'candidate')
        a['reviewed']=False
        with self.assertRaises(ValueError):
            self.check()

    def test_nrc(self):
        path = self.root/'ftir.csv'
        with path.open() as f:
            h, *rows = csv.reader(f)
        with path.open('w',newline='') as f:
            w=csv.writer(f)
            w.writerow(['Temp','Gram-Schmidt','TG','DTG']+[v[3:] for v in h[1:]])
            for row in rows:
                w.writerow([row[0],1,2,3]+row[1:])
        self.assertIn('A',self.check()['runs']['ftir']['profiles'])

    def test_cdf(self):
        p = self.root/'gc.cdf'
        with netcdf_file(p, 'w') as f:
            f.createDimension('scan', 7)
            f.createDimension('point', 21)
            def col(key, axis, data):
                var = f.createVariable(key,'d',(axis,))
                var[:] = data
                return var
            col('scan_acquisition_time','scan',np.arange(7)*60).units='seconds'
            col('point_count','scan',[3]*7)
            col('scan_index','scan',np.arange(7)*3)
            col('mass_values','point',[31.01,42.02,43.01]*7)
            col('intensity_values','point',np.outer([0,0,.2,1,.2,0,0],[1,.5,.6]).ravel())
        self.cfg['runs'][0].update(file=p.name, blank_frames=1)
        e = self.check()['runs']['gc']['events'][0]
        self.assertEqual(e['position'], 3)
        self.assertEqual(e['status'], 'candidate')

    def test_invalid_axis_and_nonfinite(self):
        p = self.root/'bad.csv'
        for bad in ('nan','0'):
            p.write_text(f'temp_c,mz_31\n1,0\n2,1\n{bad},3\n4,0\n5,0\n')
            with self.assertRaises(ValueError):
                read_run(p)

    def test_flat_signal(self):
        self.cfg['runs'][0]['min_signal'] = 5
        self.assertIn('no_resolved_peak', self.check()['runs']['gc']['flags'])

    def test_provenance_and_unsupported_ion_source(self):
        self.cfg['scope']='private'
        with self.assertRaises(ValueError):
            self.check()
        self.cfg['scope']='synthetic'
        self.cfg['runs'][0]['ionization']='ESI'
        with self.assertRaises(ValueError):
            self.check()

    def test_duplicate_inputs(self):
        self.cfg['runs'][1]['file']='gc.csv'
        with self.assertRaises(ValueError):
            self.check()
