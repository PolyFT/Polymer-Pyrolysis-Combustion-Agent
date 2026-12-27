"""Bounded, offline qualitative screening. No remote services or untrusted plugins."""
import argparse
import csv
import json
import shutil
from pathlib import Path
import tempfile

from integrations.acquisition import digest, load_records, local
from integrations.qualitative import analyze_run, LIMITS
from integrations.paper_methods import METHODS
from integrations.catalog import candidate_evidence, read_catalog
from orchestrator.control import fingerprint, snapshot_id, validate_answer_coverage
from orchestrator.report_output import publish_directory


def read_case(case, catalog=None):
    root = case.resolve().parent
    cfg = json.loads(case.read_text(encoding='utf-8'))
    scope = cfg['scope']
    if scope not in ('synthetic', 'authorized_public'):
        raise ValueError('only synthetic or authorized_public cases')
    if catalog is not None and cfg.get('references'):
        raise ValueError('do not mix a catalog with sample-specific references')
    records = (read_catalog(catalog, scope) if catalog is not None else
               load_records(root, cfg.get('references', [])))
    identities = {}
    index = set()
    keys = {}
    for r in records:
        key = (r['kind'], r['id'])
        if r['kind'] not in ('IR', 'MS') or key in index or not r['id'] or not r['name']:
            raise ValueError('unique ID per reference modality required')
        identity = (r['name'], r.get('formula'))
        if identities.setdefault(r['id'], identity) != identity:
            raise ValueError('conflicting identities across methods')
        for field in ('inchikey','inchi','cid'):
            value = r.get(field)
            if value is not None and keys.setdefault((r['id'],field), str(value)) != str(value):
                raise ValueError('conflicting structure identifier: '+field)
        index.add(key)
    artifacts = [dict(artifact_id='manifest', content_sha256=digest(case)),
                 dict(artifact_id='references', content_sha256=fingerprint(records))]
    if catalog is not None:
        artifacts.append(dict(artifact_id='catalog',content_sha256=digest(catalog)))
    paths = {}
    for entry in cfg['runs']:
        rid = entry['id']
        if not isinstance(rid, str) or not rid or rid in paths:
            raise ValueError('unique run ID required')
        if not all(entry.get(k) for k in ('source','license','acquisition')):
            raise ValueError('source, license and acquisition required')
        path = local(root, entry['file'])
        sha = digest(path)
        if any(a['content_sha256']==sha for a in artifacts) or any(r.get('sha256')==sha for r in records):
            raise ValueError('repeated input or self-reference')
        artifacts.append(dict(artifact_id='scan/'+rid,content_sha256=sha))
        paths[rid] = path
    if not paths:
        raise ValueError('at least one run required')
    return cfg, paths, records, artifacts


def analyze(case, catalog=None):
    cfg, paths, records, artifacts = read_case(case, catalog)
    scope = cfg['scope']
    origin = 'synthetic' if scope=='synthetic' else 'measured'
    runs, coverage, hits = {}, [], {}
    evidence = {}
    for entry in cfg['runs']:
        rid = entry['id']
        result = analyze_run(paths[rid], entry, records, origin, cfg.get('elements', []))
        runs[rid] = dict(metadata=entry, **result)
        supported = []
        for event in result['events']:
            if event['status'] != 'candidate':
                continue
            supported.append(event)
            for item in event['candidates']:
                cid = item['id']
                by_id = evidence.setdefault(rid, {})
                if cid not in by_id:
                    by_id[cid] = candidate_evidence(records, result['method'], entry, cid)
                hits.setdefault(cid, []).append(dict(run=rid, method=result['method'],
                    acquisition=entry['acquisition'], scan=event['scan'], position=event['position'],
                    name=item['name'], channels=item['channels'], cosine=item['cosine']))
        coverage.append(dict(subquestion_id=rid, status='partial' if supported else 'unresolved',
                            limitations=['screening_only', *result['flags']],
                            evidence_ids=['scan/'+rid]))
    validate_answer_coverage(list(runs), coverage, {a['artifact_id'] for a in artifacts})
    # Reject stale provenance if any bound input changed during the run.
    if read_case(case, catalog)[3] != artifacts:
        raise ValueError('inputs changed during analysis')
    return dict(scope=scope, request_id=cfg['request_id'], question=cfg['question'],
                sample=cfg['sample'], elements=cfg.get('elements', []),
                snapshot=snapshot_id(cfg['request_id'], artifacts), artifacts=artifacts,
                retrieval='catalog' if catalog is not None else 'inline',
                method_catalog=METHODS, limits=LIMITS, runs=runs, coverage=coverage,
                references=[{k:v for k,v in r.items() if k!='profile'} for r in records],
                evidence=evidence, candidate_index=hits, scientific_review='not_performed', accuracy=None)


