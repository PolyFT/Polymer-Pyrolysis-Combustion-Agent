"""Reproducible two-file GC check. Accept only pinned public exports, offline."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from scipy.io import netcdf_file
from scipy.signal import find_peaks

from integrations.acquisition import read_run
from integrations.qualitative import LIMITS


def jcamp(raw):
    header, *scans = raw.decode().split('##SCAN_NUMBER=')
    if 'EI+' not in header or 'ELECTRON_ENERGY= 70.000000' not in header:
        raise ValueError('Unexpected ionization')
    for i, scan in enumerate(scans):
        num, time, tic, count, _, *body = scan.strip().splitlines()
        pairs = np.fromstring(' '.join(body).replace(',', ' '), sep=' ').reshape(-1, 2)
        if int(num) != i+1 or len(body) != int(count.split('=')[1]) or len(pairs) != len(body):
            raise ValueError('Invalid JCAMP scan')
        yield float(time.split('=')[1]), pairs[:, 0], pairs[:, 1], float(tic.split('=')[1])


def mzml(raw):
    import io
    i = 0
    for _, scan in ET.iterparse(io.BytesIO(raw), events=('end',)):
        if not scan.tag.endswith('}spectrum'):
            continue
        params = {e.get('accession'):e for e in scan.findall('.//{*}cvParam')}
        time = params['MS:1000016']
        if (int(scan.get('index')) != i or params['MS:1000511'].get('value') != '1'
                or 'MS:1000127' not in params or time.get('unitName') != 'minute'):
            raise ValueError('Unexpected MS1 scan or time unit')
        i += 1
        arrays = {}
        for block in scan.findall('.//{*}binaryDataArray'):
            tags = {e.get('accession') for e in block.findall('{*}cvParam')}
            if not {'MS:1000521', 'MS:1000576'} <= tags:
                raise ValueError('Expected uncompressed 32-bit floats')
            values = np.frombuffer(base64.b64decode(block.find('{*}binary').text), dtype='<f4')
            if len(values) != int(scan.get('defaultArrayLength')):
                raise ValueError('Invalid scan length')
            for key in tags & {'MS:1000514', 'MS:1000515'}:
                arrays[key] = values
        yield (float(time.get('value'))*60, arrays['MS:1000514'], arrays['MS:1000515'],
               float(params['MS:1000285'].get('value')))
        scan.clear()


def compare(summed, declared):
    summed, declared = np.asarray(summed, float), np.asarray(declared, float)
    diff = np.abs(summed - declared) / np.maximum(1, declared)
    def peaks(y):
        return len(find_peaks(y, prominence=y.max()*LIMITS['prominence_fraction'])[0])
    return dict(scans=len(summed), above_one_pct=np.flatnonzero(diff > .01).tolist(),
                above_ten_pct=np.flatnonzero(diff > .10).tolist(),
                from_arrays=peaks(summed), from_metadata=peaks(declared))


def convert(label, source, out):
    manifest = Path(__file__).resolve().parents[1] / 'resources/DOWNLOAD-MANIFEST.json'
    item = next(r for r in json.loads(manifest.read_text())['resources'] if r['id']=='gc-'+label)
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != item['sha256']:
        raise ValueError('Unexpected public export digest')
    t, m, y, declared = zip(*(jcamp(raw) if label == 'mix' else mzml(raw)))
    counts = np.array([len(a) for a in m])
    summed = np.array([np.sum(a, dtype=float) for a in y])
    qc = compare(summed, declared)
    qc.update(raw_points=int(counts.sum()), sha256=item['sha256'])
    out.mkdir(parents=True, exist_ok=False)
    with netcdf_file(out/'scan.cdf', 'w') as f:
        f.createDimension('scan', len(t))
        f.createDimension('point', int(counts.sum()))
        def add(key, values, dim, dtype):
            v = f.createVariable(key, dtype, (dim,))
            v[:] = values
            return v
        add('scan_acquisition_time', t, 'scan', 'd').units = 'seconds'
        add('point_count', counts, 'scan', 'i')
        add('scan_index', np.cumsum(counts)-counts, 'scan', 'i')
        add('mass_values', np.concatenate(m), 'point', 'd')
        add('intensity_values', np.concatenate(y), 'point', 'f')
    _, minutes, _, signal = read_run(out/'scan.cdf')
    if not np.array_equal(signal.sum(axis=1), summed) or not np.array_equal(minutes, np.array(t)/60):
        raise ValueError('Time or TIC changed during conversion')
    meta = dict(id='gc', acquisition=label, source=item['landing_url'], license='MIT',
                file='scan.cdf', ms_level=1, min_signal=1, blank_frames=0, source_qc=qc)
    if label == 'mix':
        meta.update(ionization='EI', energy_ev=70)
    else:
        meta['peaks_only'] = True
    cfg = dict(request_id='public-'+label, scope='authorized_public', sample=label,
               question='分析气质未归属峰', runs=[meta])
    (out/'case.json').write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf8')
    return qc


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('label', choices=['mix', '17B'])
    parser.add_argument('source', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    print(json.dumps(convert(args.label, args.source, args.out)))
