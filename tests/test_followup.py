"""Control tests use injected choices. Real model execution has a separate Actions job."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cases.synthetic import catalog_demo
from orchestrator.followup import followup, qwen


class Followup(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.case, self.full = catalog_demo(Path(tmp.name))
        self.small = self.full.with_name('small.json')
        data = json.loads(self.full.read_text())
        data['records'] = [r for r in data['records'] if r['id']!='A']
        self.small.write_text(json.dumps(data))

    def execute(self, choose):
        return followup(self.case,self.small,self.full,choose)

    def test_rescreen(self):
        def choose(facts):
            self.assertTrue(all(type(v) is int for v in facts.values()))
            self.assertEqual(facts['new_compatible_references'],2)
            return 'A'
        first, final, trace = self.execute(choose)
        self.assertNotEqual(first['snapshot'], final['snapshot'])
        self.assertEqual(trace['added_candidates'],['A'])
        for run in final['runs'].values():
            self.assertEqual(run['events'][-1]['status'],'unresolved')
        self.assertIsNone(final['accuracy'])

    def test_no_extra_tool(self):
        _,_,trace = followup(self.case,self.full,None,lambda _: self.fail('no model needed'))
        self.assertFalse(trace['invoked'])

    def test_bad_output(self):
        for bad in ['A; rm', ['A'], 'Z', None]:
            first, final, trace = self.execute(lambda _:bad)
            self.assertTrue(trace['blocked'])
            self.assertIs(first,final)

    def test_mutation(self):
        def choose(_):
            self.full.write_text(self.full.read_text()+' ')
            return 'A'
        with self.assertRaises(ValueError):
            self.execute(choose)

    def test_not_superset(self):
        with self.assertRaises(ValueError):
            followup(self.case,self.full,self.small,lambda _:self.fail('unsafe catalog'))

    def test_unverified_model(self):
        with self.assertRaises(ValueError):
            qwen(self.case)
