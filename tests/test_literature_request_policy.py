"""Offline checks for bounded bibliographic metadata requests."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from automation import run_batch


class LiteratureRequestPolicyTests(unittest.TestCase):
    def run_discovery(self, effects):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "automation").mkdir()
            (root / "automation" / "topics.json").write_text(
                json.dumps({"groups": [["first", "second"]], "per_query": 2}),
                encoding="utf-8",
            )
            with patch.object(run_batch, "ROOT", root), \
                 patch.object(run_batch, "fetch", side_effect=effects) as fetch, \
                 patch.object(run_batch.time, "sleep") as sleep, \
                 patch.object(run_batch, "save") as save:
                run_batch.discover(0)
                return fetch.call_count, sleep.call_args_list, save.call_args.args[1]

    def test_rate_limit_defers_remaining_queries_without_retry(self):
        empty = (200, "application/json", b'{"message":{"items":[]}}')
        for status in (403, 429):
            with self.subTest(status=status):
                limited = HTTPError("https://api.crossref.org/works", status,
                                    "limited", {"Retry-After": "60"}, None)
                calls, sleeps, result = self.run_discovery([empty, limited])
                self.assertEqual(calls, 2)
                self.assertEqual([c.args[0] for c in sleeps], [1.1, 1.1])
                self.assertEqual([q["status"] for q in result["queries"]],
                                 ["ok", "unavailable", "deferred", "deferred"])
                self.assertEqual(result["queries"][1]["retry_after"], "60")
                self.assertEqual(result["queries"][2]["reason"], f"provider_http_{status}")

    def test_successful_queries_are_sequentially_paced(self):
        empty = (200, "application/json", b'{"message":{"items":[]}}')
        calls, sleeps, result = self.run_discovery([empty] * 4)
        self.assertEqual(calls, 4)
        self.assertEqual([c.args[0] for c in sleeps], [1.1] * 4)
        self.assertEqual([q["status"] for q in result["queries"]], ["ok"] * 4)