MESSAGES = {
    'retention_conflict': '实测保留指数与参考值之差超过所给容差，保留未知',
    'weak_ei_weighted_match': 'EI 加权匹配得分偏低，需核对高质量数碎片和同系物',
    'source_tic_disagreement': '原始总离子流与谱图加和存在超过 1% 的偏差，需复核峰数',
    'peaks_only': '仅提取保留时间与离子信号，未执行物质归属',
    'repeated_gc_reference': '同次色谱中多个峰匹配同一参考谱，需核对保留信息和共洗脱',
    'rank_conflict': '谱图排序有分歧或出现并列，保留备选',
    'undefined_secondary_metric': '复核指标无有效值',
    'no_resolved_peak': '未检出可解析峰', 'signal_at_boundary': '记录边界存在信号',
    'no_compatible_reference': '无相容参考谱', 'no_features': '有效特征不足',
    'no_overlap': '与库谱无明显重叠', 'low_similarity_or_coelution': '相似度低或共洗脱',
    'ambiguous_library_hits': '多个库谱得分接近', 'indistinguishable_profiles': '参考谱难以区分',
    'insufficient_features': '独立特征不足', 'check_element_sources': '需核对元素来源',
    'unexplained_series_signal': '全程拟合仍有明显未解释信号',
    'large_residual': '拟合残差大', 'no_supported_component': '未找到充分支持的组分',
    'series_fit_not_identifiable': '无法分离全程序列', 'too_many_overlapping_references': '匹配库谱过多'
}


def reasons(flags):
    return '、'.join(MESSAGES.get(x, x) for x in flags)


def ri_note(check):
    if not check:
        return ''
    labels = {'no_record':'参考谱无保留指数', 'missing_conditions':'缺少比较条件',
              'conditions_differ':'条件不符，跳过比较', 'no_tolerance':'未提供容差，仅列出差值',
              'no_spectral_candidate':'无可复核的谱图候选', 'conflict':'超出容差',
              'within_tolerance':'在容差内，仍需谱图支持'}
    msg = f"，保留指数 {check['observed']:g}"
    if 'reference_index' in check:
        msg += f"，库值 {check['reference_index']:g}，绝对差 {check['absolute_difference']:g}"
    if 'tolerance' in check:
        msg += f"，容差 {check['tolerance']:g}"
    return msg+'，'+labels[check['status']]


def evidence_table(report):
    if not report['evidence']:
        return []
    lines = ['', '## 从候选追溯到参考谱', '',
             '| 记录 | 候选 ID | 参考谱 | 分子式 | PubChem CID | 结构核对 | 保留指数条件 |',
             '|---|---|---|---|---|---|---|']
    statuses = {'not_applicable':'不适用', 'no_record':'无记录',
                'missing_conditions':'缺少工况', 'conditions_match':'条件一致',
                'conditions_differ':'条件不符'}
    for rid, entries in report['evidence'].items():
        for cid, evidence in entries.items():
            row = evidence['reference']
            ri = evidence['retention']
            label = statuses[ri['status']]
            if ri['status'] == 'conditions_match':
                label += f"（库值 {ri['reference_index']['index']:g}）"
            check = {'matched':'分子式和 InChI 一致', 'missing':'未返回记录',
                     'unavailable':'未连接'}.get(row.get('pubchem_status'), '未核对')
            lines.append(f"| {rid} | {cid} | {row.get('record_id',cid)} | "
                         f"{row.get('formula') or '—'} | {row.get('cid') or '—'} | {check} | {label} |")
    return lines + ['', '仅比较条件一致的实测保留指数与库值。未用保留时间推算指数，也未据此确认结构。']


