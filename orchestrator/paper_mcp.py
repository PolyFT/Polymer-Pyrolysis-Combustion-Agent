"""Read-only stdio MCP. The host binds one case, the client selects a run/scan."""
import argparse
from typing import Any
from pathlib import Path
import tempfile

import numpy as np
from mcp.server.fastmcp import FastMCP
from integrations.qualitative import prepare, LIMITS, screen, gc_apices
from integrations.catalog import candidate_evidence, lookup, retention, metadata
from integrations.paper_methods import METHODS, rank, resolve
from orchestrator.analyze import analyze, read_case, render
from orchestrator.control import snapshot_id


def server(case, catalog=None, deepcpr=None):
    tools = FastMCP('PPCA')
    cfg, paths, records, artifacts = read_case(case, catalog)
    snapshot = snapshot_id(cfg['request_id'], artifacts)
    scope = cfg['scope']
    origin = 'synthetic' if scope == 'synthetic' else 'measured'
    runs = {run['id']:run for run in cfg['runs']}

    def check_snapshot():
        if read_case(case, catalog)[3] != artifacts:
            raise ValueError('inputs changed, rebind the case')

    def acquire(run_id, methods):
        if run_id not in runs:
            raise ValueError('unknown run')
        check_snapshot()
        mode, t, grid, x, refs, s, _ = prepare(paths[run_id], runs[run_id], records, origin)
        if mode not in methods:
            raise ValueError('method incompatible with acquisition')
        return mode, t, grid, x, [r['id'] for r in refs], s

    def search(method, run_id, scan):
        _, t, grid, x, ids, spectra = acquire(run_id, {METHODS[method]['domain']})
        if not 0 <= scan < len(t):
            raise ValueError('scan out of range')
        scores = rank(method, grid, x[scan], spectra, ids)
        return dict(scope=scope, snapshot=snapshot, run_id=run_id, scan=scan,
                    position=float(t[scan]), provenance=METHODS[method],
                    interpretation='ranking_only', **scores)

    @tools.tool()
    def lookup_compounds(field: str, value: str) -> dict[str, Any]:
        """Exact id/name/formula/inchikey/cid/record_id/smiles lookup. Return all isomers."""
        check_snapshot()
        return dict(scope=scope, snapshot=snapshot, records=lookup(records,field,value),
                    interpretation='reference_metadata_only')

    @tools.tool()
    def get_retention_index(candidate_id: str, column: str | None = None,
                            temp_c: float | None = None, index_type: str | None = None) -> dict[str, Any]:
        """Look up reported indices. Never infer them from raw retention times."""
        check_snapshot()
        return dict(scope=scope, snapshot=snapshot,
                    records=retention(records,candidate_id,column,temp_c,index_type),
                    interpretation='reference_metadata_only')

    @tools.tool()
    def search_references(run_id: str, scan: int) -> dict[str, Any]:
        """Search the bound EI or gas IR collection with the run's own conditions."""
        mode, t, grid, x, ids, spectra = acquire(run_id, {'Py-GC/MS','TG-MS','TG-FTIR'})
        if not 0 <= scan < len(t):
            raise ValueError('scan out of range')
        kind = 'IR' if mode=='TG-FTIR' else 'MS'
        index = {r['id']:r for r in records if r['kind']==kind}
        event = screen(x[scan],grid,[index[i] for i in ids],spectra,mode,
                       runs[run_id],cfg.get('elements',[]))
        relevant = {x['id'] for x in event['matches'] + event['candidates']}
        relevant.update(h['id'] for h in event.get('paper_search',{}).get('hits',[]))
        linked = {c['id']:candidate_evidence(records, mode, runs[run_id], c['id'])
                  for c in event['candidates'] if event['status']=='candidate'}
        return dict(scope=scope,snapshot=snapshot,method=mode,run_id=run_id,scan=scan,
                    candidate_evidence=linked,
                    compatible_count=len(ids), evidence=event,
                    references=[metadata(index[i]) for i in sorted(relevant)])

    @tools.tool()
    def gc_ion_apices(run_id: str) -> dict[str, Any]:
        """Review GC ion maxima and query their spectra. Do not override original calls."""
        check_snapshot()
        if run_id not in runs:
            raise ValueError('unknown run')
        return dict(scope=scope, snapshot=snapshot, run_id=run_id,
                    **gc_apices(paths[run_id], runs[run_id], records, origin, cfg.get('elements', [])))

    @tools.tool()
    def ei_weighted(run_id: str, scan: int) -> dict[str, Any]:
        """Rank compatible nominal EI MS1 references for one GC scan (zero-based)."""
        return search('ei_weighted', run_id, scan)

    @tools.tool()
    def ftir_correlation(run_id: str, scan: int) -> dict[str, Any]:
        """Rank gas absorbance spectra by Pearson r. Not an identification of a mixture."""
        return search('ftir_correlation', run_id, scan)

    @tools.tool()
    def tg_nnls(run_id: str, candidate_ids: list[str]) -> dict[str, Any]:
        """Fit selected compatible fixed TG references. Return residual and diagnostic maxima."""
        _, t, _, x, ids, spectra = acquire(run_id, {'TG-FTIR','TG-MS'})
        if (not 0 < len(candidate_ids) <= LIMITS['max_active']
                or not set(candidate_ids) <= set(ids) or not np.any(x)):
            raise ValueError('check signal and compatible candidate IDs')
        basis = spectra[[ids.index(cid) for cid in candidate_ids]]
        if np.any(np.triu(basis @ basis.T, 1) >= LIMITS['near_parallel']):
            raise ValueError('indistinguishable profiles')
        fit = resolve(x, basis, candidate_ids)
        peaks = {k:float(t[np.argmax(v)]) if max(v) > 0 else None
                 for k,v in fit.pop('profiles').items()}
        fit.pop('residual_by_scan')
        source = METHODS['tg_nnls'] if fit['backend'].startswith('pymcr.') else {'implementation':fit['backend']}
        return dict(scope=scope, snapshot=snapshot, run_id=run_id, peak_c=peaks,
                    provenance=source, interpretation='fit_only', **fit)

    @tools.tool()
    def screen_case() -> dict[str, Any]:
        """Screen the bound sample. Return candidate evidence, scan IDs and unknowns."""
        report = analyze(case, catalog)
        if report['snapshot'] != snapshot:
            raise ValueError('inputs changed, rebind the case')
        return dict(scope=scope, snapshot=snapshot, report=render(report),
                    candidate_index=report['candidate_index'], evidence=report['evidence'],
                    fits={k:{field:r['series_fit'][field] for field in
                             ('backend','candidate_ids','relative_residual')}
                          for k,r in report['runs'].items() if r['series_fit']},
                    scans={k:[e['scan'] for e in r['events']] for k,r in report['runs'].items()},
                    review=report['scientific_review'])

    if deepcpr is not None:
        @tools.tool()
        def gc_resolve_segment(run_id: str, start: int, stop: int) -> dict[str, Any]:
            """DeepCPR profile diagnostics and EI re-screening on GC scans [start,stop)."""
            from integrations.deepcpr import segment
            check_snapshot()
            if run_id not in runs:
                raise ValueError('unknown run')
            result = segment(paths[run_id],runs[run_id],records,origin,cfg.get('elements',[]),
                             deepcpr,start,stop)
            check_snapshot()
            return dict(scope=scope,snapshot=snapshot,run_id=run_id,**result)

    return tools


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--case', type=Path)
    group.add_argument('--demo', action='store_true')
    parser.add_argument('--catalog',type=Path)
    parser.add_argument('--deepcpr', type=Path)
    args = parser.parse_args()
    if args.demo and args.catalog:
        parser.error('demo supplies its own synthetic catalog')
    with tempfile.TemporaryDirectory() as tmp:
        if args.demo:
            from cases.synthetic import catalog_demo
            args.case, args.catalog = catalog_demo(Path(tmp))
        server(args.case, args.catalog, args.deepcpr).run(transport='stdio')
