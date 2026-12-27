"""Read-only reference snapshots. Database imports never receive a sample file."""
import json
import math
import re
from collections import defaultdict
from pathlib import Path

from integrations.acquisition import digest, load_records
from integrations.open_spectra import massbank

FIELDS = ('id','kind','name','aliases','formula','smiles','inchikey','inchi','cid',
          'record_id','source','release','license','authors','sha256','acquisition',
          'energy_ev','cell_temp_c','resolution_cm1','origin','pubchem_status','inchikey_source','acquisition_source')


def metadata(record):
    return {k:record[k] for k in FIELDS if k in record}


def read_catalog(path, scope):
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding='utf-8'))
    if scope not in ('synthetic','authorized_public') or data['scope'] != scope:
        raise ValueError('catalog and sample scope differ')
    if data.get('schema') != 'ppca.references.1' or not data.get('release'):
        raise ValueError('unknown or unversioned catalog')
    expected = 'synthetic' if scope=='synthetic' else 'measured'
    records = load_records(path.parent, data['records'])
    for r in records:
        if r.get('origin') != expected or not r.get('source') or not r.get('license'):
            raise ValueError('incompatible origin or missing provenance')
        if expected == 'measured' and (r.get('reviewed') is not True or
                not r.get('record_id') or not r.get('acquisition')):
            raise ValueError('reviewed record and acquisition required')
        r.setdefault('release', data['release'])
    return records


def lookup(records, field, value):
    return [metadata(r) for r in matching_records(records, field, value)]


def matching_records(records, field, value):
    """Exact identity search only. Preserve all isomers and source rows."""
    if field not in ('id','name','formula','inchikey','cid','record_id','smiles'):
        raise ValueError('unsupported identity field')
    if not isinstance(value,str) or not value.strip():
        raise ValueError('nonempty query required')
    value = value.strip()
    matches = []
    for r in records:
        if field == 'name':
            found = value.casefold() in {v.casefold() for v in [r['name'],*r.get('aliases',[])]}
        else:
            found = r.get(field) is not None and str(r[field]) == value
        if found:
            matches.append(r)
    return matches


def retention(records, cid, column=None, temp_c=None, index_type=None):
    """Compare only explicitly supplied matching conditions. No time-to-index conversion."""
    rows = []
    for r in records:
        if r['id'] != cid or not r.get('ri'):
            continue
        ri = r['ri']
        match = bool(column and temp_c is not None and index_type and
                     ri.get('column') == column and ri.get('temperature_c') == temp_c
                     and ri.get('type') == index_type)
        rows.append(dict(reference=metadata(r), ri=ri, conditions_match=match))
    return rows


def empa_record(path, sha):
    """Reviewed Empa GC-EI-TOF release profile. Restrict this importer to that schema."""
    item = massbank(path)
    if not item or digest(path) != sha or item['record_id'] != path.stem:
        raise ValueError('unverified MassBank source')
    f = item['metadata']
    tags = defaultdict(list)
    for group in ('AC$MASS_SPECTROMETRY','AC$CHROMATOGRAPHY'):
        for line in f[group]:
            key, val = line.split(maxsplit=1)
            tags[key].append(val)
    if (f['LICENSE'] != ['CC BY'] or f['AC$INSTRUMENT_TYPE'] != ['GC-EI-TOF']
            or tags['IONIZATION_ENERGY'] != ['70 eV'] or tags['ION_MODE'] != ['POSITIVE']
            or tags['COLUMN_TEMPERATURE'] != ['200 C'] or
            len(item['peaks']) != int(f['PK$NUM_PEAK'][0])):
        raise ValueError('unexpected conditions, license or peak count')
    cid, = [int(m[1]) for line in f['CH$LINK']
            if (m := re.fullmatch(r'PUBCHEM CID:(\d+)',line))]
    ri, = tags['KOVATS_RTI']
    column, = tags['COLUMN_NAME']
    if not math.isfinite(float(ri)):
        raise ValueError('invalid retention index')
    url = 'https://github.com/MassBank/MassBank-data/blob/2026.11/Empa_Air_Pollution/' + path.name
    return dict(id='CID'+str(cid), cid=cid, name=f['CH$NAME'][0], aliases=f['CH$NAME'][1:],
                formula=f['CH$FORMULA'][0], smiles=f['CH$SMILES'][0], inchi=f['CH$IUPAC'][0],
                kind='MS', phase='gas', origin='measured', reviewed=True, energy_ev=70,
                ms_level=1, ionization='EI', source=url, license='CC BY', authors=f['AUTHORS'],
                release='MassBank 2026.11', record_id=item['record_id'], sha256=sha,
                acquisition=(f.get('SP$LINK') or [item['record_id']])[0],
                ri=dict(type='KOVATS_RTI', index=float(ri), column=column, temperature_c=200),
                profile=item['peaks'])


