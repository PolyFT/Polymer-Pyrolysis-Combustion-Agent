"""Read one measured NRC TG–FTIR export and decide whether evidence is usable.

Does not infer gas chemistry or report accuracy. Input profile is explicitly NRC
format, not a generic CSV importer or numerical calibration.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import struct
from pathlib import Path

PREFIX = ['Temp', 'Gram-Schmidt', 'TG', 'DTG']
MAX_BYTES = 25_000_000


def read_nrc(path, *, frame_hashes=None):
    with path.open('rb') as f:
        body = f.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError('file exceeds 25 MB NRC preflight bound')
    rows = csv.reader(io.StringIO(body.decode('utf-8-sig')))
    header = next(rows, [])
    if header[:4] != PREFIX or len(header) < 6:
        raise ValueError('expected NRC temperature/Gram-Schmidt/TG/DTG headers and wavenumbers')
    wave = tuple(map(float, header[4:]))
    if not all(map(math.isfinite, wave)) or any(a >= b for a, b in zip(wave, wave[1:])):
        raise ValueError('invalid wavenumber axis: finite and strictly ascending required')
    temperatures = []
    nonzero_frames = 0
    # Compare numeric spectral series, not CSV spelling or auxiliary TG columns.
    spectral_digest = hashlib.sha256()
    spectral_digest.update(struct.pack('>I', len(wave)))
    spectral_digest.update(struct.pack(f'>{len(wave)}d', *(x or 0.0 for x in wave)))
    for row in rows:
        if len(row) != len(header):
            raise ValueError('ragged frame')
        values = list(map(float, row))
        if not all(map(math.isfinite, values)):
            raise ValueError('nonfinite frame')
        if temperatures and values[0] <= temperatures[-1]:
            raise ValueError('temperature axis is not strictly ascending')
        temperatures.append(values[0])
        nonzero = any(values[4:])
        nonzero_frames += nonzero
        packed = struct.pack(f'>{len(wave)}d', *(x or 0.0 for x in values[4:]))
        spectral_digest.update(packed)
        if frame_hashes is not None and nonzero:
            frame_hashes.add(hashlib.sha256(packed).digest())
    if not temperatures or not nonzero_frames:
        raise ValueError('empty or wholly zero acquisition')
    return ({'sha256': hashlib.sha256(body).hexdigest(),
              'spectral_series_sha256': spectral_digest.hexdigest(),
              'shape': [len(temperatures), len(wave)],
              'temperature_range_c': [temperatures[0], temperatures[-1]],
              'temperature_axis_only': True, 'wavenumber_range_cm1': [wave[0], wave[-1]],
              'nonzero_frames': nonzero_frames}, wave)


def preflight(observed, reference=None):
    observed_frames = set() if reference is not None else None
    measured, grid = read_nrc(observed, frame_hashes=observed_frames)
    report = dict(observed=measured, identification_performed=False,
                  validation_kind='measured_input_preflight', performance_metrics=None)
    if reference is None:
        return report | dict(status='unresolved', reason='missing_reference')
    reference_frames = set()
    ref, ref_grid = read_nrc(reference, frame_hashes=reference_frames)
    report['reference'] = ref
    if grid != ref_grid:
        return report | dict(status='unresolved', reason='incompatible_wavenumber_grid')
    if measured['sha256'] == ref['sha256']:
        return report | dict(status='unresolved', reason='identical_acquisition_not_independent')
    if measured['spectral_series_sha256'] == ref['spectral_series_sha256']:
        return report | dict(status='unresolved', reason='identical_spectral_series_not_independent')
    # An exact shared nonzero frame is a provenance warning, not proof of
    # common acquisition; no overlap is likewise not proof of independence.
    shared = len(observed_frames & reference_frames)
    report['shared_unique_nonzero_frames'] = shared
    if shared:
        return report | dict(status='unresolved', reason='overlapping_nonzero_frames_require_provenance_review')
    return report | dict(status='unresolved', reason='no_validated_component_identity_and_condition_contract',
                         grid_agreement='exact_exported_wavenumber_coordinates_only')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('observed', type=Path)
    p.add_argument('--reference', type=Path)
    a = p.parse_args()
    try:
        report = preflight(a.observed, a.reference)
    except (OSError, ValueError, UnicodeError, csv.Error) as e:
        report = {'status': 'invalid_input', 'detail': str(e), 'identification_performed': False}
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    return 2 if report['status'] == 'invalid_input' else 0


if __name__ == '__main__':
    raise SystemExit(main())
