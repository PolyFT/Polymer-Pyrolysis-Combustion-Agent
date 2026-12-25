"""Bounded follow-up with a deterministic default and optional local model decision."""
import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from integrations.acquisition import digest
from integrations.qualitative import prepare, gc_apices
from orchestrator.analyze import analyze, read_case, write_report
from orchestrator.report_output import publish_directory

WEIGHT_SHA256 = '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db'
ACTIONS = {'A':'expand_catalog', 'B':'gc_ion_apices', 'C':'stop_unknown'}


def qwen(model):
    if digest(model) != WEIGHT_SHA256:
        raise ValueError('unverified weights')
    from llama_cpp import Llama, LlamaGrammar
    llm = Llama(model_path=str(model), n_ctx=1024, n_threads=2, verbose=False)

    def choose(facts):
        prompt = ('<|im_start|>system\nYou select ONE next analysis tool. Reply with one letter only. '
                  'A: Search a larger compatible library for unmatched peaks. '
                  'B: Inspect ion apices for suspected GC coelution. '
                  'C: Stop if evidence is insufficient and neither tool helps.<|im_end|>\n'
                  '<|im_start|>user\n' + json.dumps(facts, sort_keys=True) +
                  '\nWhich tool addresses this evidence gap?<|im_end|>\n<|im_start|>assistant\n')
        result = llm(prompt, max_tokens=1, temperature=0, repeat_penalty=1,
                     grammar=LlamaGrammar.from_string('root ::= "A" | "B" | "C"', verbose=False))
        return result['choices'][0]['text'].strip()
    return choose


def baseline_choice(facts):
    """Deterministic comparator; no model, network, or candidate identities."""
    if facts['unmatched_peaks'] > 0 and facts['new_compatible_references'] > 0:
        return 'A'
    if facts['possible_gc_coelution'] > 0:
        return 'B'
    return 'C'


def followup(case, catalog, expanded=None, choose=None):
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
    facts = dict(unmatched_peaks=0, possible_gc_coelution=0, new_compatible_references=0)
    review_ids = []
    compatible_ids = set()
    for rid, run in first['runs'].items():
        unresolved = [e for e in run['events'] if e['status']=='unresolved']
        gaps = [e for e in unresolved if len(e['observed']) >= 2 and
                set(e['flags']).intersection({'no_overlap','no_compatible_reference','large_residual'})]
        if gaps and extra:
            compatible = prepare(paths[rid],run['metadata'],extra,origin)[4]
            if compatible:
                compatible_ids.update((r['kind'],r['id']) for r in compatible)
                facts['unmatched_peaks'] += len(gaps)
        if run['method']=='Py-GC/MS':
            mixed = [e for e in unresolved if 'low_similarity_or_coelution' in e['flags']]
            if mixed:
                facts['possible_gc_coelution'] += len(mixed)
                review_ids.append(rid)
    facts['new_compatible_references'] = len(compatible_ids)
    allowed = ['C']
    if facts['new_compatible_references']:
        allowed.append('A')
    if review_ids:
        allowed.append('B')
    trace = dict(before=first['snapshot'], facts=facts, permitted=[ACTIONS[c] for c in allowed],
                 action=ACTIONS['C'], invoked=len(allowed)>1, budget=1,
                 decision_policy='deterministic' if choose is None else 'injected',
                 tool_calls=0)
    if trace['invoked']:
        answer = (baseline_choice if choose is None else choose)(facts.copy())
        trace['proposal'] = ACTIONS.get(answer, 'invalid') if isinstance(answer,str) else 'invalid'
        if answer in allowed:
            trace['action'] = ACTIONS[answer]
        else:
            trace['blocked'] = True
    if read_case(case,catalog)[3] != artifacts:
        raise ValueError('inputs changed during decision')
    final = first
    if trace['action']=='expand_catalog':
        final = analyze(case, expanded)
        if final['artifacts'] != bound or any(a not in bound for a in artifacts
                if a['artifact_id'] not in ('references','catalog')):
            raise ValueError('sample or expansion changed')
        trace['added_candidates'] = sorted(set(final['candidate_index'])-set(first['candidate_index']))
        trace['lost_candidates'] = sorted(set(first['candidate_index'])-set(final['candidate_index']))
    elif trace['action']=='gc_ion_apices':
        # A decision can target several runs, but the budget is for actual
        # supplementary invocations, not the number of policy decisions.
        selected = review_ids[:trace['budget']]
        trace['deferred_review_ids'] = review_ids[len(selected):]
        trace['diagnostics'] = {rid:gc_apices(paths[rid],first['runs'][rid]['metadata'],
                                              rows,origin,first['elements']) for rid in selected}
        if read_case(case,catalog)[3] != artifacts:
            raise ValueError('inputs changed during review')
    if trace['action']=='gc_ion_apices':
        trace['tool_calls'] = len(trace['diagnostics'])
    elif trace['action']=='expand_catalog':
        trace['tool_calls'] = 1
    if trace['tool_calls'] >= trace['budget']:
        trace['stop_reason'] = 'budget_exhausted'
    elif trace.get('blocked'):
        trace['stop_reason'] = 'invalid_or_disallowed_choice'
    elif not trace['invoked']:
        trace['stop_reason'] = 'no_permitted_followup'
    else:
        trace['stop_reason'] = 'policy_stop'
    trace['after'] = final['snapshot']
    return first, final, trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument('--demo',action='store_true')
    src.add_argument('--case',type=Path)
    parser.add_argument('--catalog',type=Path)
    parser.add_argument('--expanded',type=Path)
    parser.add_argument('--model',type=Path,help='optional verified Qwen weights; default is deterministic')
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
        first, final, trace = followup(args.case,args.catalog,args.expanded,
                                       (lambda facts:qwen(args.model)(facts)) if args.model else None)
        if args.model:
            trace['decision_policy'] = 'qwen'
            if trace['invoked']:
                trace.update(model='Qwen2.5-0.5B-Instruct-Q4_K_M',sha256=WEIGHT_SHA256)
        if args.demo:
            if (trace['action'] != 'expand_catalog' or trace.get('added_candidates') != ['A']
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
