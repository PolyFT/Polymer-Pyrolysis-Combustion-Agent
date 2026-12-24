"""Bounded CC BY MassBank adapter. Fetch only listed references, never upload a query spectrum."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

import numpy as np

from integrations.acquisition import project
from integrations.catalog import candidate_evidence, empa_record, lookup, read_catalog, retention
from integrations.qualitative import compatible, screen


def fetch(url):
    req = Request(url, headers={'User-Agent':'PPCA-reference-check/1.0'})
    for attempt in range(3):
        try:
            with urlopen(req, timeout=20) as response:
                data = response.read(500001)
                if len(data) > 500000:
                    raise ValueError('unexpected response size')
                return data
        except (TimeoutError, URLError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def pubchem(records):
    # Only the listed public CIDs are sent. Cross-check identity, not independent spectrum evidence.
    ids = ','.join(str(r['cid']) for r in records)
    url = ('https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/' + ids +
           '/property/MolecularFormula,InChI,InChIKey/JSON')
    try:
        raw = fetch(url)
        props = json.loads(raw)['PropertyTable']['Properties']
    except (TimeoutError, URLError, KeyError, json.JSONDecodeError):
        for r in records:
            r['pubchem_status'] = 'unavailable'
        return
    by_cid = {row['CID']:row for row in props}
    for r in records:
        x = by_cid.get(r['cid'])
        if x is None:
            r['pubchem_status'] = 'missing'
            continue
        if (x['MolecularFormula'] != r['formula'] or x['InChI'] != r['inchi']
                or not re.fullmatch(r'[A-Z]{14}-[A-Z]{10}-[A-Z]', x['InChIKey'])):
            raise ValueError('conflicting identity at '+r['record_id'])
        r.update(inchikey=x['InChIKey'], pubchem_status='matched', pubchem_url=url,
                 pubchem_sha256=sha256(raw).hexdigest())


def build(out, offline=None):
    checks = json.loads(Path(__file__).with_name('empa-2026.11.json').read_text())
    records = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, checksum in checks.items():
            if not re.fullmatch(r'MSBNK-Empa_Air_Pollution-EAP__[A-Z_0-9]+\.txt', name):
                raise ValueError('unknown source')
            path = (offline or Path(tmp))/name
            if not offline:
                path.write_bytes(fetch('https://raw.githubusercontent.com/MassBank/'
                                       'MassBank-data/2026.11/Empa_Air_Pollution/'+name))
            records.append(empa_record(path, checksum))
    if not offline:
        pubchem(records)
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open('x', encoding='utf8') as f:
        json.dump(dict(schema='ppca.references.1', scope='authorized_public',
                       release='Empa 2026.11', records=records), f, ensure_ascii=False,allow_nan=False)
    return read_catalog(out,'authorized_public')


def probe(rows):
    """Deliberate reference self-retrieval, not a sample or a labelled benchmark."""
    grid = np.arange(19,301,dtype=float)
    run = dict(energy_ev=70, ionization='EI', ms_level=1, acquisition='self-test-only')
    refs, basis, _ = compatible('Py-GC/MS',run,rows,grid,'measured')
    if len(refs)!=len(rows) or not rows:
        raise ValueError('incomplete collection')
    rejected = {}
    matched = 0
    linked = []
    for r in rows:
        result = screen(project(r,grid),grid,refs,basis,'Py-GC/MS',run,[])
        if result['status']=='candidate' and result['candidates'][0]['id']==r['id']:
            matched += 1
            cid = result['candidates'][0]['id']
            evidence = candidate_evidence(rows, 'Py-GC/MS', run, cid)
            identity = evidence['reference']
            assert identity['record_id']==r['record_id']
            assert evidence['retention']['status']=='missing_conditions'
            assert evidence['retention']['reference_index']==r['ri']
            linked.append(identity)
        elif result['status']=='unresolved':
            rejected[r['id']] = result['flags']
        else:
            raise ValueError('incorrect self-hit: '+r['record_id'])
        assert len(lookup(rows,'cid',str(r['cid']))) == 1
        assert not retention(rows,r['id'])[0]['conditions_match']
    assert not compatible('Py-GC/MS',dict(run,energy_ev=20),rows,grid,'measured')[0]
    assert not lookup(rows,'formula','C9999H7777')
    assert matched == len(linked) == len(rows)-1
    assert rejected == {'CID6393':['insufficient_features']}, rejected
    verified = sum(r.get('pubchem_status')=='matched' for r in rows)
    print('### 公开数据库接口检查\n')
    print(f'- MassBank 2026.11 原件哈希通过 {len(rows)}/{len(rows)}，库内回查命中 {matched}/{len(rows)}。')
    print(f'- PubChem 分子式与 InChI 核对成功 {verified}/{len(rows)}。其余记录不标为已核对。')
    print('- 四氟化碳 CID6393 的强特征不足，按原阈值保留为未归属。')
    print('- 20 eV 查询排除了全部 70 eV 记录。未提供色谱条件时保留指数只供查阅。')
    print('- 以上为参考库自身回查，未计算独立样品鉴定准确率。\n')
    print('| 回查命中 | 分子式 | CID | PubChem 核对 | 保留指数 |')
    print('|---|---|---|---|---|')
    for row in linked:
        print(f"| {row['name']} | {row['formula']} | {row['cid']} | "
              f"{row.get('pubchem_status','offline')} | 缺少样品色谱条件，仅供查阅 |")
    print()
    print('来源为 [MassBank Empa](https://github.com/MassBank/MassBank-data/tree/2026.11/Empa_Air_Pollution)（CC BY）。')
    for authors in sorted({a for r in rows for a in r['authors']}):
        print(authors)


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--offline',type=Path)
    args = p.parse_args()
    probe(build(args.out,args.offline))
