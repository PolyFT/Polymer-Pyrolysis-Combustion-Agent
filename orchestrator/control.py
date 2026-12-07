"""V2.2 deterministic control gates; not a scientific reasoning engine."""
import hashlib
import json


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def snapshot_id(request_id, artifacts):
    """Artifacts are immutable descriptors with id and verified content digest."""
    if not isinstance(request_id, str) or not request_id:
        raise ValueError("request_id required")
    rows = []
    seen = set()
    for item in artifacts:
        aid, digest = item["artifact_id"], item["content_sha256"]
        if not isinstance(aid, str) or not aid or aid in seen:
            raise ValueError("unique artifact_id required")
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid content digest")
        seen.add(aid)
        rows.append([aid, digest])
    return fingerprint({"request_id":request_id,"artifacts":sorted(rows)})


def followup_key(task):
    """Exclude arbitrary display IDs and prose; identity is the scientific request."""
    fields = ("capability","subquestion_id","hypothesis_ids","input_artifact_ids","parameters")
    payload = {k:task[k] for k in fields}
    for k in ("hypothesis_ids","input_artifact_ids"):
        payload[k] = sorted(set(payload[k]))
    return fingerprint(payload)


def decide(request_id, snapshot, assessment, review=None, *,
           rounds_remaining=0, attempted=(), previous_snapshot=None):
    """Return next action; callers enforce execution and resource budgets separately."""
    if type(rounds_remaining) is not int or rounds_remaining < 0:
        raise ValueError("nonnegative integer round budget required")
    def bound(report):
        return report.get("request_id")==request_id and report.get("snapshot_id")==snapshot
    if not bound(assessment):
        return {"action":"reassess","reason":"stale_or_wrong_assessment"}
    state = assessment.get("decision")
    if state not in {"ready_for_review","needs_followup","partial_with_unknowns"}:
        raise ValueError("unknown assessment decision")
    if review is not None and (not bound(review) or review.get("assessment_digest")!=fingerprint(assessment)):
        return {"action":"review","reason":"stale_or_wrong_review"}
    if review is not None and review.get("decision") not in {"accepted","partial","revise","unavailable"}:
        raise ValueError("unknown review decision")
    revision = review is not None and review["decision"]=="revise"
    needs = state=="needs_followup" or revision
    if needs:
        raw = review.get("follow_up_tasks",[]) if revision else assessment.get("follow_up_tasks",[])
        fresh, seen = [], set(attempted)
        for task in raw:
            key=followup_key(task)
            if task.get("executable") is True and key not in seen:
                fresh.append(task)
                seen.add(key)
        if rounds_remaining and fresh and previous_snapshot!=snapshot:
            return {"action":"replan","tasks":fresh}
        # A stopped loop requires explicit limited reassessment/review, not silent release.
        if state!="partial_with_unknowns" or revision:
            return {"action":"limit_assessment","reason":"budget_or_no_new_executable_evidence"}
    if review is None:
        return {"action":"review","reason":"independent_review_required"}
    if review["decision"]=="unavailable":
        return {"action":"report_unreviewed","reason":"review_unavailable"}
    if review["decision"]=="accepted" and state=="ready_for_review":
        return {"action":"answer"}
    return {"action":"answer_partial"}


def validate_answer_coverage(subquestion_ids, items, allowed_evidence_ids):
    """Structural validation only; independent scientific review remains necessary."""
    required=set(subquestion_ids)
    if len(required)!=len(subquestion_ids) or not required:
        raise ValueError("unique subquestions required")
    seen=set()
    for item in items:
        sid=item["subquestion_id"]
        if sid not in required or sid in seen:
            raise ValueError("unexpected or duplicate subquestion")
        seen.add(sid)
        status=item["status"]
        refs=item.get("evidence_ids",[])
        if status not in {"answered","partial","unresolved"}:
            raise ValueError("unknown answer status")
        if not set(refs)<=set(allowed_evidence_ids):
            raise ValueError("unreviewed evidence reference")
        if status=="answered" and not refs:
            raise ValueError("answered question needs evidence")
        if status!="answered" and not item.get("limitations"):
            raise ValueError("partial or unresolved question needs limitations")
    if seen!=required:
        raise ValueError("missing subquestion coverage")
    return True
