"""Bounded follow-up with a deterministic default and optional local model decision."""
import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from integrations.acquisition import digest
from integrations.catalog import compare_index, peak_indices
from integrations.qualitative import prepare, gc_apices
from orchestrator.analyze import analyze, read_case, write_report
from orchestrator.report_output import publish_directory

WEIGHT_SHA256 = '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db'
ACTIONS = {'A':'expand_catalog', 'B':'gc_ion_apices', 'C':'stop_unknown'}


def allowed_choices(facts):
    allowed = ['C']
    if facts['new_compatible_references'] > 0:
        allowed.append('A')
    if facts['possible_gc_coelution'] > 0:
        allowed.append('B')
    return allowed


def qwen(model):
    if digest(model) != WEIGHT_SHA256:
        raise ValueError('unverified weights')
    from llama_cpp import Llama, LlamaGrammar
    llm = Llama(model_path=str(model), n_ctx=1024, n_threads=2, verbose=False)

    def choose(facts):
        allowed = allowed_choices(facts)
        descriptions = {'A': 'Search a larger compatible library for unmatched peaks.',
                        'B': 'Inspect ion apices for suspected GC coelution.',
                        'C': 'Stop if evidence is insufficient.'}
        options = ' '.join(f'{c}: {descriptions[c]}' for c in allowed)
        prompt = ('<|im_start|>system\nYou select ONE currently available next analysis action. '
                  'Reply with one letter only. ' + options + '<|im_end|>\n'
                  '<|im_start|>user\n' + json.dumps(facts, sort_keys=True) +
                  '\nWhich action addresses this evidence gap?<|im_end|>\n<|im_start|>assistant\n')
        grammar = 'root ::= ' + ' | '.join(json.dumps(c) for c in allowed)
        result = llm(prompt, max_tokens=1, temperature=0, repeat_penalty=1,
                     grammar=LlamaGrammar.from_string(grammar, verbose=False))
        return result['choices'][0]['text'].strip()
    return choose


def baseline_choice(facts):
    """Deterministic comparator; no model, network, or candidate identities."""
    if facts['unmatched_peaks'] > 0 and facts['new_compatible_references'] > 0:
        return 'A'
    if facts['possible_gc_coelution'] > 0:
        return 'B'
    return 'C'


