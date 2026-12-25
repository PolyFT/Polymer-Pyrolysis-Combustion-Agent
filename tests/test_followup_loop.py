"""Bounded controller tests: synthetic control doubles, not scientific accuracy."""
import unittest
from unittest.mock import Mock, patch
from orchestrator import followup as loop


class TestLoop(unittest.TestCase):
    def setUp(self):
        self.small = [dict(kind='MS', id='A')]
        self.full = self.small + [dict(kind='MS', id='B')]
        self.a = [dict(artifact_id='catalog',content_sha256='small')]
        self.b = [dict(artifact_id='catalog',content_sha256='large')]
        self.paths = {'gc1':'p1','gc2':'p2'}
        mix = dict(status='unresolved', observed=[1,2], flags=['low_similarity_or_coelution'])
        gap = dict(status='unresolved', observed=[3,4], flags=['no_overlap'])
        def report(snapshot, artifacts, events, ids):
            return dict(snapshot=snapshot, artifacts=artifacts, elements=[], candidate_index={i:[] for i in ids}, runs={r:dict(method='Py-GC/MS', metadata={}, events=events) for r in self.paths})
        self.first = report('first',self.a,[mix,gap],['A'])
        self.final = report('final',self.b,[mix],['A','B'])
        mocks = patch.multiple(loop,
            analyze=Mock(side_effect=lambda c,k: self.first if k=='small' else self.final),
            read_case=Mock(side_effect=lambda c,k: ({'scope':'synthetic'},self.paths,self.small if k=='small' else self.full,self.a if k=='small' else self.b)),
            prepare=Mock(return_value=(None,None,None,None,[self.full[-1]])),
            gc_apices=Mock(return_value={'interpretation':'diagnostic_only_same_acquisition'}))
        mocks.start()
        self.addCleanup(mocks.stop)

    def run_loop(self,budget,choose=None):
        return loop.followup('case','small','full',choose,budget=budget)

    def test_multiple_rounds(self):
        a,b,t = self.run_loop(4)
        self.assertEqual([s['action'] for s in t['rounds']], ['expand_catalog','gc_ion_apices','gc_ion_apices','stop_unknown'])
        self.assertEqual(t['tool_calls'],3)
        self.assertEqual(t['stop_reason'],'no_permitted_followup')
        self.assertEqual(t['added_candidates'],['B'])
        self.assertEqual(list(t['diagnostics']),['gc1','gc2'])
        self.assertEqual(loop.analyze.call_count,2)
        self.assertEqual(loop.gc_apices.call_count,2)
        self.assertEqual(t['rounds'][1]['facts']['new_compatible_references'],0)
        self.assertEqual(t['rounds'][2]['facts']['completed_gc_reviews'],1)
        self.assertIs(b,self.final)

    def test_budget(self):
        _,_,t=self.run_loop(2)
        self.assertEqual(t['tool_calls'],2)
        self.assertEqual(t['stop_reason'],'budget_exhausted')
        self.assertEqual(t['rounds'][-1]['deferred_review_ids'],['gc2'])
        self.assertEqual(loop.gc_apices.call_count,1)

    def test_repeat_denied(self):
        _,_,t=self.run_loop(4,lambda _: 'A')
        self.assertEqual(t['stop_reason'],'invalid_or_disallowed_choice')
        self.assertEqual(t['tool_calls'],1)
        self.assertEqual(loop.analyze.call_count,2)
        loop.gc_apices.assert_not_called()

    def test_single_compat(self):
        _,_,t=self.run_loop(1)
        self.assertNotIn('rounds',t)
        self.assertEqual(t['action'],'expand_catalog')
        self.assertEqual(t['stop_reason'],'budget_exhausted')

    def test_invalid_budget(self):
        for b in (0,9,True,1.5):
            with self.assertRaises(ValueError): self.run_loop(b)
        loop.analyze.assert_not_called()

    def test_policy_stop(self):
        _,_,t=self.run_loop(3,lambda _: 'C')
        self.assertEqual(t['tool_calls'],0)
        self.assertEqual(t['stop_reason'],'policy_stop')
        loop.gc_apices.assert_not_called()

    def test_diagnostic_evidence_unchanged(self):
        a,b,t=self.run_loop(2,lambda _: 'B')
        self.assertIs(a,b)
        self.assertEqual(t['added_candidates'],[])
        self.assertEqual(list(t['diagnostics']),['gc1','gc2'])


class SyntheticIntegration(unittest.TestCase):
    def test_cli_multiround_replay(self):
        import json
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo, replay = root/'demo', root/'replay'
            cmd = [sys.executable,'-m','orchestrator.followup','--budget','3']
            subprocess.run(cmd+['--demo','--out',str(demo)],check=True,capture_output=True,text=True)
            inputs=demo/'inputs'
            subprocess.run(cmd+['--case',str(inputs/'case.json'),'--catalog',str(inputs/'short.json'),
                                '--expanded',str(inputs/'catalog.json'),'--out',str(replay)],
                           check=True,capture_output=True,text=True)
            for name in ('decision.json','initial/report.json','final/report.json'):
                self.assertEqual((demo/name).read_bytes(),(replay/name).read_bytes(),name)
            t=json.loads((demo/'decision.json').read_text())
            report=json.loads((demo/'final/report.json').read_text())
            self.assertEqual(t['rounds'][0]['action'],'expand_catalog')
            self.assertEqual(sum(s['tool_calls'] for s in t['rounds']),t['tool_calls'])
            self.assertLessEqual(t['tool_calls'],3)
            self.assertEqual(report['scope'],'synthetic')
            self.assertIsNone(report['accuracy'])
            self.assertTrue(all(run['events'][-1]['status']=='unresolved' for run in report['runs'].values()))


class TestQwenMask(unittest.TestCase):
    def test_grammar_updates_with_evidence(self):
        import sys
        from types import SimpleNamespace
        from pathlib import Path
        backend = Mock(side_effect=[{'choices':[{'text':'A'}]}, {'choices':[{'text':'B'}]}, {'choices':[{'text':'C'}]}])
        grammar = Mock(side_effect=lambda rule, **kw: rule)
        module = SimpleNamespace(Llama=Mock(return_value=backend), LlamaGrammar=SimpleNamespace(from_string=grammar))
        with patch.dict(sys.modules, {'llama_cpp':module}), patch.object(loop, 'digest', return_value=loop.WEIGHT_SHA256):
            choose = loop.qwen(Path('mock.gguf'))
            for facts, expected in [
                (dict(unmatched_peaks=7, possible_gc_coelution=2, new_compatible_references=2), 'A'),
                (dict(unmatched_peaks=0, possible_gc_coelution=1, new_compatible_references=0), 'B'),
                (dict(unmatched_peaks=0, possible_gc_coelution=1, new_compatible_references=0), 'C')]:
                self.assertEqual(choose(facts), expected)
        self.assertEqual([c.args[0] for c in grammar.call_args_list], ['root ::= "C" | "A" | "B"', 'root ::= "C" | "B"', 'root ::= "C" | "B"'])
        self.assertNotIn('A: Search', backend.call_args_list[1].args[0])
        self.assertIn('B: Inspect', backend.call_args_list[1].args[0])
        self.assertIn('C: Stop', backend.call_args_list[1].args[0])
        self.assertEqual(backend.call_count, 3)

    def test_allowlist_all_combinations(self):
        for extra, mixed, expected in [(0,0,['C']), (2,0,['C','A']), (0,1,['C','B']), (2,1,['C','A','B'])]:
            self.assertEqual(loop.allowed_choices(dict(new_compatible_references=extra, possible_gc_coelution=mixed)), expected)

