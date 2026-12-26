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


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate manifest key')
        result[key] = value
    return result


def review_manifest(path, measured, reference):
    """Check declared metadata, not its truth, authority or scientific validity."""
    checks = dict(source_verified=False, independence_verified=False,
                  conditions_verified=False, labels_verified=False)
    text_fields = ('source_id', 'member_id', 'acquisition_id', 'license_evidence',
                   'label_evidence', 'condition_evidence', 'spectral_quantity')
    numeric_fields = ('gas_cell_temperature_k', 'gas_cell_pressure_pa', 'resolution_cm1')
    def nonblank(value):
        return isinstance(value, str) and bool(value.strip())
    try:
        with path.open('rb') as f:
            raw = f.read(65537)
        if len(raw) > 65536:
            raise ValueError('manifest exceeds size bound')
        checks['manifest_sha256'] = hashlib.sha256(raw).hexdigest()
        data = json.loads(raw, object_pairs_hook=_unique_keys)
        if not isinstance(data, dict) or set(data) != {'observed', 'reference'}:
            raise ValueError('expected observed and reference metadata')
        for role, actual in [('observed', measured), ('reference', reference)]:
            entry = data[role]
            if not isinstance(entry, dict):
                raise ValueError('expected metadata object')
            if entry.get('sha256') != actual['sha256']:
                return 'manifest_file_hash_mismatch', checks
            if entry.get('label_scope') != 'gas_components':
                return 'manifest_missing_gas_component_labels', checks
            components = entry.get('components')
            if not isinstance(components, list) or not components or not all(map(nonblank, components)):
                raise ValueError('missing declared gas component identities')
            if not all(nonblank(entry.get(k)) for k in text_fields):
                raise ValueError('missing metadata evidence')
            if entry['spectral_quantity'] not in ('absorbance', 'transmittance_fraction', 'transmittance_percent'):
                raise ValueError('unknown spectral quantity')
            for key in numeric_fields:
                value = entry.get(key)
                if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                    raise ValueError('invalid declared measurement condition')
    except (OSError, ValueError, UnicodeError, OverflowError, RecursionError):
        return 'manifest_incomplete_or_invalid', checks
    a, b = data['observed'], data['reference']
    if (a['acquisition_id'].strip() == b['acquisition_id'].strip() or
        (a['source_id'].strip(), a['member_id'].strip()) ==
        (b['source_id'].strip(), b['member_id'].strip())):
        return 'manifest_shared_acquisition', checks
    checks['same_declared_source'] = a['source_id'].strip() == b['source_id'].strip()
    checks['condition_differences'] = [k for k in ('spectral_quantity', *numeric_fields) if a[k] != b[k]]
    if checks['condition_differences']:
        return 'manifest_condition_differences_require_review', checks
    return 'manifest_requires_source_review', checks


def preflight(observed, reference=None, *, manifest=None):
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
    if manifest is not None:
        reason, checks = review_manifest(manifest, measured, ref)
        return report | dict(status='unresolved', reason=reason, manifest_checks=checks)
    return report | dict(status='unresolved', reason='no_validated_component_identity_and_condition_contract',
                         grid_agreement='exact_exported_wavenumber_coordinates_only')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('observed', type=Path)
    p.add_argument('--reference', type=Path)
    p.add_argument('--manifest', type=Path, help='Declared pair metadata for manual source review; never enables scoring')
    a = p.parse_args()
    try:
        report = preflight(a.observed, a.reference, manifest=a.manifest)
    except (OSError, ValueError, UnicodeError, csv.Error) as e:
        report = {'status': 'invalid_input', 'detail': str(e), 'identification_performed': False}
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    return 2 if report['status'] == 'invalid_input' else 0


if __name__ == '__main__':
    raise SystemExit(main())
