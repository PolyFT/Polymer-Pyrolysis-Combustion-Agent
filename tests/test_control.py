import unittest
from orchestrator.control import decide, fingerprint, followup_key, snapshot_id, validate_answer_coverage

class ControlTest(unittest.TestCase):
    def setUp(self):
        self.a={"request_id":"q","snapshot_id":"v1","decision":"ready_for_review"}
        self.r={"request_id":"q","snapshot_id":"v1","decision":"accepted","assessment_digest":fingerprint(self.a)}
        self.task={"capability":"IR","subquestion_id":"s","hypothesis_ids":["h1","h2"],"input_artifact_ids":["a"],"parameters":{},"executable":True}
    def test_review_required(self):
        self.assertEqual(decide("q","v1",self.a)["action"],"review")
        self.assertEqual(decide("q","v1",self.a,self.r)["action"],"answer")
    def test_stale_reports(self):
        self.assertEqual(decide("q","v2",self.a,self.r)["action"],"reassess")
        changed={**self.a,"new_claim":"x"}
        self.assertEqual(decide("q","v1",changed,self.r)["action"],"review")
    def test_followup_and_budget(self):
        a={**self.a,"decision":"needs_followup","follow_up_tasks":[self.task]}
        self.assertEqual(decide("q","v1",a,rounds_remaining=1)["action"],"replan")
        self.assertEqual(decide("q","v1",a)["action"],"limit_assessment")
        self.assertEqual(decide("q","v1",a,rounds_remaining=1,attempted=[followup_key(self.task)])["action"],"limit_assessment")
        self.assertEqual(decide("q","v1",a,rounds_remaining=1,previous_snapshot="v1")["action"],"limit_assessment")
    def test_revision_and_partial(self):
        r={**self.r,"decision":"revise","follow_up_tasks":[self.task]}
        self.assertEqual(decide("q","v1",self.a,r,rounds_remaining=1)["action"],"replan")
        self.assertEqual(decide("q","v1",self.a,r)["action"],"limit_assessment")
        a={**self.a,"decision":"partial_with_unknowns"}
        r={**self.r,"decision":"partial","assessment_digest":fingerprint(a)}
        self.assertEqual(decide("q","v1",a,r)["action"],"answer_partial")
        self.assertEqual(decide("q","v1",a,{**r,"decision":"unavailable"})["action"],"report_unreviewed")
    def test_snapshot_and_coverage(self):
        a={"artifact_id":"a","content_sha256":"a"*64}
        b={"artifact_id":"b","content_sha256":"b"*64}
        self.assertEqual(snapshot_id("q",[a,b]),snapshot_id("q",[b,a]))
        self.assertNotEqual(snapshot_id("q",[a]),snapshot_id("q",[a,b]))
        self.assertTrue(validate_answer_coverage(["s"],[{"subquestion_id":"s","status":"partial","limitations":"unknown"}],[]))
        for items in ([],[{"subquestion_id":"s","status":"answered","evidence_ids":["not-reviewed"]}],[{"subquestion_id":"s","status":"answered"}]):
            with self.assertRaises(ValueError): validate_answer_coverage(["s"],items,["a"])
if __name__=="__main__": unittest.main()
