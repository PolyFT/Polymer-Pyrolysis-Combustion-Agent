"""Extend an unchanged Empa 53 snapshot with pinned, local, RI-bearing standards."""
import argparse
import hashlib
import json
from pathlib import Path

from cases.curate_empa import enrich
from integrations.catalog import empa_record, read_catalog


def reviewed(row):
    from rdkit import Chem
    row = enrich(row)
    structure = Chem.MolFromSmiles(row['smiles'])
    if any(s.type == Chem.StereoType.Bond_Double and s.specified == Chem.StereoSpecified.Unspecified
           for s in Chem.FindPotentialStereo(structure)):
        raise ValueError('unspecified double bond geometry')
    return row


def extend(base, source, output):
    rows = read_catalog(base, 'authorized_public')
    frozen = [{k:v for k,v in r.items() if k != 'inchikey_source'} for r in rows]
    if hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest() != (
            '696aa4c29104ecca1e5f0b3b2a434c7dce517d6d83a0da9af732684af318e2cb'):
        raise ValueError('expected original Empa 53 snapshot')
    pins = json.loads(Path(__file__).with_name('empa-ri-2026.11.json').read_text())
    for name, sha in pins['accepted'].items():
        if Path(name).name != name or name in pins['unresolved_geometry']:
            raise ValueError('invalid or quarantined source')
        rows.append(reviewed(empa_record(source/name, sha)))
    for key in ('id','record_id','inchikey','sha256'):
        if len({r[key] for r in rows}) != len(rows):
            raise ValueError('duplicate '+key)
    data = dict(schema='ppca.references.1', scope='authorized_public',
                release='Empa 2026.11 RI extension', records=rows)
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True)
    with output.open('x', encoding='utf8') as handle:
        handle.write(payload)
    return len(rows)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('base','source','output'):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    print(extend(**vars(args)), 'references')
