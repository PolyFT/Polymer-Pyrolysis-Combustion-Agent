"""Offline qualitative assistant. All paths are bound by the operator, never by prose."""
import argparse
from importlib.util import find_spec
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from integrations.acquisition import digest, read_run
from integrations.catalog import review_indices, candidate_evidence, matching_records, metadata, read_catalog
from orchestrator.analyze import read_case, write_report, reasons, ri_note
from orchestrator.control import decide, fingerprint, snapshot_id
from orchestrator.followup import followup, qwen
from orchestrator.planner import build_plan
from orchestrator.report_output import publish_directory

MODES = {'Py-GC/MS': r'gc[\s/-]*ms|色谱|气质', 'TG-FTIR': r'ft[\s-]*ir|红外',
         'TG-MS': r'tg[\s/-]*ms|热重质谱'}
FIELDS = {'分子式':'formula', '名称':'name', '编号':'id', 'cid':'cid',
          'inchikey':'inchikey', 'formula':'formula', 'name':'name', 'id':'id'}


def route(question):
    q = question.strip()
    if not q or len(q) > 500:
        raise ValueError('请提供 1 至 500 字的定性筛查问题')
    match = re.fullmatch(r'(?:查找|查询|查库|查|检索|lookup)?\s*(分子式|名称|编号|cid|inchikey|formula|name|id)'
                         r'(?:\s*[：:=]\s*|\s+|为)(.+?)[？?。]?', q, re.I)
    if match:
        return dict(intent='lookup', field=FIELDS[match[1].lower()], value=match[2].strip())
    if re.search(r'浓度|定量|含量|机理|机制|反应路径|百分比|quantif|concentration|mechanism|排除|不要|不分析|除外', q, re.I):
        raise ValueError('请将问题限定为定性筛查、未归属信号或参考库查询，直接写明需要分析的仪器')
    modes = [m for m, pat in MODES.items() if re.search(pat, q, re.I)]
    focus = bool(re.search(r'未归属|未知|未识别|未解释|unresolved|unknown', q, re.I))
    if not (focus or re.search(r'分析|解析|筛查|鉴定|识别|组分|候选|产物|归属|screen|identify|analy[sz]e', q, re.I)):
        raise ValueError('未识别任务。可输入“筛查所有组分”“分析 TG-MS 未归属峰”或“查分子式 C2H2Cl2”')
    return dict(intent='screen', methods=modes, focus='unknowns' if focus else 'candidates')


def search(question, request, catalogs):
    """Exact lookup across versioned snapshots. Preserve all provenance and isomers."""
    sources, results, scope = [], [], None
    indexed = {}
    for path in catalogs:
        sha = digest(path)
        kind = json.loads(path.read_text(encoding='utf8'))['scope']
        if scope is not None and kind != scope:
            raise ValueError('cannot mix synthetic and measured catalogs')
        scope = kind
        rows = read_catalog(path, scope)
        found = matching_records(rows, request['field'], request['value'])
        if digest(path) != sha:
            raise ValueError('catalog changed during lookup')
        if sha in sources:
            continue
        sources.append(sha)
        for record in found:
            row = metadata(record)
            # A compound, formula or acquisition alone does not identify a spectrum.
            key = tuple(row.get(k) for k in ('source','release','kind','record_id','acquisition','sha256'))
            trusted = (scope == 'authorized_public' and all(isinstance(v,str) and v for v in key)
                       and re.fullmatch('[a-fA-F0-9]{64}',key[-1]))
            if trusted and key in indexed:
                previous, original = indexed[key]
                # Compare the actual profile and experimental fields as well as
                # the supplied raw hash. Annotations may be absent on older rows.
                for field in original.keys() & record.keys():
                    if original[field] != record[field] and field not in ('pubchem_status','inchikey_source'):
                        raise ValueError('conflicting reference: '+row['record_id'])
                original.update(record)
                for field, value in row.items():
                    previous.setdefault(field, value)
                if sha not in previous['catalog_sha256s']:
                    previous['catalog_sha256s'].append(sha)
                continue
            item = dict(catalog_sha256=sha, catalog_sha256s=[sha], **row)
            results.append(item)
            if trusted:
                indexed[key] = (item, record.copy())
    if not sources:
        raise ValueError('查询需要参考库')
    return dict(question=question, scope=scope, route=request, catalogs=sources,
                records=results, identification_performed=False, accuracy=None)


