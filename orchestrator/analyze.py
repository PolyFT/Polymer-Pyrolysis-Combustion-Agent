"""Bounded, offline qualitative screening. No remote services or untrusted plugins."""
import argparse
import csv
import json
import shutil
from pathlib import Path
import tempfile

from integrations.acquisition import digest, load_records, local
from integrations.qualitative import analyze_run, LIMITS
from orchestrator.control import fingerprint, snapshot_id, validate_answer_coverage


def analyze(case):
    root = case.resolve().parent
    cfg = json.loads(case.read_text(encoding='utf-8'))
    scope = cfg['scope']
    if scope not in ('synthetic', 'authorized_public'):
        raise ValueError('only synthetic or authorized_public cases')
    origin = 'synthetic' if scope=='synthetic' else 'measured'
    records = load_records(root, cfg.get('references', []))
    identities = {}
    index = set()
    for r in records:
        key = (r['kind'], r['id'])
        if r['kind'] not in ('IR', 'MS') or key in index or not r['id'] or not r['name']:
            raise ValueError('unique ID per reference modality required')
        identity = (r['name'], r.get('formula'))
        if identities.setdefault(r['id'], identity) != identity:
            raise ValueError('conflicting identities across methods')
        index.add(key)
    artifacts = [dict(artifact_id='manifest', content_sha256=digest(case)),
                 dict(artifact_id='references', content_sha256=fingerprint(records))]
    runs, coverage, hits = {}, [], {}
    for entry in cfg['runs']:
        rid = entry['id']
        if not isinstance(rid, str) or not rid or rid in runs:
            raise ValueError('unique run ID required')
        if not all(entry.get(k) for k in ('source','license','acquisition')):
            raise ValueError('source, license and acquisition required')
        path = local(root, entry['file'])
        sha = digest(path)
        if any(a['content_sha256']==sha for a in artifacts) or any(r.get('sha256')==sha for r in records):
            raise ValueError('repeated input or self-reference')
        artifacts.append(dict(artifact_id='scan/'+rid,content_sha256=sha))
        result = analyze_run(path, entry, records, origin, cfg.get('elements', []))
        runs[rid] = dict(metadata=entry, **result)
        supported = []
        for event in result['events']:
            if event['status'] != 'candidate':
                continue
            supported.append(event)
            for item in event['candidates']:
                hits.setdefault(item['id'], []).append(dict(run=rid, method=result['method'],
                    acquisition=entry['acquisition'], scan=event['scan'], position=event['position']))
        coverage.append(dict(subquestion_id=rid, status='partial' if supported else 'unresolved',
                            limitations=['screening_only', *result['flags']],
                            evidence_ids=['scan/'+rid]))
    validate_answer_coverage(list(runs), coverage, {a['artifact_id'] for a in artifacts})
    return dict(scope=scope, request_id=cfg['request_id'], question=cfg['question'],
                sample=cfg['sample'], elements=cfg.get('elements', []),
                snapshot=snapshot_id(cfg['request_id'], artifacts), artifacts=artifacts,
                limits=LIMITS, runs=runs, coverage=coverage,
                references=[{k:v for k,v in r.items() if k!='profile'} for r in records],
                candidate_index=hits, scientific_review='not_performed', accuracy=None)


MESSAGES = {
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


def render(report):
    kind = '模拟数据' if report['scope']=='synthetic' else '公开数据'
    lines = [f"# 逸出气体定性筛查（{kind}）", '', report['question'], '',
             '仅报告候选。相似度不代表概率，拟合系数不代表浓度。尚未经独立科学复核。', '',
             '## 各方法检出的共同候选', '']
    common = []
    for cid, hits in report['candidate_index'].items():
        modes = sorted({h['method'] for h in hits})
        if len(modes) >= 2:
            common.append(f"- {cid} 见于 " + '、'.join(modes))
    lines.extend(common or ['无共同候选。'])
    lines += ['', '按同一标识汇总，未合并不同工况的分数或校正释放时间。']
    for rid, run in report['runs'].items():
        lines += ['', f"## {rid} · {run['method']}", '',
                  f"可用参考谱 {run['compatible_count']} 条，排除 {len(run['excluded'])} 条。",
                  reasons(run['flags']), '',
                  f"| {'保留时间（min）' if run['axis']=='rt_min' else '温度（℃）'} | 强信号（{run['channel_unit']}） | 筛查结果 | 相对残差 | 待核查事项 |",
                  '|---:|---|---|---:|---|']
        for e in run['events']:
            signals = ', '.join(f'{v:g}' for v in e['observed'][:6])
            label = '未归属' if e['status']=='unresolved' else '、'.join(
                c['name'] for c in e['candidates'])
            resid = e['relative_residual']
            value = '—' if resid is None else f'{resid:.3g}'
            lines.append(f"| {e['position']:.4g} | {signals} | {label} | {value} | "
                         + reasons(e['flags']) + ' |')
    return '\n'.join(lines)+'\n'


def write_report(report, out):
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
    args = parser.parse_args()
    try:
        if args.demo:
            from cases.synthetic import make_demo
            with tempfile.TemporaryDirectory() as tmp:
                case = make_demo(Path(tmp))
                report = analyze(case)
                write_report(report, args.out)
                shutil.copytree(tmp, args.out/'inputs')
        else:
            report = analyze(args.case)
            write_report(report, args.out)
    except (ValueError, KeyError, OSError, TypeError, RuntimeError, IndexError) as e:
        parser.error(str(e))
    print(args.out/'report.md')


if __name__ == '__main__':
    main()
