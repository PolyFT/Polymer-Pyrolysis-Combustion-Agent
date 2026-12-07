import unittest
from orchestrator.planner import build_plan

def plan(*branches):
    return build_plan({"request_id":"test","question":"test case","branches":list(branches)})

def branch(intent, bid="a", **context):
    return {"branch_id":bid,"intent":intent,"context":context}

class PlannerTest(unittest.TestCase):
    def test_ir_peak_lightweight(self):
        p=plan(branch("ir_peak",wavenumber_cm1=2200))
        self.assertEqual([n["role"] for n in p["nodes"]],["ir","assessment","review","chief"])
        self.assertEqual(p["nodes"][-2]["execution_mode"],"checklist_or_escalate")
        self.assertEqual(p["nodes"][-1]["execution_mode"],"render_reviewed_assessment")
        self.assertFalse(p["execution_performed"])
    def test_mass_semantics(self):
        for mode, expected in [("ion_mz",False),("unknown",False),("neutral_nominal",True),("neutral_exact",True)]:
            p=plan(branch("mass_peak",mass_semantics=mode,value=80))
            self.assertEqual(p["nodes"][0]["context"]["allow_hard_neutral_mass_filter"],expected)
    def test_pyrolysis_without_spectra(self):
        p=plan(branch("pyrolysis_products",material="DOPO"))
        self.assertIn("pyrolysis",[n["role"] for n in p["nodes"]])
        self.assertNotIn("ms",[n["role"] for n in p["nodes"]])
        self.assertNotIn("ir",[n["role"] for n in p["nodes"]])
    def test_ablation_decomposition(self):
        p=plan(branch("ablation"))
        n={x["node_id"]:x for x in p["nodes"]}
        self.assertIn("a:condensed",n["a:ablation"]["depends_on"])
        self.assertIn("a:combustion",n["a:ablation"]["depends_on"])
    def test_multimodal_parallel_and_independent_branches(self):
        p=plan(branch("multimodal_spectra","a"),branch("pyrolysis_products","b",material="DOPO"))
        n={x["node_id"]:x for x in p["nodes"]}
        self.assertEqual(n["a:ir"]["depends_on"],[])
        self.assertEqual(n["a:ms"]["depends_on"],[])
        self.assertEqual(n["assessment"]["depends_on"],["a:ir","a:ms","a:literature","a:structure","b:structure","b:literature","b:pyrolysis"])
        self.assertEqual(n["review"]["depends_on"],["assessment",*n["assessment"]["depends_on"]])
        self.assertEqual(n["review"]["execution_mode"],"independent_reasoning")
        self.assertEqual(n["answer"]["depends_on"],["assessment","review"])
        self.assertEqual(n["answer"]["context"]["original_question"],p["question"])
        self.assertEqual(n["b:structure"]["context"]["material"],"DOPO")
    def test_cross_branch_evidence_flow(self):
        second=branch("flame_retardant_mechanism","b")
        second["depends_on_branches"]=["a"]
        p=plan(branch("multimodal_spectra","a"),second)
        n={x["node_id"]:x for x in p["nodes"]}
        self.assertEqual(n["b:structure"]["depends_on"],["a:ir","a:ms","a:literature","a:structure"])
        with self.assertRaises(ValueError): plan(second,branch("multimodal_spectra","a"))

    def test_invalid(self):
        for branches in [(branch("unrecognized"),),(branch("ir_peak"),branch("mass_peak")),(branch("mass_peak",mass_semantics="bad"),)]:
            with self.assertRaises(ValueError): plan(*branches)
    def test_all_routes_topological(self):
        from orchestrator.planner import REGISTRY
        import json
        for intent in json.loads(REGISTRY.read_text(encoding="utf-8"))["routes"]:
            p=plan(branch(intent))
            known=set()
            for n in p["nodes"]:
                self.assertTrue(set(n["depends_on"])<=known)
                known.add(n["node_id"])
            self.assertEqual(p["nodes"][-1]["role"],"chief")
            self.assertEqual(p["nodes"][-2]["role"],"review")
            self.assertEqual(p["nodes"][-3]["role"],"assessment")
            self.assertNotIn("fusion",[n["role"] for n in p["nodes"]])

if __name__=="__main__": unittest.main()