def followup(case, catalog, expanded=None, choose=None, *, budget=1, gc_available=True):
    if type(budget) is not int or not 1 <= budget <= 8:
        raise ValueError('follow-up budget must be an integer from 1 to 8')
    first = analyze(case, catalog)
    cfg, paths, rows, artifacts = read_case(case, catalog)
    if artifacts != first['artifacts']:
        raise ValueError('inputs changed')
    origin = 'synthetic' if cfg['scope']=='synthetic' else 'measured'
    extra = []
    if expanded:
        _, _, larger, bound = read_case(case, expanded)
        index = {(r['kind'],r['id']):r for r in larger}
        if any(index.get((r['kind'],r['id'])) != r for r in rows):
            raise ValueError('expansion must preserve all original records')
        keys = {(r['kind'],r['id']) for r in rows}
        extra = [r for k,r in index.items() if k not in keys]
    final, active_catalog, active_artifacts = first, catalog, artifacts
    calls, rounds, diagnostics = 0, [], {}
    reviewed = set()
    while calls < budget:
        facts = dict(unmatched_peaks=0, possible_gc_coelution=0, new_compatible_references=0)
        review_ids, compatible_ids = [], set()
        for rid, run in final['runs'].items():
            unresolved = [e for e in run['events'] if e['status']=='unresolved']
            gaps = [e for e in unresolved if len(e['observed']) >= 2 and
                    set(e['flags']).intersection({'no_overlap','no_compatible_reference','large_residual'})]
            conflicts = [e for e in unresolved if 'retention_conflict' in e['flags'] and e not in gaps]
            if (gaps or conflicts) and extra:
                meta = run['metadata']
                compatible = prepare(paths[rid],meta,extra,origin)[4]
                if compatible and gaps:
                    compatible_ids.update((r['kind'],r['id']) for r in compatible)
                    facts['unmatched_peaks'] += len(gaps)
                if compatible and conflicts:
                    obs = peak_indices(meta, run['events'])
                    for event in conflicts:
                        possible = [r for r in compatible if compare_index(
                            obs[event['scan']], meta['chromatography'], r)['status']=='within_tolerance']
                        if possible:
                            compatible_ids.update((r['kind'],r['id']) for r in possible)
                            facts['unmatched_peaks'] += 1
            if run['method']=='Py-GC/MS' and rid not in reviewed:
                mixed = [e for e in unresolved if 'low_similarity_or_coelution' in e['flags']]
                if mixed:
                    facts['possible_gc_coelution'] += len(mixed)
                    review_ids.append(rid)
        facts['new_compatible_references'] = len(compatible_ids)
        if budget > 1:
            facts['remaining_tool_calls'] = budget - calls
            facts['completed_gc_reviews'] = len(reviewed)
        unavailable = []
        if review_ids and not gc_available:
            unavailable = list(review_ids)
            facts['possible_gc_coelution'] = 0
            review_ids.clear()
        allowed = allowed_choices(facts)
        step = dict(before=final['snapshot'], facts=facts, permitted=[ACTIONS[c] for c in allowed],
                    action=ACTIONS['C'], invoked=len(allowed)>1, budget=budget,
                    decision_policy='deterministic' if choose is None else 'injected', tool_calls=0)
        if unavailable:
            step['unavailable_gc_reviews'] = unavailable
        if step['invoked']:
            answer = (baseline_choice if choose is None else choose)(facts.copy())
            step['proposal'] = ACTIONS.get(answer, 'invalid') if isinstance(answer,str) else 'invalid'
            if answer in allowed:
                step['action'] = ACTIONS[answer]
            else:
                step['blocked'] = True
        if read_case(case,active_catalog)[3] != active_artifacts:
            raise ValueError('inputs changed during decision')
        if step['action']=='expand_catalog':
            previous = final
            final = analyze(case, expanded)
            if final['artifacts'] != bound or any(a not in bound for a in artifacts
                    if a['artifact_id'] not in ('references','catalog')):
                raise ValueError('sample or expansion changed')
            step['added_candidates'] = sorted(set(final['candidate_index'])-set(previous['candidate_index']))
            step['lost_candidates'] = sorted(set(previous['candidate_index'])-set(final['candidate_index']))
            active_catalog, active_artifacts, rows, extra = expanded, bound, larger, []
            step['tool_calls'] = 1
        elif step['action']=='gc_ion_apices':
            rid = review_ids[0]
            step['deferred_review_ids'] = review_ids[1:]
            result = gc_apices(paths[rid],final['runs'][rid]['metadata'],rows,origin,final['elements'])
            if read_case(case,active_catalog)[3] != active_artifacts:
                raise ValueError('inputs changed during review')
            reviewed.add(rid)
            diagnostics[rid] = result
            step['diagnostics'] = {rid:result}
            step['tool_calls'] = 1
        calls += step['tool_calls']
        if calls >= budget:
            step['stop_reason'] = 'budget_exhausted'
        elif step.get('blocked'):
            step['stop_reason'] = 'invalid_or_disallowed_choice'
        elif not step['invoked']:
            step['stop_reason'] = 'no_permitted_followup'
        elif step['action']=='stop_unknown':
            step['stop_reason'] = 'policy_stop'
        step['after'] = final['snapshot']
        rounds.append(step)
        if 'stop_reason' in step:
            break
    if budget == 1:
        return first, final, rounds[0]
    trace = dict(before=first['snapshot'], after=final['snapshot'], budget=budget,
                 tool_calls=calls, invoked=any(s['invoked'] for s in rounds),
                 decision_policy=rounds[0]['decision_policy'], action=rounds[-1]['action'],
                 stop_reason=rounds[-1]['stop_reason'], rounds=rounds,
                 diagnostics=diagnostics, added_candidates=sorted(set(final['candidate_index'])-set(first['candidate_index'])),
                 lost_candidates=sorted(set(first['candidate_index'])-set(final['candidate_index'])))
    return first, final, trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument('--demo',action='store_true')
    src.add_argument('--case',type=Path)
    parser.add_argument('--catalog',type=Path)
    parser.add_argument('--expanded',type=Path)
    parser.add_argument('--model',type=Path,help='optional verified Qwen weights; default is deterministic')
    parser.add_argument('--budget',type=int,choices=range(1,9),default=1,
                        help='maximum supplementary tool calls (default: 1)')
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    if (args.demo and (args.catalog or args.expanded)) or (args.case and not args.catalog):
        parser.error('provide either --demo or --case with --catalog')
    with TemporaryDirectory() as tmp:
        if args.demo:
            from cases.synthetic import catalog_demo
            args.case, args.expanded = catalog_demo(Path(tmp))
            data = json.loads(args.expanded.read_text())
            data['records'] = [r for r in data['records'] if r['id']!='A']
            args.catalog = Path(tmp)/'short.json'
            args.catalog.write_text(json.dumps(data))
        chooser = None
        def decide(facts):
            nonlocal chooser
            if chooser is None:
                chooser = qwen(args.model)
            return chooser(facts)
        first, final, trace = followup(args.case,args.catalog,args.expanded,
                                       decide if args.model else None,budget=args.budget)
        if args.model:
            trace['decision_policy'] = 'qwen'
            if trace['invoked']:
                trace.update(model='Qwen2.5-0.5B-Instruct-Q4_K_M',sha256=WEIGHT_SHA256)
        if args.demo:
            if (trace.get('added_candidates') != ['A']
                    or any(run['events'][-1]['status'] != 'unresolved' for run in final['runs'].values())):
                raise RuntimeError('synthetic demo expectations not met; no report published')

        def build(stage):
            stage.mkdir()
            write_report(first, stage/'initial')
            write_report(final, stage/'final')
            (stage/'decision.json').write_text(json.dumps(trace,indent=2,allow_nan=False))
            if args.demo:
                # Preserve only generated fixture inputs for byte-for-byte replay.
                shutil.copytree(tmp, stage/'inputs')
        publish_directory(args.out, build)
        print(json.dumps({k:v for k,v in trace.items() if k!='diagnostics'}))


if __name__ == '__main__':
    main()
