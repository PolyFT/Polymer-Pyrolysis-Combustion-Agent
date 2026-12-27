"""Offline paired EI screening. Keep query labels outside retrieval and scoring."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

import numpy as np

from cases.curate_empa import enrich
from integrations.acquisition import project
from integrations.catalog import read_catalog
from integrations.open_spectra import massbank_text
from integrations.qualitative import compatible, screen


def parse_query(raw, name, sha):
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError('query checksum mismatch')
    data = massbank_text(raw.decode('utf8'), name, allow_ei_b=True)
    if not data:
        return None, 'not_explicit_ei_b_ms'
    f = data['metadata']
    if f.get('ACCESSION') != [name.removesuffix('.txt')] or f.get('LICENSE') != ['CC BY-NC-SA']:
        raise ValueError('unexpected accession or license')
    tags = f['AC$MASS_SPECTROMETRY']
    for field, target in [('MS_TYPE', 'MS'), ('ION_MODE', 'POSITIVE'), ('IONIZATION_ENERGY', '70 eV')]:
        if [v for v in tags if v.split()[:1] == [field]] != [field+' '+target]:
            return None, 'incompatible_or_missing_'+field.lower()
    if f.get('PK$NUM_PEAK') != [str(len(data['peaks']))] or not raw.rstrip().endswith(b'//'):
        raise ValueError('incomplete record')
    key, = [v.split()[1] for v in f['CH$LINK'] if v.startswith('INCHIKEY ')]
    row = dict(record_id=data['record_id'], sha256=sha, kind='MS', name=f['CH$NAME'][0],
               inchikey=key, inchi=f['CH$IUPAC'][0], smiles=f['CH$SMILES'][0],
               formula=f['CH$FORMULA'][0], authors=f['AUTHORS'], license=f['LICENSE'][0],
               instrument=f['AC$INSTRUMENT'][0], profile=data['peaks'])
    return enrich(row), None


def retrieve(profile, refs):
    # No name, structure, formula or retention data from the query enters the screen.
    mass = [m for m, _ in profile] + [m for r in refs for m, _ in r['profile']]
    grid = np.unique(np.floor(np.asarray(mass, dtype=float)+.5))
    run = dict(acquisition='external-JP', ionization='EI', ms_level=1, energy_ev=70)
    valid, matrix, excluded = compatible('Py-GC/MS', run, refs, grid, 'measured')
    if excluded or not valid:
        raise ValueError('unexpected reference conditions')
    y = project(dict(kind='MS', profile=profile), grid)
    if np.any(np.all(np.isclose(matrix, y/np.linalg.norm(y), rtol=1e-10, atol=1e-12), axis=1)):
        raise ValueError('identical normalized reference and query')
    result = screen(y, grid, valid, matrix, 'Py-GC/MS', run, [])
    def prior_policy(ignore):
        if result['candidates'] and not set(result['flags']) - ignore:
            return result['candidates'][0]['id']
        return None

    return dict(cosine=result['matches'], weighted=result['paper_search']['hits'],
                accepted=result['candidates'][0]['id'] if result['status']=='candidate' else None,
                previous=prior_policy({'weak_ei_weighted_match'}),
                without_residual=prior_policy({'weak_ei_weighted_match', 'large_residual'}),
                flags=result['flags'])


def paired(query, refs):
    if any(r['sha256']==query['sha256'] or r['record_id']==query['record_id'] for r in refs):
        raise ValueError('self reference')
    truth, = [r for r in refs if r['inchikey']==query['inchikey']]
    if truth['inchi'] != query['inchi'] or truth['formula'] != query['formula']:
        raise ValueError('inconsistent deposited identity')
    smaller = [r for r in refs if r['inchikey'] != query['inchikey']]
    return dict(query=query['record_id'], truth=truth['id'], name=truth['name'],
                present=retrieve(query['profile'], refs), absent=retrieve(query['profile'], smaller))


def summarize(rows, outside):
    def correct(row, method, k):
        return row['truth'] in [r['id'] for r in row['present'][method][:k]]
    def decision(row, policy):
        hit = row['present'][policy]
        return 'unresolved' if hit is None else 'correct' if hit==row['truth'] else 'wrong'
    return dict(spectra=len(rows), identities=len({r['truth'] for r in rows}),
                ranks={method:{str(k):sum(correct(r, method, k) for r in rows) for k in (1,3)}
                       for method in ('cosine','weighted')},
                outside_spectra=len(outside), outside_identities=len({r['inchikey'] for r in outside}),
                policies={k:dict(present=dict(Counter(decision(r,k) for r in rows)),
                                 removed_false=sum(r['absent'][k] is not None for r in rows),
                                 outside_false=sum(r['absent'][k] is not None for r in outside))
                          for k in ('previous','accepted','without_residual')})


def run(root, catalog):
    refs = read_catalog(catalog, 'authorized_public')
    # Ignore only the RDKit version string when comparing release snapshots.
    frozen = [{k:v for k,v in r.items() if k!='inchikey_source'} for r in refs]
    fingerprint = hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()
    if fingerprint not in {
            '696aa4c29104ecca1e5f0b3b2a434c7dce517d6d83a0da9af732684af318e2cb',
            'ad4d22575276757067ba31b0e3bafbd274374139a414382e2763f07e878bb8aa'}:
        raise ValueError('expected reviewed Empa 53 or 103 snapshot')
    pins = json.loads(Path(__file__).with_name('jp-ei-2026.11.json').read_text())
    seen, identities = set(), set()
    result = {}
    for split in ('development', 'holdout'):
        result[split] = evaluate(root, pins[split], refs, seen, identities)
    return result


def evaluate(root, pins, refs, seen, identities):
    rows, outside, rejected, current = [], [], {}, set()
    for group in ('paired','outside'):
        for name, sha in pins[group].items():
            if not re.fullmatch(r'MSBNK-Fac_Eng_Univ_Tokyo-JP[0-9]{6}\.txt', name):
                raise ValueError('unexpected source')
            query, reason = parse_query((root/name).read_bytes(), name, sha)
            if reason:
                rejected[name] = reason
                continue
            if query['inchikey'] in identities:
                raise ValueError('identity overlaps another split')
            current.add(query['inchikey'])
            peaks = np.asarray(query['profile'], float)
            peaks[:,1] /= peaks[:,1].max()
            key = tuple(map(tuple, peaks))
            if key in seen:
                raise ValueError('duplicate query profile: '+name)
            seen.add(key)
            if group=='paired':
                rows.append(paired(query, refs))
            else:
                if any(r['inchikey']==query['inchikey'] for r in refs):
                    raise ValueError('library contains negative control')
                outside.append(dict(query=query['record_id'], name=query['name'],
                                    inchikey=query['inchikey'], absent=retrieve(query['profile'], refs)))
    identities.update(current)
    return dict(summary=summarize(rows, outside), rejected=rejected, rows=rows, outside=outside,
                sample_accuracy=None)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    p.add_argument('catalog', type=Path)
    a = p.parse_args()
    print(json.dumps(run(a.directory, a.catalog), indent=2, allow_nan=False))
