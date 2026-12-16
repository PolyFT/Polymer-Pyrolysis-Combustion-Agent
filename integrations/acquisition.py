"""Read calibrated export profiles. No inferred ionization, calibration or units."""
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.io import netcdf_file

from integrations.open_spectra import massbank, msp
from integrations.tgftir_preflight import PREFIX, read_nrc


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def local(root, name):
    p = (root / name).resolve()
    if not p.is_relative_to(root) or not p.is_file():
        raise ValueError(f'expected local file under case directory: {name}')
    return p


def numbers(values):
    a = np.asarray(values, dtype=float)
    if not np.isfinite(a).all():
        raise ValueError('nonfinite number')
    return a


def read_andi(path):
    """Centroid ANDI-MS, seconds or minutes, unscaled, single MS1 scans."""
    with netcdf_file(path, 'r', mmap=False) as f:
        def column(key):
            v = f.variables[key]
            data = numbers(v[:].copy())
            if (data.ndim != 1 or getattr(v, 'scale_factor', 1) != 1 or
                    getattr(v, 'add_offset', 0) != 0 or
                    np.any(data == getattr(v, '_FillValue', np.nan))):
                raise ValueError(f'unsupported scaling, shape or fill in {key}')
            return data

        rt = column('scan_acquisition_time')
        unit = getattr(f.variables['scan_acquisition_time'], 'units', b'').decode().lower()
        if unit in ('s', 'sec', 'second', 'seconds'):
            rt /= 60
        elif unit not in ('min', 'minute', 'minutes'):
            raise ValueError('unknown retention time units')
        mz, y = column('mass_values'), column('intensity_values')
        counts, starts = column('point_count'), column('scan_index')
        if (len(rt) != len(counts) or np.any(counts < 0) or
                np.any(counts != np.floor(counts)) or len(y) != len(mz) or
                counts.sum() != len(y) or not np.array_equal(starts, counts.cumsum()-counts)):
            raise ValueError('invalid scan boundaries')
        bins = np.floor(mz + .5)
        if np.any(bins <= 0):
            raise ValueError('nonpositive nominal masses')
        grid, index = np.unique(bins, return_inverse=True)
        if len(rt) * len(grid) > 25_000_000:
            raise ValueError('export a narrower nominal mass range')
        data = np.zeros((len(rt), len(grid)))
        np.add.at(data, (np.repeat(np.arange(len(rt)), counts.astype(int)), index), y)
        return 'Py-GC/MS', rt, grid, data


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        rows = csv.reader(f)
        h = next(rows, [])
        if h[:4] == PREFIX:
            read_nrc(path)
            offset, prefix, mode = 4, '', 'TG-FTIR'
        elif len(h) > 1 and h[0] in ('rt_min', 'temp_c'):
            offset = 1
            mode = ('Py-GC/MS' if h[0] == 'rt_min' else
                    'TG-FTIR' if h[1].startswith('wn_') else 'TG-MS')
            prefix = 'wn_' if mode == 'TG-FTIR' else 'mz_'
        else:
            raise ValueError('unsupported CSV header')
        if not all(v.startswith(prefix) for v in h[offset:]):
            raise ValueError('mixed channel types')
        grid = numbers([v[len(prefix):] for v in h[offset:]])
        data = numbers(list(rows))
        if data.ndim != 2 or data.shape[1] != len(h):
            raise ValueError('invalid CSV rows')
        return mode, data[:, 0], grid, data[:, offset:]


def read_run(path):
    ext = path.suffix.lower()
    if ext not in ('.cdf', '.nc', '.csv'):
        raise ValueError('expected CSV or ANDI-MS CDF')
    mode, t, grid, x = read_csv(path) if ext == '.csv' else read_andi(path)
    if len(t) < 5 or np.any(np.diff(t) <= 0) or len(grid) < 1 or np.any(grid <= 0):
        raise ValueError('need positive channels and >=5 ordered scans')
    if mode != 'TG-FTIR' and np.any(grid != np.floor(grid)):
        raise ValueError('expected integer nominal m/z channels')
    order = np.argsort(grid)
    if np.any(np.diff(grid[order]) == 0):
        raise ValueError('duplicate channels')
    return mode, t, grid[order], x[:, order]


def conditions(mode, item):
    if mode == 'TG-FTIR':
        if item.get('signal') != 'absorbance':
            raise ValueError('explicit absorbance required')
        value = item['resolution_cm1']
    else:
        if item.get('ionization') != 'EI' or item.get('ms_level') != 1:
            raise ValueError('explicit EI MS1 required')
        value = item['energy_ev']
    if not np.isfinite(float(value)) or float(value) <= 0:
        raise ValueError('positive energy or resolution required')
    return float(value)


def load_records(root, library):
    """Optional reviewed index over existing EI parsers. Never promote an unreviewed record."""
    sources = {}
    records = []
    for entry in library:
        r = dict(entry)
        if 'file' in r:
            if 'profile' in r or r['kind'] != 'MS':
                raise ValueError('external record must be EI only')
            filename = r['file']
            if filename not in sources:
                path = local(root, filename)
                if path.suffix.lower() == '.msp':
                    rows = msp(path)
                elif path.suffix.lower() == '.jsonl':
                    rows = map(json.loads, path.read_text(encoding='utf8').splitlines())
                elif path.suffix.lower() == '.txt':
                    rows = [massbank(path)]
                else:
                    raise ValueError('unsupported EI library format')
                cache = {}
                for row in rows:
                    if row is None:
                        continue
                    if row['record_id'] in cache:
                        raise ValueError('duplicate EI record ID')
                    cache[row['record_id']] = row
                sources[filename] = (digest(path), cache)
            checksum, cache = sources[filename]
            row = cache[r['record_id']]
            if (row.get('ionization') != 'EI' or row.get('source') not in ('MSP', 'MassBank')
                    or row.get('reference_type') not in ('experimental_reported', 'unreviewed')
                    or r.get('reviewed') is not True):
                raise ValueError('requires reviewed EI record, predicted spectra excluded')
            r.update(profile=row['peaks'], sha256=checksum)
        records.append(r)
    return records


def project(r, grid):
    """MS sparse sticks at nominal resolution or dense IR absorbance covering the export."""
    pairs = numbers(r['profile'])
    if (pairs.ndim != 2 or pairs.shape[1] != 2 or np.any(pairs[:, 0] <= 0)
            or np.any(pairs[:, 1] < 0) or not np.any(pairs[:, 1])):
        raise ValueError('invalid reference profile')
    axis, signal = pairs.T
    if r['kind'] == 'IR':
        if (np.any(np.diff(axis) <= 0) or axis[0] > grid[0] or axis[-1] < grid[-1]
                or np.max(np.diff(axis)) > float(r['resolution_cm1'])):
            return None
        return np.interp(grid, axis, signal)
    masses = np.floor(axis + .5)
    keep = np.isin(masses, grid)
    if not np.any(keep):
        return None
    y = np.zeros_like(grid)
    np.add.at(y, np.searchsorted(grid, masses[keep]), signal[keep])
    return y