def render(report):
    kind = '模拟数据' if report['scope']=='synthetic' else '公开数据'
    lines = [f"# 逸出气体定性筛查（{kind}）", '', report['question'], '',
             '仅报告候选。相似度不代表概率，拟合系数不代表浓度。尚未经独立科学复核。', '',
             '## 候选物质与依据', '']
    if report['retrieval']=='catalog':
        lines.extend([f"本次从独立参考库检索 {len(report['references'])} 条记录。样品文件未指定候选。", ''])
    for cid, hits in report['candidate_index'].items():
        modes = sorted({h['method'] for h in hits})
        lines.append(f"- {hits[0]['name']}（{cid}）见于 " + '、'.join(modes))
    if not report['candidate_index']:
        lines.append('现有证据不足以给出候选。')
    lines += ['', '同一谱图的多种算法共享观测依据。不同工况分别保留，不进行投票或分数平均。']
    used = set()
    for rid, run in report['runs'].items():
        lines += ['', f"## {rid} · {run['method']}", '',
                  f"可用参考谱 {run['compatible_count']} 条，排除 {len(run['excluded'])} 条。",
                  reasons(run['flags'])]
        if run['series_fit']:
            fit = run['series_fit']
            if fit['backend'].startswith('pymcr.'):
                used.add('tg_nnls')
            lines += [f"全温程拟合采用 {fit['backend']}，相对残差 {fit['relative_residual']:.3g}。"]
        if run['method'] == 'TG-MS':
            lines.append('各离子流联合拟合。单谱检索分数仅供参考。')
        lines += ['',
                  f"| {'保留时间（min）' if run['axis']=='rt_min' else '温度（℃）'} | 强信号（{run['channel_unit']}） | 筛查结果 | 余弦首选 | 论文方法前两项 | 相对残差 | 待核查事项 |",
                  '|---:|---|---|---|---|---:|---|']
        for e in run['events']:
            signals = ', '.join(f'{v:g}' for v in e['observed'][:6])
            label = '未归属' if e['status']=='unresolved' else '、'.join(
                c['name'] for c in e['candidates'])
            resid = e['relative_residual']
            value = '—' if resid is None else f'{resid:.3g}'
            base = '、'.join(f"{m['id']} {m['cosine']:.3f}" for m in e['matches'][:1]) or '—'
            other = '—'
            if 'paper_search' in e:
                search = e['paper_search']
                used.add(search['method'])
                other = '、'.join(f"{m['id']} {m['score']:.3f}" for m in search['hits'][:2]) or '—'
            if 'no_overlap' in e['flags']:
                base, other = '—', '—'
            lines.append(f"| {e['position']:.4g} | {signals} | {label} | {base} | {other} | {value} | "
                         + (reasons(e['flags']) + ri_note(e.get('ri_check'))).lstrip('，') + ' |')
    lines.extend(evidence_table(report))
    if used:
        lines += ['', '## 采用的论文方法', '']
    for key in sorted(used):
        doi = report['method_catalog'][key]['doi']
        desc = {'ei_weighted':'EI 加权归一化点积平方（公式实现）',
                'ftir_correlation':'红外 Pearson 相关系数（公式实现，混合谱仅供对照）',
                'tg_nnls':'pyMCR 非负最小二乘回归（原代码，参考谱固定）'}[key]
        lines.append(f'- [{desc}](https://doi.org/{doi.replace("(", "%28").replace(")", "%29")})')
    return '\n'.join(lines)+'\n'


def write_report(report, out):
    publish_directory(out, lambda stage: _write_report(report, stage))


def _write_report(report, out):
    out.mkdir(parents=True, exist_ok=False)
    (out/'report.json').write_text(json.dumps(report, ensure_ascii=False, allow_nan=False,
                                              indent=2), encoding='utf-8')
    (out/'report.md').write_text(render(report), encoding='utf-8')
    with (out/'profiles.csv').open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['scope','run','axis','position','signal','value'])
        for rid, run in report['runs'].items():
            for name, values in [('trace',run['trace']), *run['profiles'].items()]:
                for t, value in zip(run['positions'], values):
                    writer.writerow([report['scope'], 'run/'+rid, run['axis'], t, 'signal/'+name, value])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument('--case', type=Path)
    src.add_argument('--demo', action='store_true')
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--catalog',type=Path)
    args = parser.parse_args()
    if args.demo and args.catalog:
        parser.error('demo supplies its own synthetic catalog')
    try:
        if args.demo:
            from cases.synthetic import catalog_demo
            with tempfile.TemporaryDirectory() as tmp:
                case, catalog = catalog_demo(Path(tmp))
                report = analyze(case, catalog)
                def build(stage):
                    _write_report(report, stage)
                    shutil.copytree(tmp, stage/'inputs')
                publish_directory(args.out, build)
        else:
            report = analyze(args.case, args.catalog)
            write_report(report, args.out)
    except (ValueError, KeyError, OSError, TypeError, RuntimeError, IndexError) as e:
        parser.error(str(e))
    print(args.out/'report.md')


if __name__ == '__main__':
    main()
