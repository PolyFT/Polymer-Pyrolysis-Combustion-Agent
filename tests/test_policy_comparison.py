"""Software comparison only; no experimental data or accuracy claims."""
import unittest
from orchestrator.compare_policies import summarize, compare_demo


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.report = dict(scope='synthetic', accuracy=None, snapshot='same',
                           runs={'test':{'events':[{'status':'unresolved'}]}})
        self.trace = dict(before='same',after='same',tool_calls=0,stop_reason='policy_stop',
                          rounds=[dict(action='stop_unknown',permitted=['stop_unknown'],
                                       invoked=True,tool_calls=0)])

    def test_counts(self):
        result = summarize(self.report,self.report,self.trace,3)
        self.assertEqual(result['decisions'],1)
        self.assertEqual(result['tool_calls'],0)
        self.assertTrue(result['fixture_unknowns_retained'])

    def test_bad_accounting(self):
        self.trace['tool_calls'] = 1
        with self.assertRaisesRegex(ValueError,'accounting'):
            summarize(self.report,self.report,self.trace,3)

    def test_bad_scope(self):
        self.report['scope'] = 'measured'
        with self.assertRaisesRegex(ValueError,'synthetic'):
            summarize(self.report,self.report,self.trace,3)

    def test_bad_action(self):
        self.trace['rounds'][0]['action'] = 'not_allowed'
        with self.assertRaisesRegex(ValueError,'unpermitted'):
            summarize(self.report,self.report,self.trace,3)


class SyntheticComparisonTests(unittest.TestCase):
    def test_same_policy(self):
        from orchestrator.followup import baseline_choice
        result = compare_demo(baseline_choice)
        self.assertEqual(result['fixed_priority'],result['injected_policy'])
        self.assertTrue(result['same_final_snapshot'])
        self.assertIsNone(result['scientific_accuracy'])

    def test_abstention(self):
        result = compare_demo(lambda _: 'C')
        self.assertEqual(result['injected_policy']['tool_calls'],0)
        self.assertEqual(result['injected_policy']['stop_reason'],'policy_stop')
        self.assertTrue(result['injected_policy']['fixture_unknowns_retained'])
        self.assertLess(result['tool_call_delta'],0)

    def test_invalid_budget(self):
        for budget in (1,9,True,2.5):
            with self.assertRaises(ValueError):
                compare_demo(lambda _: 'C',budget)