def candidate_evidence(records, method, run, candidate_id):
    """Attach library metadata. Per-apex conflicts are reviewed before indexing."""
    kind = 'IR' if method == 'TG-FTIR' else 'MS'
    matches = [r for r in lookup(records, 'id', candidate_id) if r['kind'] == kind]
    if len(matches) != 1:
        raise ValueError('candidate needs exactly one reference for this modality')
    evidence = dict(reference=matches[0], retention=dict(status='not_applicable'))
    if method != 'Py-GC/MS':
        return evidence
    gc = run.get('chromatography', {})
    conditions = (gc.get('column'), gc.get('temperature_c'), gc.get('index_type'))
    options = [r for r in retention(records, candidate_id, *conditions)
               if r['reference']['kind'] == 'MS']
    if not options:
        evidence['retention'] = dict(status='no_record')
    else:
        row, = options
        if not conditions[0] or conditions[1] is None or not conditions[2]:
            status = 'missing_conditions'
        else:
            status = 'conditions_match' if row['conditions_match'] else 'conditions_differ'
        evidence['retention'] = dict(status=status, reference_index=row['ri'])
    return evidence


def peak_indices(run, events):
    """Bind supplied indices to detected GC apex scans without deriving them from time."""
    config = run.get('chromatography', {})
    if not isinstance(config, dict):
        raise ValueError('invalid chromatography metadata')
    if 'observations' not in config:
        return {}
    observations = config['observations']
    if not isinstance(observations, list):
        raise ValueError('expected a list of retention observations')
    def number(v):
        return type(v) in (int, float) and math.isfinite(v)
    def label(v):
        return isinstance(v, str) and bool(v.strip())
    if 'tolerance' in config and (not number(config['tolerance']) or config['tolerance'] <= 0
                                  or not label(config.get('tolerance_source'))):
        raise ValueError('positive RI tolerance and its source required')
    for key in ('column', 'index_type'):
        if config.get(key) is not None and not label(config[key]):
            raise ValueError('invalid RI condition')
    if config.get('temperature_c') is not None and not number(config['temperature_c']):
        raise ValueError('invalid RI temperature')
    scans = {e['scan'] for e in events}
    result = {}
    for obs in observations:
        if not isinstance(obs, dict) or type(obs.get('scan')) is not int:
            raise ValueError('integer RI scan required')
        if obs['scan'] not in scans or obs['scan'] in result:
            raise ValueError('missing or duplicate RI apex')
        if not number(obs.get('index')) or not label(obs.get('source')):
            raise ValueError('finite RI observation and its source required')
        result[obs['scan']] = obs
    return result


def compare_index(obs, config, ref):
    """Only apply a supplied method-specific conflict limit to comparable indices."""
    ri = ref.get('ri')
    check = dict(candidate=ref['id'], reference=ref.get('record_id', ref['id']),
                 observed=obs['index'], source=obs['source'])
    if not ri:
        return dict(check, status='no_record')
    conditions = (config.get('column'), config.get('temperature_c'), config.get('index_type'))
    if None in conditions:
        return dict(check, status='missing_conditions')
    if not retention([ref], ref['id'], *conditions)[0]['conditions_match']:
        return dict(check, status='conditions_differ')
    value = ri.get('index')
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('invalid reference index')
    delta = abs(obs['index']-value)
    check.update(reference_index=value, absolute_difference=delta)
    if 'tolerance' not in config:
        return dict(check, status='no_tolerance')
    return dict(check, tolerance=config['tolerance'], tolerance_source=config['tolerance_source'],
                status='conflict' if delta > config['tolerance'] else 'within_tolerance')


def review_indices(events, run, records):
    observations = peak_indices(run, events)
    if not observations:
        return
    refs = {r['id']:r for r in records if r['kind']=='MS'}
    for event in events:
        obs = observations.get(event['scan'])
        if obs is None:
            continue
        if not event['candidates']:
            event['ri_check'] = dict(status='no_spectral_candidate', observed=obs['index'],
                                     source=obs['source'])
            continue
        candidate, = event['candidates']
        check = compare_index(obs, run['chromatography'], refs[candidate['id']])
        event['ri_check'] = check
        if check['status']=='conflict':
            event['status'] = 'unresolved'
            event['flags'].append('retention_conflict')
