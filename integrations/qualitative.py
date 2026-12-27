"""Local qualitative screening. Scores and thresholds have no accuracy calibration."""
from collections import Counter
import re

import numpy as np
from scipy.signal import find_peaks

from integrations.acquisition import conditions, project, read_run
from integrations.catalog import review_indices
from integrations.baseline import fit_reference
from integrations.paper_methods import rank, resolve

LIMITS = dict(prominence_fraction=.04, support_fraction=.08, max_residual=.25,
              min_gc_cosine=.90, gc_margin=.04, min_gc_weighted=.50, near_parallel=.985,
              min_component=.08, min_screen_cosine=.08, max_active=24)


def compatible(mode, run, library, grid, origin):
    kind = 'IR' if mode == 'TG-FTIR' else 'MS'
    if run.get('peaks_only') is True:
        if mode != 'Py-GC/MS':
            raise ValueError('peaks_only currently requires a GC retention axis')
        return [], np.empty((0, len(grid))), [dict(id=r['id'], reason='peaks_only')
                                              for r in library if r['kind'] == kind]
    setting = conditions(mode, run)
    excluded, selected, profiles = [], [], []
    for r in library:
        if r['kind'] != kind:
            continue
        reason = None
        if (r.get('origin') != origin or r.get('phase') != 'gas'
                or not r.get('source') or not r.get('license')):
            reason = 'reference_provenance_or_phase'
        elif origin == 'measured' and (r.get('reviewed') is not True or
                                         r.get('acquisition') in (None, '', run['acquisition'])):
            reason = 'unreviewed_or_same_acquisition'
        elif conditions(mode, r) != setting:
            reason = 'energy_or_resolution'
        elif kind == 'IR' and run.get('cell_temp_c') != r.get('cell_temp_c'):
            reason = 'cell_temperature'
        elif kind == 'IR' and origin == 'measured' and run.get('cell_temp_c') is None:
            reason = 'unknown_cell_temperature'
        elif any(run.get(k) != v for k, v in r.get('requires', {}).items()):
            reason = 'other_conditions'
        else:
            signal = project(r, grid)
            if signal is None or not np.any(signal):
                reason = 'outside_grid'
            else:
                profiles.append(signal / np.linalg.norm(signal))
                selected.append(r)
        if reason:
            excluded.append(dict(id=r['id'], reason=reason))
    return selected, np.asarray(profiles).reshape(-1, len(grid)), excluded


def maxima(x, ir, resolution, grid):
    if not np.any(x > 0):
        return []
    keep = np.flatnonzero(x >= x.max()*LIMITS['support_fraction'])
    if ir:
        # Separate strong bands, not adjacent pixels of one band.
        peaks = find_peaks(x, prominence=x.max()*.05)[0]
        keep = np.intersect1d(keep, peaks)
    result = []
    for j in keep[np.argsort(-x[keep])]:
        if not ir or all(abs(grid[j]-grid[k]) >= resolution for k in result):
            result.append(int(j))
        if len(result) == 12:
            break
    return result


def element_note(record, elements):
    formula = record.get('formula', '')
    if not elements or not re.fullmatch(r'(?:[A-Z][a-z]?[0-9]*)+', formula):
        return []
    return sorted(set(re.findall(r'[A-Z][a-z]?', formula)) - set(elements))


