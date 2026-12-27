"""Leave one acquisition out of a measured EI reference set. Negative control only."""
import json
import sys
from pathlib import Path

import numpy as np

from integrations.catalog import read_catalog, retention, review_indices
from integrations.acquisition import project
from integrations.qualitative import compatible, screen


def challenge(rows, *, ri_limits=()):
    if len(rows) < 2:
        raise ValueError('At least two distinct measured identities required')
    for key in ('id', 'cid', 'inchikey', 'sha256'):
        if not all(r.get(key) for r in rows) or len({r[key] for r in rows}) != len(rows):
            raise ValueError('Missing or repeated ' + key)
    if not all(r.get('acquisition') for r in rows):
        raise ValueError('Missing acquisition group')
    if any(r['kind'] != 'MS' or r['origin'] != 'measured' for r in rows):
        raise ValueError('Measured EI only')
    grid = np.unique(np.floor(np.array([m for row in rows for m, _ in row['profile']]) + .5))
    wrong, unknown = [], []
    for query in rows:
        library = [r for r in rows if r['acquisition'] != query['acquisition']]
        refs, spectra, _ = compatible('Py-GC/MS', query, library, grid, 'measured')
        if not refs or len(refs) != len(library):
            raise ValueError('Expected a common condition and grid')
        result = screen(project(query, grid), grid, refs, spectra, 'Py-GC/MS', query, [])
        if result['status'] == 'candidate':
            hit = result['candidates'][0]
            ri = query.get('ri') or {}
            pair = retention(refs, hit['id'], ri.get('column'), ri.get('temperature_c'), ri.get('type'))
            delta = None
            if pair and pair[0]['conditions_match']:
                delta = abs(ri['index'] - pair[0]['ri']['index'])
            checks = {}
            if ri_limits and ri:
                for limit in ri_limits:
                    config = dict(column=ri.get('column'), temperature_c=ri.get('temperature_c'),
                                  index_type=ri.get('type'), tolerance=limit,
                                  tolerance_source='sensitivity analysis only',
                                  observations=[dict(scan=0, index=ri['index'], source=query['record_id'])])
                    # One measured spectrum per query. Scan 0 is the sole observation.
                    event = dict(result, scan=0, flags=result['flags'].copy())
                    review_indices([event], dict(chromatography=config), refs)
                    checks[str(limit)] = event['ri_check']['status']
            wrong.append(dict(query=query['name'], hit=hit['name'], cosine=hit['cosine'],
                              same_formula=bool(hit['formula'] and query.get('formula') == hit['formula']),
                              absolute_ri_difference=delta, **({'checks':checks} if checks else {})))
        else:
            unknown.append(query['record_id'])
    return dict(queries=len(rows), acquisitions=len({r['acquisition'] for r in rows}), unresolved=len(unknown),
                false_candidates=wrong, identification_accuracy=None)


if __name__ == '__main__':
    limits = [float(x) for x in sys.argv[2:]]
    rows = read_catalog(Path(sys.argv[1]), 'authorized_public')
    print(json.dumps(challenge(rows, ri_limits=limits), indent=2))
