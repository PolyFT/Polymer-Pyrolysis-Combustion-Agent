"""Build a separate, immutable offline reference snapshot from approved release files."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from cases.empa_extended import collect
from integrations.catalog import empa_record, read_catalog


def enrich(row):
    # The reviewed Empa subset uses simple monoalkenes. A name alone cannot
    # supply E/Z stereochemistry missing in the deposited structure.
    if re.search(r'\(\d*[EZ]\)|^(?:cis|trans)-|[a-z, ](?:E|Z)$', row['name']) and '/b' not in row['inchi']:
        raise ValueError('unresolved double bond geometry: ' + row['record_id'])
    from rdkit import Chem, rdBase
    from rdkit.Chem.rdMolDescriptors import CalcMolFormula
    molecule = Chem.MolFromSmiles(row['smiles'])
    key = Chem.InchiToInchiKey(row['inchi'])
    if (not key or molecule is None or Chem.MolToInchiKey(molecule) != key
            or CalcMolFormula(molecule) != row['formula']
            or row.get('inchikey', key) != key):
        raise ValueError('identity conflict: ' + row['record_id'])
    source = 'record_id_fallback' if not row.get('acquisition') or row['acquisition'] == row['record_id'] else 'SP$LINK'
    return dict(row, acquisition_source=source, inchikey=key, inchikey_source='InChI and SMILES checked with RDKit '+rdBase.rdkitVersion)


def curate(original, supplement, out):
    pins = json.loads(Path(__file__).with_name('empa-supplement-2026.11.json').read_text())
    out.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out.parent) as d:
        base = Path(d)/'original.json'
        collect(base, original)
        rows = json.loads(base.read_text())['records']
        for name, sha in pins.items():
            if not re.fullmatch(r'MSBNK-Empa_Air_Pollution-EAP__[A-Z_0-9]+\.txt', name):
                raise ValueError('invalid supplement filename')
            rows.append(empa_record(supplement / name, sha))
        checked = [enrich(r) for r in rows]
        # One acquisition can have several different reference compounds.
        # Keep them linked, never count a fallback record ID as a distinct sample.
        for k in ('id','record_id','sha256','inchikey'):
            if len({r[k] for r in checked}) != len(checked):
                raise ValueError('non-unique '+k+' in curated set')
        output = dict(schema='ppca.references.1', scope='authorized_public',
                      release='Empa 2026.11 curated', records=checked)
        tmp = Path(d)/'catalog.json'
        tmp.write_text(json.dumps(output, ensure_ascii=False, allow_nan=False, sort_keys=True), encoding='utf8')
        read_catalog(tmp, 'authorized_public')
        if out.is_symlink():
            raise ValueError('unsafe output')
        try:
            out.hardlink_to(tmp)
        except FileExistsError:
            if out.read_bytes() != tmp.read_bytes():
                raise
            return 0
        return len(checked)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('original','supplement','out'):
        parser.add_argument('--'+flag, type=Path, required=True)
    args = parser.parse_args()
    print(curate(**vars(args)), 'records published', hashlib.sha256(args.out.read_bytes()).hexdigest())
