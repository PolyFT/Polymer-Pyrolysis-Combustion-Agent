"""Compare fixed-priority and injected decisions on generated synthetic cases only."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory


def summarize(initial, final, trace, budget):
    if any(r['scope'] != 'synthetic' or r['accuracy'] is not None for r in (initial, final)):
        raise ValueError('comparison accepts synthetic reports only')
    steps = trace['rounds']
    calls = sum(s['tool_calls'] for s in steps)
    if not steps or calls != trace['tool_calls'] or not 0 <= calls <= budget:
        raise ValueError('inconsistent tool-call accounting')
    if trace['before'] != initial['snapshot'] or trace['after'] != final['snapshot']:
        raise ValueError('trace snapshot mismatch')
    if any(s['action'] not in s['permitted'] for s in steps):
        raise ValueError('unpermitted action executed')
    return dict(tool_calls=calls, decisions=sum(bool(s['invoked']) for s in steps),
                actions=[s['action'] for s in steps],
                blocked_proposals=sum(bool(s.get('blocked')) for s in steps),
                stop_reason=trace['stop_reason'], final_snapshot=final['snapshot'],
                unresolved_events={rid:sum(e['status']=='unresolved' for e in run['events'])
                                   for rid,run in final['runs'].items()},
                fixture_unknowns_retained=all(run['events'][-1]['status']=='unresolved'
                                             for run in final['runs'].values()))


def compare_demo(choose, budget=3, *, coelution=False):
    if type(budget) is not int or not 2 <= budget <= 8:
        raise ValueError('comparison budget must be an integer from 2 to 8')
    from cases.synthetic import catalog_demo
    from orchestrator.followup import followup
    with TemporaryDirectory() as tmp:
        case, full = catalog_demo(Path(tmp), coelution=coelution)
        data = json.loads(full.read_text())
        data['records'] = [r for r in data['records'] if r['id'] != 'A']
        small = Path(tmp)/'short.json'
        small.write_text(json.dumps(data))
        a, b, fixed = followup(case, small, full, budget=budget)
        c, d, injected = followup(case, small, full, choose, budget=budget)
        if a != c:
            raise ValueError('policies did not receive identical initial evidence')
        left, right = summarize(a,b,fixed,budget), summarize(c,d,injected,budget)
        if not left['fixture_unknowns_retained'] or not right['fixture_unknowns_retained']:
            raise ValueError('known synthetic unknown was not retained')
        if coelution and (left['decisions'] < 2 or
                          left['actions'][:2] != ['expand_catalog', 'gc_ion_apices']):
            raise ValueError('multiround fixture does not exercise the fixed-policy path')
        return dict(validation='synthetic_control_only', scientific_accuracy=None,
                    fixture='coelution' if coelution else 'original',
                    multiple_policy_invocations=right['decisions'] >= 2,
                    budget=budget, initial_snapshot=a['snapshot'],
                    fixed_priority=left, injected_policy=right,
                    same_final_snapshot=left['final_snapshot']==right['final_snapshot'],
                    tool_call_delta=right['tool_calls']-left['tool_calls'],
                    fixed_trace=fixed, injected_trace=injected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--budget', type=int, choices=range(2,9), default=3)
    parser.add_argument('--coelution', action='store_true', help='exercise a second evidence gap')
    args = parser.parse_args()
    from orchestrator.followup import qwen, WEIGHT_SHA256
    result = compare_demo(qwen(args.model), args.budget, coelution=args.coelution)
    result['injected_model'] = 'Qwen2.5-0.5B-Instruct-Q4_K_M'
    result['model_sha256'] = WEIGHT_SHA256
    print(json.dumps(result, allow_nan=False))


if __name__ == '__main__':
    main()