def assess(report):
    claims, unknowns, alerts = {}, [], []
    for rid, run in report['runs'].items():
        for flag in run['flags']:
            alerts.append(dict(run=rid, reason=flag))
        for e in run['events']:
            src = dict(run=rid, scan=e['scan'], method=run['method'], position=e['position'],
                       axis=run['axis'], acquisition=run['metadata']['acquisition'],
                       artifact_id='scan/'+rid)
            if 'ri_check' in e:
                src['ri_check'] = e['ri_check']
            if e['status'] == 'unresolved':
                unknowns.append(dict(**src, flags=e['flags'], observed=e['observed']))
                continue
            for c in e['candidates']:
                cid = c['id']
                ref = report['evidence'][rid][cid]['reference']
                claims.setdefault(cid, []).append(dict(**src, channels=c['channels'],
                    reference=ref.get('record_id', cid), source=ref['source']))
    return dict(request_id=report['request_id'], snapshot_id=report['snapshot'],
                decision='partial_with_unknowns' if unknowns or alerts or not claims else 'ready_for_review',
                claims=claims, unresolved=unknowns, alerts=alerts,
                repeated_acquisitions={cid:len(hits)-len({h['acquisition'] for h in hits})
                                       for cid,hits in claims.items()})


def check(report, assessment, rows):
    """Cross-check source records, event positions and claims. No scientific sign-off."""
    if (snapshot_id(report['request_id'], report['artifacts']) != report['snapshot']
            or assessment != assess(report) or report['accuracy'] is not None):
        raise ValueError('stale assessment or unsupported metric')
    expected = {}
    for rid, run in report['runs'].items():
        if run['method']=='Py-GC/MS':
            replay = [dict(scan=e['scan'], candidates=e['candidates'], flags=[]) for e in run['events']]
            review_indices(replay, run['metadata'], rows)
            for event, expected_event in zip(run['events'], replay):
                if (event.get('ri_check') != expected_event.get('ri_check')
                        or ('retention_conflict' in event['flags']) != bool(expected_event['flags'])):
                    raise ValueError('retention review mismatch')
        for e in run['events']:
            if e['position'] != run['positions'][e['scan']]:
                raise ValueError('event position mismatch')
            if e['status'] == 'unresolved':
                continue
            if e['status'] != 'candidate' or e['flags'] or not e['candidates']:
                raise ValueError('invalid supported event')
            for c in e['candidates']:
                cid = c['id']
                record = candidate_evidence(rows, run['method'], run['metadata'], cid)
                if (report['evidence'][rid][cid] != record or record['reference']['name'] != c['name']
                        or record['reference'].get('formula') != c.get('formula')):
                    raise ValueError('reference mismatch')
                expected.setdefault(cid, []).append(dict(run=rid, method=run['method'],
                    acquisition=run['metadata']['acquisition'], scan=e['scan'], position=e['position'],
                    name=c['name'], channels=c['channels'], cosine=c['cosine']))
    if expected != report['candidate_index']:
        raise ValueError('candidate index mismatch')
    return dict(request_id=report['request_id'], snapshot_id=report['snapshot'],
                assessment_digest=fingerprint(assessment), decision='partial',
                scope='automated_consistency_only', scientific_review='not_performed')


def execute(question, case, catalog, expanded=None, budget=1, model=None, *, deepseek=False):
    request = route(question)
    if request['intent']=='lookup':
        return search(question, request, [p for p in (catalog, expanded) if p is not None])
    if not case or not catalog:
        raise ValueError('筛查需要 case.json 与参考库')
    cfg, paths, _, original = read_case(case, catalog)
    modes = {rid:read_run(p)[0] for rid,p in paths.items()}
    wanted = set(request['methods'] or modes.values())
    if wanted - set(modes.values()):
        raise ValueError('缺少数据 '+', '.join(sorted(wanted - set(modes.values()))))
    intent = ('multimodal_spectra' if 'TG-FTIR' in wanted and len(wanted)>1 else
              'ir_spectrum' if 'TG-FTIR' in wanted else 'ms_spectrum')
    plan = build_plan(dict(request_id=cfg['request_id'], question=question,
                           branches=[dict(branch_id='case', intent=intent)]))
    selected = [r for r in cfg['runs'] if modes[r['id']] in wanted]
    with TemporaryDirectory() as d:
        temp = Path(d)
        subset = []
        for i, entry in enumerate(selected):
            src = paths[entry['id']]
            dest = temp / (str(i)+src.suffix)
            shutil.copyfile(src, dest)
            if digest(dest) != next(a['content_sha256'] for a in original
                                    if a['artifact_id']=='scan/'+entry['id']):
                raise ValueError('scan changed during staging')
            subset.append(dict(entry, file=dest.name))
        bound = temp/'case.json'
        bound.write_text(json.dumps(dict(cfg, runs=subset, question=question),
                                    ensure_ascii=False), encoding='utf8')
        if model and deepseek:
            raise ValueError('select only one model')
        if deepseek:
            from orchestrator.deepseek_policy import choose as chooser
        else:
            chooser = qwen(model) if model else None
        first, final, trace = followup(bound, catalog, expanded, chooser, budget=budget,
                                       gc_available=find_spec("pyms") is not None)
        if model or deepseek:
            provider = 'deepseek' if deepseek else 'qwen'
            trace['requested_policy'] = provider
            if trace['invoked']:
                trace['decision_policy'] = provider
            for step in trace.get('rounds', [trace]):
                step['decision_policy'] = provider if step['invoked'] else 'not_invoked'
        active = expanded if any(s['action']=='expand_catalog' for s in trace.get('rounds',[trace])) else catalog
        _, _, rows, artifacts = read_case(bound, active)
        if (artifacts != final['artifacts'] or read_case(case, catalog)[3] != original
                or trace['after'] != final['snapshot'] or trace['before'] != first['snapshot']):
            raise ValueError('input or trace changed')
    assessment = assess(final)
    review = check(final, assessment, rows)
    decision = decide(final['request_id'], final['snapshot'], assessment, review)
    if decision['action'] != 'answer_partial':
        raise ValueError('review gate refused publication')
    actions = {'ir':'TG-FTIR', 'ms':'EI-MS', 'structure':'candidate_evidence',
               'assessment':'assess', 'review':'check', 'chief':'answer_partial'}
    execution = [dict(node=n['node_id'], operation=actions.get(n['role']),
                      status='skipped' if n['role'] not in actions else 'partial' if
                      n['role'] in ('structure','assessment','review','chief') else 'executed')
                 for n in plan['nodes']]
    return dict(question=question, scope=final['scope'], route=request, original_artifacts=original,
                plan=plan, execution=execution, initial=first, final=final, trace=trace,
                assessment=assessment, review=review, decision=decision, accuracy=None)


