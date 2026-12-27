import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import URLError
from orchestrator.agent import demo, execute
from orchestrator.deepseek_policy import choose, URL


@patch.dict(os.environ, {'DEEPSEEK_API_KEY':'fixture-token'})
@patch('orchestrator.deepseek_policy.build_opener')
class Policy(unittest.TestCase):
    facts=dict(unmatched_peaks=1, possible_gc_coelution=0, new_compatible_references=2)

    def reply(self, op, letter):
        msg={'content':json.dumps({'action':letter})}
        op.return_value.open.return_value=io.BytesIO(json.dumps({'choices':[{'message':msg}]}).encode())

    def test_no_input_leak(self, op):
        self.reply(op,'A')
        self.assertEqual(choose(dict(self.facts, sample='NOT_FOR_API')), 'A')
        req=op.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url,URL)
        self.assertNotIn(b'NOT_FOR_API',req.data)
        self.assertNotIn(b'fixture-token',req.data)
        with self.assertRaises(ValueError):
            choose(dict(self.facts,unmatched_peaks='name'))

    def test_no_action_no_request(self, op):
        self.assertEqual(choose(dict(self.facts,new_compatible_references=0)),'C')
        op.assert_not_called()

    def test_transport_failure_is_not_a_model_decision(self, op):
        op.return_value.open.side_effect=URLError('test')
        with self.assertRaisesRegex(RuntimeError,'transport'):
            choose(self.facts)

    def test_forbidden_action(self, op):
        self.reply(op,'B')
        self.assertEqual(choose(self.facts),'invalid')

    def test_mocked_agent(self, op):
        self.reply(op,'A')
        with TemporaryDirectory() as d:
            r=execute('分析 TG-FTIR 未归属峰',*demo(Path(d)),budget=3,deepseek=True)
        self.assertEqual(r['trace']['added_candidates'],['A'])
        self.assertEqual(r['trace']['tool_calls'],1)
        self.assertEqual(op.return_value.open.call_count,1)
        self.assertIsNone(r['accuracy'])
