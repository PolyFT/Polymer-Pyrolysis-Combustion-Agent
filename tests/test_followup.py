"""Control tests use injected choices. Real model execution has a separate Actions job."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cases.synthetic import catalog_demo
from orchestrator.analyze import analyze, analyze_run
from orchestrator.followup import baseline_choice, followup, qwen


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

    def test_deterministic_default(self):
        first, final, trace = followup(self.case, self.small, self.full)
        self.assertEqual(trace['decision_policy'], 'deterministic')
        self.assertEqual(trace['action'], 'expand_catalog')
        self.assertEqual(trace['tool_calls'], 1)
        self.assertEqual(trace['added_candidates'], ['A'])
        self.assertNotEqual(first['snapshot'], final['snapshot'])
        self.assertIsNone(final['accuracy'])
        self.assertTrue(all(run['events'][-1]['status'] == 'unresolved'
                            for run in final['runs'].values()))
        _, replay, repeated = followup(self.case, self.small, self.full)
        self.assertEqual(trace, repeated)
        self.assertEqual(final, replay)

    def test_policy_priority_and_stop(self):
        for unmatched, extra, coelution, expected in [
            (1, 1, 1, 'A'), (0, 1, 1, 'B'), (1, 0, 1, 'B'),
            (1, 0, 0, 'C'), (0, 0, 0, 'C')
        ]:
            self.assertEqual(baseline_choice(dict(
                unmatched_peaks=unmatched,
                new_compatible_references=extra,
                possible_gc_coelution=coelution)), expected)
        first, final, trace = followup(self.case, self.full)
        self.assertIs(first, final)
        self.assertEqual(trace['tool_calls'], 0)
        self.assertFalse(trace['invoked'])
        self.assertEqual(trace['action'], 'stop_unknown')
        self.assertEqual(trace['stop_reason'], 'no_permitted_followup')

    def test_no_extra_tool(self):
        _,_,trace = followup(self.case,self.full,None,lambda _: self.fail('no model needed'))
        self.assertFalse(trace['invoked'])

    def test_bad_output(self):
        for bad in ['A; rm', ['A'], 'Z', None]:
            first, final, trace = self.execute(lambda _:bad)
            self.assertTrue(trace['blocked'])
            self.assertEqual(trace['stop_reason'], 'invalid_or_disallowed_choice')
            self.assertIs(first,final)

    def test_gc_review_budget_counts_actual_invocations(self):
        # Control-only fixture: two unresolved GC runs, no spectral calculations.
        # The second run must remain explicitly deferred, not silently analyzed.
        event = dict(status='unresolved', observed=[1, 2],
                     flags=['low_similarity_or_coelution'])
        artifacts = []
        first = dict(snapshot='fixture', artifacts=artifacts, elements=[],
                     runs={rid: dict(method='Py-GC/MS', metadata={}, events=[event])
                           for rid in ('gc1', 'gc2')})
        paths = {'gc1': Path('fixture1'), 'gc2': Path('fixture2')}
        with patch('orchestrator.followup.analyze', return_value=first), \
             patch('orchestrator.followup.read_case',
                   return_value=({'scope': 'synthetic'}, paths, [], artifacts)), \
             patch('orchestrator.followup.gc_apices', return_value={}) as call:
            initial, final, trace = followup(self.case, self.small)
            self.assertIs(initial, final)
            self.assertEqual(trace['action'], 'gc_ion_apices')
            self.assertEqual(trace['tool_calls'], 1)
            self.assertEqual(trace['stop_reason'], 'budget_exhausted')
            self.assertEqual(list(trace['diagnostics']), ['gc1'])
            self.assertEqual(trace['deferred_review_ids'], ['gc2'])
            call.assert_called_once_with(paths['gc1'], {}, [], 'synthetic', [])

    def test_mutation(self):
        def choose(_):
            self.full.write_text(self.full.read_text()+' ')
            return 'A'
        with self.assertRaises(ValueError):
            self.execute(choose)

    def test_not_superset(self):
        with self.assertRaises(ValueError):
            followup(self.case,self.full,self.small,lambda _:self.fail('unsafe catalog'))

    def test_demo_cli_exports_replayable_inputs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo, replay = root/'demo', root/'replay'
            command = [sys.executable, '-m', 'orchestrator.followup']
            subprocess.run(command + ['--demo', '--out', str(demo)],
                           check=True, capture_output=True, text=True)
            inputs = demo/'inputs'
            subprocess.run(command + ['--case', str(inputs/'case.json'),
                           '--catalog', str(inputs/'short.json'),
                           '--expanded', str(inputs/'catalog.json'),
                           '--out', str(replay)],
                           check=True, capture_output=True, text=True)
            for name in ('decision.json', 'initial/report.json', 'final/report.json',
                         'initial/report.md', 'final/report.md',
                         'initial/profiles.csv', 'final/profiles.csv'):
                self.assertEqual((demo/name).read_bytes(), (replay/name).read_bytes(), name)
            self.assertFalse((replay/'inputs').exists())
            self.assertIsNone(json.loads((replay/'final/report.json').read_text())['accuracy'])

    def test_analyze_refuses_changed_inputs(self):
        # Run the real numerical pipeline on generated fixtures, then mutate one
        # input before publication. A stale hash must never label a report.
        for target in (self.case, self.full, self.case.parent/'gc.csv'):
            original = target.read_bytes()
            def mutate_after_run(*args, **kwargs):
                result = analyze_run(*args, **kwargs)
                target.write_bytes(original + bytes([10]))
                return result
            try:
                with patch('orchestrator.analyze.analyze_run', side_effect=mutate_after_run):
                    with self.assertRaisesRegex(ValueError, 'inputs changed during analysis'):
                        analyze(self.case, self.full)
            finally:
                target.write_bytes(original)
        report = analyze(self.case, self.full)
        self.assertEqual(report['scope'], 'synthetic')
        self.assertIsNone(report['accuracy'])

    def test_failed_demo_is_not_published(self):
        from orchestrator.followup import main
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            with patch('sys.argv', ['followup', '--demo', '--out', str(out)]), \
                 patch('orchestrator.followup.followup',
                       return_value=({}, {}, {'action': 'stop_unknown'})), \
                 patch('orchestrator.followup.write_report') as writer:
                with self.assertRaisesRegex(RuntimeError, 'no report published'):
                    main()
                writer.assert_not_called()
            self.assertFalse(out.exists())

    def test_failed_final_report_leaves_no_partial_bundle(self):
        from orchestrator.followup import main
        from orchestrator.analyze import write_report
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / 'out'
            calls = []
            def fail_second(report, path):
                calls.append(path)
                if len(calls) == 2:
                    raise OSError('injected final report failure')
                write_report(report, path)
            with patch('sys.argv', ['followup', '--demo', '--out', str(out)]), \
                 patch('orchestrator.followup.write_report', side_effect=fail_second):
                with self.assertRaisesRegex(OSError, 'injected final report failure'):
                    main()
            self.assertEqual(len(calls), 2)
            self.assertEqual(list(root.iterdir()), [])

    def test_unverified_model(self):
        with self.assertRaises(ValueError):
            qwen(self.case)
