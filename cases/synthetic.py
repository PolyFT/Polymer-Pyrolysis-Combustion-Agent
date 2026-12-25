"""Artificial signals, unrelated to measured molecules. No experimental references."""
import csv
import json

import numpy as np


def make_demo(directory, *, coelution=False):
    inputs = dict(request_id='demo', question='哪些模拟组分得到谱图支持，哪些信号仍无法归属？',
                  scope='synthetic', sample='artificial', runs=[], references=[])
    provenance = dict(source='cases/synthetic.py', license='synthetic fixture')
    ms = dict(ionization='EI', energy_ev=70, ms_level=1)
    ir = dict(signal='absorbance', resolution_cm1=4, cell_temp_c=160)
    mass = [31, 42, 43, 55, 57, 68, 72, 85]
    wave = np.arange(1000, 1401, 2).tolist()

    def bell(x, center, width):
        return np.exp(-.5*((np.asarray(x)-center)/width)**2)

    refs = dict(MS=np.array([[1,.5,.6,0,0,0,0,0], [0,0,.8,1,.45,0,0,0]]),
                IR=np.stack([bell(wave,1080,7)+.6*bell(wave,1170,6),
                             bell(wave,1250,8)+.7*bell(wave,1170,6)]))
    for kind, signals in refs.items():
        grid = mass if kind=='MS' else wave
        for cid, signal in zip(('A','B'), signals):
            inputs['references'].append(dict(id=cid, name='模拟组分 '+cid, kind=kind,
                phase='gas', origin='synthetic', profile=list(zip(grid,signal.tolist())),
                **provenance, **(ms if kind=='MS' else ir)))
    i = np.arange(101)
    rng = np.random.default_rng(42)
    for rid in ('gc','ftir','tgms'):
        is_ir, gc = rid=='ftir', rid=='gc'
        grid = wave if is_ir else mass
        head = ['rt_min' if gc else 'temp_c'] + [('wn_' if is_ir else 'mz_')+str(v) for v in grid]
        data = np.stack([bell(i,27,5), .85*bell(i,56 if gc else 42,6)], axis=1) @ refs['IR' if is_ir else 'MS']
        # Deliberately unresolved artificial GC mixture; not a measured spectrum.
        if gc and coelution:
            data += .85*np.outer(bell(i,56,6), refs['MS'][0])
        unknown = bell(grid,1340,6) if is_ir else np.array([0,0,0,0,0,1,.5,0])
        data += .65*np.outer(bell(i,81,4), unknown) + .1 + rng.normal(0,.0003,data.shape)
        file = rid+'.csv'
        with (directory/file).open('w',newline='',encoding='utf8') as f:
            w = csv.writer(f)
            w.writerow(head)
            w.writerows(np.column_stack((i*.1 if gc else 100+i*5, data)))
        inputs['runs'].append(dict(id=rid, file=file, acquisition=rid, blank_frames=4,
                              min_signal=.005, **provenance, **(ir if is_ir else ms)))
    case = directory/'case.json'
    case.write_text(json.dumps(inputs,ensure_ascii=False,indent=2), encoding='utf8')
    return case


def catalog_demo(directory, *, coelution=False):
    """Keep the query manifest independent of the screened compound list."""
    case = make_demo(directory, coelution=coelution)
    cfg = json.loads(case.read_text(encoding='utf8'))
    refs = cfg.pop('references')
    for r in refs:
        r.update(record_id=r['kind']+'-'+r['id'])
        if r['id']=='A' and r['kind']=='MS':
            r['ri'] = dict(column='simulation',temperature_c=120,type='demo',index=500)
    cfg['runs'][0]['chromatography'] = dict(column='simulation',temperature_c=120,index_type='demo')
    for template in (refs[0],refs[2]):
        a = np.array([p[0] for p in template['profile']])
        if template['kind']=='MS':
            y = np.array([.0,1,0,0,0,0,0,.8])
        else:
            y = np.exp(-.5*((a-1130)/7)**2)+np.exp(-.5*((a-1290)/7)**2)
        template = {k:v for k,v in template.items() if k!='ri'}
        refs.append(dict(template,id='D', name='干扰候选 D', record_id=template['kind']+'-D',
                         profile=list(zip(a.tolist(), y.tolist()))))
    catalog = directory/'catalog.json'
    catalog.write_text(json.dumps(dict(schema='ppca.references.1',scope='synthetic',
                            release='sim-1',records=refs),ensure_ascii=False),encoding='utf8')
    case.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf8')
    return case, catalog
