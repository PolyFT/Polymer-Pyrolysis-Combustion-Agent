"""Optional extended Empa snapshot. Preserve the original 27-record regression."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cases.public_catalog import build, fetch
from integrations.catalog import empa_record, read_catalog

# Release 2026.11, Empa Air Pollution (CC BY). Keep original authors on every row.
EXTRA = {
    '1_1_2_TRICHLOROETHANE': 'd22da8935204af74a51d1fec623130ef287591ec342e1500fcd0a6759f586a98',
    '1_2_DICHLOROETHENEE': '9d0be1e60e4e228afa64122ae0362508674f5f664652ba31c0782fa69df2976e',
    '1_2_DICHLOROETHENEZ': '212956550a1251570cc726b019a2274bf2f4892d74722566284257da6f968865',
    '1_2_DICHLOROPROPANE': '8328541d3ee8b5efd73e40975926da645c5de6a80aaff8e73b747082b6f5b35a',
    '2_CHLORO_1_PROPENE': '9c53628a9aa6b6fafc9ac269549c1f982b9f5f41012325fd6105a577acdc2ee3',
    '3_CHLORO_1_PROPENE': 'bed4cb5e4fef0fcedd3e4a823c482c3c48f5fdb5ada86b13f0b2178f812a04f5',
    'HFC_134': '540a5fd098b02f8112acc26b098cc758769541b6fc0b8d5be844f5a1eb7a4881',
    'HFC_134A': '5f4e80072543deab2551e8cea75eb07f9dce0dea09b255d016023b8ad725806a',
    'HFC_152': 'b8e6c887fba7acc957bd2fd4a14dfa1f6f979b37c968d71b87ced9fb8e7f7fff',
    'HFC_152A': 'f02685ffde295bf5d00c83cfee1bdd35e8445c890de782039430736e39bd270c',
}


def collect(out, offline=None):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        rows = build(root / 'original.json', offline)
        for suffix, sha in EXTRA.items():
            name = 'MSBNK-Empa_Air_Pollution-EAP__' + suffix + '.txt'
            src = (offline or root) / name
            if offline is None:
                src.write_bytes(fetch('https://raw.githubusercontent.com/MassBank/'
                                      'MassBank-data/2026.11/Empa_Air_Pollution/' + name))
            rows.append(empa_record(src, sha))
        if len({r['id'] for r in rows}) != len(rows) or len({r['sha256'] for r in rows}) != len(rows):
            raise ValueError('duplicate reference')
        bundle = dict(schema='ppca.references.1', scope='authorized_public',
                      release='Empa 2026.11 extended', records=rows)
        tmp = root / 'verified.json'
        tmp.write_text(json.dumps(bundle, ensure_ascii=False, allow_nan=False), encoding='utf8')
        verified = read_catalog(tmp, 'authorized_public')
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open('xb') as handle:
            handle.write(tmp.read_bytes())
        return verified


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--offline', type=Path)
    args = parser.parse_args()
    print(len(collect(args.out, args.offline)), 'measured reference records, no independent samples')
