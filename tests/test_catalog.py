import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import importlib.util

if not all(importlib.util.find_spec(m) for m in ['numpy','scipy']):
    raise unittest.SkipTest('numerical dependencies required')
from cases.public_catalog import pubchem
from cases.synthetic import catalog_demo
from integrations.catalog import lookup, retention
from orchestrator.analyze import analyze


class CatalogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.case, self.catalog = catalog_demo(Path(tmp.name))
        self.data = json.loads(self.catalog.read_text(encoding='utf8'))

    def run_catalog(self):
        self.catalog.write_text(json.dumps(self.data), encoding='utf8')
        return analyze(self.case, self.catalog)

    def test_query_without_candidates(self):
        self.assertNotIn('references', json.loads(self.case.read_text(encoding='utf8')))
        bare = analyze(self.case)
        self.assertFalse(bare['candidate_index'])
        complete = self.run_catalog()
        self.assertEqual(set(complete['candidate_index']),{'A','B'})
        self.assertNotEqual(bare['snapshot'],complete['snapshot'])
        self.data['records'] = [x for x in self.data['records'] if x['id']!='A']
        limited = self.run_catalog()
        self.assertNotEqual(limited['snapshot'],complete['snapshot'])
        self.assertEqual(set(limited['candidate_index']),{'B'})
        self.assertEqual(limited['runs']['gc']['events'][0]['status'],'unresolved')

    def test_distinct_scope(self):
        self.data['scope']='authorized_public'
        with self.assertRaises(ValueError):
            self.run_catalog()

    def test_do_not_mix_with_curated_list(self):
        cfg = json.loads(self.case.read_text(encoding='utf8'))
        cfg['references'] = self.data['records'][:1]
        self.case.write_text(json.dumps(cfg),encoding='utf8')
        with self.assertRaises(ValueError):
            self.run_catalog()

    def test_same_formula_distinct_candidates(self):
        rows = [dict(id=cid,name=cid,formula='C2H6O') for cid in ['X','Y']]
        self.assertEqual(len(lookup(rows,'formula','C2H6O')),2)
        self.assertFalse(lookup(rows,'formula','C2H6'))
        with self.assertRaises(ValueError):
            lookup(rows,'mz','46')

    def test_ri_not_interchangeable(self):
        r=dict(id='A',ri=dict(index=500,column='demo',temperature_c=120,type='KOVATS_RTI'))
        self.assertFalse(retention([r],'A')[0]['conditions_match'])
        self.assertFalse(retention([r],'A','other',120,'KOVATS_RTI')[0]['conditions_match'])
        self.assertFalse(retention([r],'A','demo',120,'LRI')[0]['conditions_match'])
        self.assertTrue(retention([r],'A','demo',120,'KOVATS_RTI')[0]['conditions_match'])

    def test_structure_conflict_and_outage(self):
        rows = [dict(cid=1,formula='C2H6O',inchi='label 1',record_id='test')]
        data = dict(PropertyTable=dict(Properties=[dict(CID=1,MolecularFormula='C2H6O',InChI='label 2')]))
        with patch('cases.public_catalog.fetch',return_value=json.dumps(data)):
            with self.assertRaises(ValueError):
                pubchem(rows)
        with patch('cases.public_catalog.fetch',side_effect=TimeoutError):
            pubchem(rows)
        self.assertEqual(rows[0]['pubchem_status'],'unavailable')

    def test_linked_reference_by_modality(self):
        report = self.run_catalog()
        for rid, rows in report['evidence'].items():
            self.assertEqual(set(rows),{'A','B'})
            for cid, evidence in rows.items():
                kind = 'IR' if rid=='ftir' else 'MS'
                self.assertEqual(evidence['reference']['record_id'],kind+'-'+cid)
                if rid!='gc':
                    self.assertEqual(evidence['retention']['status'],'not_applicable')
        self.assertEqual(report['evidence']['gc']['A']['retention']['status'],'conditions_match')
        self.assertEqual(report['evidence']['gc']['B']['retention']['status'],'no_record')

    def test_incomparable_ri_never_promotes_or_discards(self):
        before = self.run_catalog()
        cfg = json.loads(self.case.read_text(encoding='utf8'))
        for column, state in [('different','conditions_differ'),(None,'missing_conditions')]:
            cfg['runs'][0]['chromatography']['column']=column
            self.case.write_text(json.dumps(cfg),encoding='utf8')
            after = self.run_catalog()
            self.assertEqual(after['candidate_index'],before['candidate_index'])
            self.assertEqual(after['evidence']['gc']['A']['retention']['status'],state)

    def test_identity_must_agree_before_join(self):
        for i, item in enumerate(self.data['records']):
            if item['id']=='A':
                item['cid']=i+1
        with self.assertRaisesRegex(ValueError,'conflicting structure'):
            self.run_catalog()