def screen(y, grid, refs, s, mode, run, elements):
    ir = mode == 'TG-FTIR'
    gc = mode == 'Py-GC/MS'
    resolution = float(run.get('resolution_cm1', 0))
    obs = maxima(y, ir, resolution, grid)
    result = dict(status='unresolved', candidates=[], matches=[],
                  observed=[float(grid[i]) for i in obs], relative_residual=None,
                  residual_channels=[], flags=[])
    if gc or ir:
        method = 'ei_weighted' if gc else 'ftir_correlation'
        result['paper_search'] = rank(method, grid, y, s, [r['id'] for r in refs])
    if not refs or not obs:
        result['flags'].append('no_compatible_reference' if not refs else 'no_features')
        return result
    scores = s @ (y / np.linalg.norm(y))
    order = np.argsort(-scores, kind='stable')
    for i in order[:5]:
        if scores[i] > 0:
            result['matches'].append(dict(id=refs[i]['id'], cosine=float(scores[i])))
    active = order[scores[order] >= LIMITS['min_screen_cosine']]
    if not len(active):
        result['flags'].append('no_overlap')
        return result
    if gc:
        if scores[order[0]] < LIMITS['min_gc_cosine']:
            result['flags'].append('low_similarity_or_coelution')
        if len(order)>1 and scores[order[0]]-scores[order[1]] <= LIMITS['gc_margin']:
            result['flags'].append('ambiguous_library_hits')
        active = active[:1]
    elif len(active) > LIMITS['max_active']:
        result['flags'].append('too_many_overlapping_references')
        return result
    basis = s[active]
    if not gc and (len(active) > len(grid) or
                   np.linalg.matrix_rank(basis) < len(active) or
                   np.any(np.triu(basis @ basis.T, 1) >= LIMITS['near_parallel'])):
        result['flags'].append('indistinguishable_profiles')
        return result
    fit = fit_reference(y[None, :], basis.T, [refs[i]['id'] for i in active])
    result['relative_residual'] = fit['relative_residual']
    if fit['relative_residual'] > LIMITS['max_residual']:
        result['flags'].append('large_residual')
    residual = fit['residual'][0]
    result['residual_channels'] = [float(grid[j]) for j in np.argsort(-residual)
                                   if residual[j] > y.max()*.08][:8]
    for i, weight in zip(active, fit['coefficients'][0]):
        if weight < np.linalg.norm(y)*LIMITS['min_component']:
            continue
        peaks = maxima(s[i], ir, resolution, grid)
        matched = [p for p in peaks if any(abs(grid[p]-grid[j]) <= resolution/2
                                           if ir else p == j for j in obs)]
        if len(matched) < 2:
            result['flags'].append('insufficient_features')
            continue
        missing = element_note(refs[i], elements)
        if missing:
            result['flags'].append('check_element_sources')
        result['candidates'].append(dict(id=refs[i]['id'], name=refs[i]['name'],
            formula=refs[i].get('formula'), channels=[float(grid[p]) for p in matched],
            unaccounted_elements=missing, cosine=float(scores[i])))
    # The same scan under a different metric is a sensitivity check, not a vote.
    if (gc or ir) and len(result['candidates']) == 1:
        hits = result['paper_search']['hits']
        if not hits:
            result['flags'].append('undefined_secondary_metric')
        elif hits[0]['id'] != result['candidates'][0]['id'] or (
                len(hits) > 1 and np.isclose(hits[0]['score'], hits[1]['score'])):
            result['flags'].append('rank_conflict')
        elif gc and hits[0]['score'] < LIMITS['min_gc_weighted']:
            # Winning the ranking is insufficient when less than half the
            # transformed squared norm projects onto the leading EI reference.
            result['flags'].append('weak_ei_weighted_match')
    if result['candidates'] and not result['flags']:
        result['status'] = 'candidate'
    if not result['candidates'] and not result['flags']:
        result['flags'].append('no_supported_component')
    result['flags'] = sorted(set(result['flags']))
    return result


def prepare(path, run, library, origin):
    mode, t, grid, raw = read_run(path)
    if run.get('method', mode) != mode:
        raise ValueError('declared method conflicts with input')
    refs, s, excluded = compatible(mode, run, library, grid, origin)
    n = run.get('blank_frames', 0)
    if type(n) is not int or n < 0 or n >= len(t)-2:
        raise ValueError('invalid blank frame count')
    blank = np.median(raw[:n], axis=0) if n else np.zeros(len(grid))
    x = np.maximum(raw - blank, 0.)
    x[:n] = 0
    floor = float(run['min_signal'])
    if not np.isfinite(floor) or floor <= 0:
        raise ValueError('specify a positive per-channel noise threshold')
    x[x < floor] = 0
    return mode, t, grid, x, refs, s, excluded


def review_gc_repeats(events):
    """Retain scores but flag nonunique assignments across local GC maxima in a run."""
    by_id = {}
    for event in events:
        # Preserve the existing repeat veto when one of the original
        # candidates is now suppressed solely by the weighted-score check.
        if event['status']=='candidate' or event['flags']==['weak_ei_weighted_match']:
            for hit in event['candidates']:
                by_id.setdefault(hit['id'], []).append(event)
    for group in by_id.values():
        if len({e['scan'] for e in group})>1:
            for e in group:
                e['status']='unresolved'
                if 'repeated_gc_reference' not in e['flags']:
                    e['flags'].append('repeated_gc_reference')