def summary(result):
    label = '模拟数据' if result['scope']=='synthetic' else '公开数据'
    lines = [f'# {label} · {result["question"]}', '']
    if 'records' in result:
        lines.append('参考库检索结果，仅列记录，未鉴定样品。')
        for r in result['records']:
            lines.append(f"- {r['name']} · {r.get('formula') or '—'} · {r['id']} · "
                         f"{r.get('record_id', r['id'])} · {r['release']} · {r['license']}")
        if not result['records']:
            lines.append('无匹配记录。')
        return '\n'.join(lines)
    a, report = result['assessment'], result['final']
    labels = [hits[0]['name'] for hits in report['candidate_index'].values()]
    candidates = '候选组分为' + '、'.join(labels) if labels else '没有足够证据提出候选组分'
    unknown = [f"未归属信号共 {len(a['unresolved'])} 处。"]
    for item in a['unresolved']:
        unit = 'min' if item['axis']=='rt_min' else '℃'
        unknown.append(f"- {item['method']}（{item['run']}）{item['position']:g} {unit}，"
                       f"扫描 {item['scan']}，{reasons(item['flags'])}"+ri_note(item.get('ri_check')))
    lines += unknown + ['',candidates] if result['route']['focus']=='unknowns' else [candidates,''] + unknown
    for alert in a['alerts']:
        lines.append(alert['run']+' · '+reasons([alert['reason']]))
    skipped = {rid for step in result['trace'].get('rounds',[result['trace']])
               for rid in step.get('unavailable_gc_reviews', [])}
    if skipped:
        lines.append('未安装 PyMassSpec，以下记录未做离子峰复查：'+'、'.join(sorted(skipped)))
    lines.extend(['', '候选的各项证据按采集记录分别保留，未做跨仪器时序校正。',
                  '已核对候选索引、参考记录及扫描位置。未做独立科学复核、浓度推算或鉴定准确率评估。'])
    return '\n'.join(lines)


def save(result, out):
    def write(folder):
        folder.mkdir()
        (folder/'answer.md').write_text(summary(result)+'\n', encoding='utf8')
        (folder/'task.json').write_text(json.dumps(result, ensure_ascii=False, allow_nan=False,
                                                  indent=2), encoding='utf8')
        if 'final' in result:
            for k in ('initial','final'):
                write_report(result[k],folder/k)
    publish_directory(out, write)


def demo(root):
    from cases.synthetic import catalog_demo
    case, full = catalog_demo(root)
    short = root/'short.json'
    lib = json.loads(full.read_text(encoding='utf8'))
    lib['records'] = [row for row in lib['records'] if row['id'] != 'A']
    short.write_text(json.dumps(lib), encoding='utf8')
    return case, short, full


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ('case','catalog','expanded','model'):
        p.add_argument('--'+flag, type=Path)
    p.add_argument('--deepseek', action='store_true', help='Opt in to sending decision counts only to DeepSeek')
    p.add_argument('--ask', default='分析所有组分和未归属信号')
    p.add_argument('--demo', action='store_true')
    p.add_argument('--budget', type=int, choices=range(1,9), default=1)
    p.add_argument('--out', required=True, type=Path)
    args = p.parse_args()
    if args.demo and (args.case or args.catalog or args.expanded):
        p.error('demo supplies its own inputs')
    try:
        with TemporaryDirectory() as d:
            files = demo(Path(d)) if args.demo else (args.case,args.catalog,args.expanded)
            result = execute(args.ask,*files,budget=args.budget,model=args.model,deepseek=args.deepseek)
            save(result,args.out)
            print(summary(result))
    except (ValueError, KeyError, OSError, TypeError, RuntimeError, ImportError, IndexError) as exc:
        p.error(str(exc))


if __name__ == '__main__':
    main()
