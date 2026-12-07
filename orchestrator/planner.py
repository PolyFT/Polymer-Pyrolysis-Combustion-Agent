"""Structured-intent DAG compiler. No LLM or scientific tool execution."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "agents" / "registry.json"
MASS_SEMANTICS = {"neutral_exact", "neutral_nominal", "ion_mz", "unknown"}


def build_plan(request, registry=None):
    cfg = registry if registry is not None else json.loads(REGISTRY.read_text(encoding="utf-8"))
    roles = {r["id"]: r for r in cfg["roles"]}
    if not isinstance(request, dict) or not isinstance(request.get("request_id"), str) or not request["request_id"].strip():
        raise ValueError("request_id required")
    if not isinstance(request.get("question"), str) or not request["question"].strip():
        raise ValueError("original question required")
    branches = request.get("branches")
    if not isinstance(branches, list) or not branches:
        raise ValueError("one or more explicit intent branches required")
    nodes, branch_outputs, seen = [], [], set()
    completed_branches = {}
    def add(node_id, role, deps, context):
        if role not in roles:
            raise ValueError("unknown role: " + role)
        known = {n["node_id"] for n in nodes}
        if node_id in known or not set(deps) <= known:
            raise ValueError("duplicate node or invalid dependency: " + node_id)
        nodes.append({"node_id":node_id,"role":role,"depends_on":deps,
                      "input_types":roles[role]["inputs"],"output_types":roles[role]["outputs"],
                      "context":context,"status":"planned"})
    for branch in branches:
        bid = branch.get("branch_id")
        intent = branch.get("intent")
        if not isinstance(bid,str) or not bid or ":" in bid or bid in seen:
            raise ValueError("unique branch_id without colon required")
        seen.add(bid)
        upstream = branch.get("depends_on_branches",[])
        if not isinstance(upstream,list) or len(upstream)!=len(set(upstream)) or not set(upstream)<=set(completed_branches):
            raise ValueError("branch dependencies must refer to earlier, distinct branches")
        upstream_nodes = [node for b in upstream for node in completed_branches[b]]
        if intent not in cfg["routes"]:
            raise ValueError("unknown intent: " + str(intent))
        context = dict(branch.get("context",{}))
        if intent=="mass_peak":
            semantic = context.get("mass_semantics","unknown")
            if semantic not in MASS_SEMANTICS:
                raise ValueError("invalid mass semantics")
            context["mass_semantics"]=semantic
            context["allow_hard_neutral_mass_filter"]=semantic in {"neutral_exact","neutral_nominal"}
        context["intent"]=intent
        context["branch_id"]=bid
        # Distinct branches retain their own material, conditions, and artifacts.
        branch_nodes=[]
        for role, deps in cfg["routes"][intent]:
            node_id=bid+":"+role
            add(node_id,role,[bid+":"+d for d in deps] + (upstream_nodes if not deps else []),context)
            branch_nodes.append(node_id)
        # Pass evidence directly; no additional model call just to merge a branch.
        branch_outputs.extend(branch_nodes)
        completed_branches[bid]=branch_nodes
    global_context={"branch_ids":sorted(seen),"original_question":request["question"]}
    add("assessment","assessment",branch_outputs,global_context)
    simple = len(branches)==1 and branches[0]["intent"] in {"ir_peak","mass_peak","structure_search"}
    add("review","review",["assessment",*branch_outputs],global_context)
    nodes[-1]["execution_mode"]="checklist_or_escalate" if simple else "independent_reasoning"
    add("answer","chief",["assessment","review"],global_context)
    nodes[-1]["execution_mode"]="render_reviewed_assessment"
    nodes[-1]["execution_guard"]="Require assessment and review; follow-up or revision returns control to chief before final answer."
    return {"version":cfg["version"],"request_id":request["request_id"],
            "question":request["question"],"request":request,"nodes":nodes,
            "status":"planned_only","execution_performed":False,
            "stop_conditions":["evidence_sufficient","budget_exhausted","critical_inputs_missing"],
            "note":"Plan only: chief intent interpretation, assessment, review, follow-up control and role execution require runtime adapters."}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("request",type=Path)
    args=parser.parse_args()
    print(json.dumps(build_plan(json.loads(args.request.read_text(encoding="utf-8"))),
                     ensure_ascii=False,indent=2))