def analyze_run(path, run, library, origin, elements):
    mode, t, grid, x, refs, s, excluded = prepare(path, run, library, origin)
    gc = mode == 'Py-GC/MS'
    if not gc and 'observations' in (run.get('chromatography') or {}):
        raise ValueError('retention observations require a GC run')
    trace = x.sum(axis=1) if gc else np.linalg.norm(x, axis=1)
    indices = set()
    flags = []
    if trace.max() > 0:
        # Include individual channel peaks for TG, even when their sum has no local peak.
        curves = [trace] if gc else [trace, *x.T]
        for y in curves:
            if y.max() > 0:
                indices.update(find_peaks(y, prominence=y.max()*LIMITS['prominence_fraction'])[0])
        if trace[0] > 0 or trace[-1] > 0:
            flags.append('signal_at_boundary')
    events = []
    for pos in sorted(indices):
        evidence = screen(x[pos], grid, refs, s, mode, run, elements)
        event = dict(scan=int(pos), position=float(t[pos]), **evidence)
        # Merge adjacent channel maxima only for the same TG interpretation.
        # Anchor to the strongest frame and retain every contributing scan index.
        def signature(e):
            return (e['status'], sorted(c['id'] for c in e['candidates']),
                    e['flags'], sorted(e['observed']))
        if (not gc and events and pos-events[-1]['scan'] <= 2
                and signature(events[-1]) == signature(event)
                and pos-events[-1]['scans'][0] <= 2):
            prev = events.pop()
            scans = prev['scans'] + [int(pos)]
            event = max([prev, event], key=lambda e: trace[e['scan']])
            event['scans'] = scans
        else:
            event['scans'] = [int(pos)]
        events.append(event)
    if gc:
        review_gc_repeats(events)
        review_indices(events, run, refs)
        if isinstance(run.get('source_qc'), dict) and run['source_qc'].get('above_one_pct'):
            flags.append('source_tic_disagreement')
        if run.get('peaks_only') is True:
            flags.append('peaks_only')
    if not events:
        flags.append('no_resolved_peak')
    profiles, series_fit = {}, None
    if not gc:
        # Fit all scans on the locally supported union; diagnostic signals only.
        chosen = {c['id'] for e in events if e['status']=='candidate' for c in e['candidates']}
        idx = [j for j,r in enumerate(refs) if r['id'] in chosen]
        if idx and len(idx) <= LIMITS['max_active'] and np.linalg.matrix_rank(s[idx]) == len(idx):
            ids = [refs[j]['id'] for j in idx]
            series_fit = resolve(x, s[idx], ids)
            series_fit['candidate_ids'] = ids
            profiles = series_fit.pop('profiles')
            if series_fit['relative_residual'] > LIMITS['max_residual']:
                flags.append('unexplained_series_signal')
        elif idx:
            flags.append('series_fit_not_identifiable')
    return dict(method=mode, axis='rt_min' if gc else 'temp_c', positions=t.tolist(),
                trace=trace.tolist(), profiles=profiles, series_fit=series_fit, flags=flags, events=events,
                channel_unit='cm-1' if mode=='TG-FTIR' else 'm/z', excluded=excluded,
                compatible_count=len(refs), shape=list(x.shape),
                counts=dict(Counter(e['status'] for e in events)))


def gc_apices(path, run, library, origin, elements):
    """Biller-Biemann ion maxima on the original GC grid, followed by the same EI gates."""
    mode, t, grid, x, refs, s, excluded = prepare(path, run, library, origin)
    if mode != 'Py-GC/MS' or len(t) < 5:
        raise ValueError('requires at least five GC scans')
    from importlib.metadata import version
    from pyms.IntensityMatrix import IntensityMatrix
    from pyms.BillerBiemann import get_maxima_matrix
    im = IntensityMatrix((60*t).tolist(), grid.tolist(), x.tolist())
    apex = get_maxima_matrix(im, points=5, scans=1)
    if apex.shape != x.shape or not np.all(np.isfinite(apex)) or np.any(apex < 0):
        raise ValueError('invalid ion maxima')
    events = []
    for i in np.flatnonzero(apex.sum(axis=1)):
        result = screen(apex[i], grid, refs, s, mode, run, elements)
        events.append(dict(scan=int(i), position=float(t[i]), **result))
    return dict(implementation='PyMassSpec/'+version('pymassspec'), doi='10.1186/1471-2105-13-115',
                points=5, scans=1, axis='rt_min', events=events, excluded=excluded,
                interpretation='diagnostic_only_same_acquisition')
