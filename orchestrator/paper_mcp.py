"""Read-only stdio MCP. The host binds one case, the client selects a run/scan."""
import argparse
from typing import Any
from pathlib import Path
import tempfile

import numpy as np
from mcp.server.fastmcp import FastMCP
from integrations.qualitative import prepare, LIMITS
from integrations.paper_methods import METHODS, rank, resolve
from orchestrator.analyze import analyze, read_case, render
from orchestrator.control import snapshot_id


def server(case):
    tools = FastMCP('PPCA')
    cfg, paths, records, artifacts = read_case(case)
    snapshot = snapshot_id(cfg['request_id'], artifacts)
    scope = cfg['scope']
    origin = 'synthetic' if scope == 'synthetic' else 'measured'
    runs = {run['id']:run for run in cfg['runs']}

    def acquire(run_id, methods):
        if run_id not in runs:
            raise ValueError('unknown run')
        if read_case(case)[3] != artifacts:
            raise ValueError('inputs changed, rebind the case')
        mode, t, grid, x, refs, s, _ = prepare(paths[run_id], runs[run_id], records, origin)
        if mode not in methods:
            raise ValueError('method incompatible with acquisition')
        return t, grid, x, [r['id'] for r in refs], s

    def search(method, run_id, scan):
        t, grid, x, ids, spectra = acquire(run_id, {METHODS[method]['domain']})
        if not 0 <= scan < len(t):
            raise ValueError('scan out of range')
        scores = rank(method, grid, x[scan], spectra, ids)
        return dict(scope=scope, snapshot=snapshot, run_id=run_id, scan=scan,
                    position=float(t[scan]), provenance=METHODS[method],
                    interpretation='ranking_only', **scores)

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
        t, _, x, ids, spectra = acquire(run_id, {'TG-FTIR','TG-MS'})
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
        report = analyze(case)
        if report['snapshot'] != snapshot:
            raise ValueError('inputs changed, rebind the case')
        return dict(scope=scope, snapshot=snapshot, report=render(report),
                    candidate_index=report['candidate_index'],
                    scans={k:[e['scan'] for e in r['events']] for k,r in report['runs'].items()},
                    review=report['scientific_review'])

    return tools


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--case', type=Path)
    group.add_argument('--demo', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        if args.demo:
            from cases.synthetic import make_demo
            args.case = make_demo(Path(tmp))
        server(args.case).run(transport='stdio')
