"""Read-only shopping archive and issue checks, frozen with the original evidence.

Seasonal comparisons describe the saved query, never invalidate a text reaction.
No API client, new collection, fitted forecast, or automatic causal attribution.
"""
import calendar
import csv
import json
import math
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from statistics import median

from trend_poc.review import digest

VERSION = 'stored-context-v1'
QUESTION_IDS = ('Q12', 'Q13')
ROOT = Path(__file__).resolve().parents[2]
# Categories already verified by the existing collector, not guessed API codes.
CATEGORIES = {'50000000':'clothing','50000167':'tops.tshirt','50000169':'tops.tshirt'}
NOTE = '네이버 상대 클릭 지수의 보조 비교입니다. 원문의 반응·작성자 비중 및 구매량과 합산하지 않습니다. 계절·행사 관련성만으로 확인된 반응을 기각하지 않습니다.'
CUES = {'promotion': r'광고|협찬|할인|세일|쿠폰|블랙\s*프라이데이|블프',
        'event': r'패션\s*위크|팝업|페스티벌|축제|콜라보|협업|신상|출시',
        'season': r'겨울|여름|가을|봄|한파|장마|휴가|개강|크리스마스|연말'}


def excluded_source(row):
    text = str(row.get('source', row.get('source_id', ''))).lower() + ' ' + row.get('url', '').lower()
    return any(x in text for x in ('fanplus', 'fanmaum', '팬플러스', '팬마음'))


def normalized(text):
    return re.sub(r'\s+', '', text).casefold()


def utc(text):
    value=datetime.fromisoformat(text.replace('Z','+00:00'))
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@lru_cache(maxsize=4)
def _archive(files):
    groups = {}; rejected = 0
    for name, _, _ in files:
        with Path(name).open(encoding='utf-8-sig', newline='') as stream:
            for line, row in enumerate(csv.DictReader(stream), 2):
                try:
                    m = json.loads(row['metadata'])
                    if not isinstance(m,dict):raise ValueError('invalid_metadata')
                    if row['channel'] != 'naver_shopping' or row['metric_type'] != 'click_index' or m.get('kind') != 'keyword':
                        continue
                    unit = m['time_unit']; day = date.fromisoformat(row['observed_at'][:10])
                    value = float(row['metric_value'])
                    if unit not in ('date', 'week', 'month') or not math.isfinite(value) or not 0 <= value <= 100:
                        raise ValueError('invalid_point')
                    if not row.get('run_id') or not m.get('query_start') or not m.get('query_end') or not m.get('category_code'):
                        raise ValueError('unknown_normalization_scope')
                    if m['category_code'] not in CATEGORIES:raise ValueError('unverified_category')
                    utc(row['collected_at'])
                    if not isinstance(m.get('params'),list) or len(m['params'])!=1 or not isinstance(m['params'][0],str) or not m['params'][0]:
                        raise ValueError('unknown_actual_search_term')
                    if not m['query_start']<=str(day)<=m['query_end'] or unit=='month' and day.day!=1:
                        raise ValueError('point_outside_request')
                    # Separate requests, categories and demographic slices never share a scale.
                    key = digest([row['run_id'], row['keyword_raw'], row.get('entity', ''), m])
                    g = groups.setdefault(key, dict(id='naver-'+key[:20], query=m['params'][0], metadata=m,
                        entity=row.get('entity', ''), run_id=row['run_id'], points={}, conflict=False, collected_at=row['collected_at']))
                    if str(day) in g['points'] and g['points'][str(day)]['value'] != value:
                        g['conflict'] = True
                    g['points'][str(day)] = dict(date=str(day), value=value, file=Path(name).name, line=line)
                    g['collected_at'] = max(g['collected_at'], row['collected_at'],key=utc)
                except (KeyError, TypeError, ValueError):
                    rejected += 1
    return list(groups.values()), rejected


def archive():
    root = Path(os.environ.get('VERIFICATION_NAVER_ARCHIVE', ROOT/'data/snapshots/naver_shopping'))
    files = tuple((str(p.resolve()), p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(root.glob('*.csv')))
    return _archive(files)


def bucket_end(day, unit):
    return day + timedelta(days=7 if unit == 'week' else calendar.monthrange(day.year, day.month)[1] if unit == 'month' else 1)


def window(group, start, end):
    """Require whole saved buckets and complete daily coverage; never fill gaps."""
    start = date.fromisoformat(start); stop = date.fromisoformat(end) + timedelta(days=1)
    points = []; covered = set(); total = 0; bucket_days = 0
    for p in group['points'].values():
        day = date.fromisoformat(p['date']); last = bucket_end(day, group['metadata']['time_unit'])
        if start <= day and last <= stop:
            points.append(p); weight = (last-day).days; total += p['value']*weight; bucket_days += weight
            covered.update(day+timedelta(days=i) for i in range(weight))
    complete = len(covered) == (stop-start).days and bucket_days==len(covered) and bool(covered) and not group['conflict']
    return dict(start=str(start), end=end, complete=complete, covered_days=len(covered),
                expected_days=(stop-start).days, mean=round(total/len(covered),10) if complete else None,
                point_dates=sorted(p['date'] for p in points))


def shifted(w, years, unit):
    def shift(text):
        d = date.fromisoformat(text)
        if unit == 'week': return str(d-timedelta(days=364*years))
        return str(d.replace(year=d.year-years, day=min(d.day, calendar.monthrange(d.year-years,d.month)[1])))
    return dict(start=shift(w['start']), end=shift(w['end']))


def compare(group, periods):
    p = window(group, **{k:periods['previous'][k] for k in ('start','end')})
    c = window(group, **{k:periods['current'][k] for k in ('start','end')})
    delta = round(c['mean']-p['mean'],10) if p['complete'] and c['complete'] and p['expected_days']==c['expected_days'] else None
    history = []
    for years in (1,2,3):
        old = [window(group, **shifted(periods[n], years, group['metadata']['time_unit'])) for n in ('previous','current')]
        if all(x['complete'] for x in old) and old[0]['expected_days']==old[1]['expected_days']:
            history.append(dict(years_ago=years, previous=old[0], current=old[1], delta=round(old[1]['mean']-old[0]['mean'],10)))
    baseline = median(h['delta'] for h in history) if len(history)>=2 else None
    excess = round(delta-baseline,10) if delta is not None and baseline is not None else None
    position = 'insufficient'
    if excess is not None:
        lo, hi = min(h['delta'] for h in history), max(h['delta'] for h in history)
        position = 'above_reference_range' if delta>hi else 'below_reference_range' if delta<lo else 'within_reference_range'
    return dict(previous=p, current=c, observed_change=delta,
        direction='unavailable' if delta is None else 'rising' if delta>0 else 'falling' if delta<0 else 'flat',
        seasonal_history=history, seasonal_expected_change=baseline, excess_over_seasonal_change=excess,
        seasonal_position=position, unit='relative_index_points',
        method='동일 조회의 과거 같은 시기 증감 중앙값 (최소 2개 연도)',
        alignment='364-day_shift' if group['metadata']['time_unit']=='week' else 'calendar_year_shift',
        limitation='기술적 과거 비교이며 계절 인과 추정·통계적 유의성·미래 예측이 아닙니다.')


def market(snapshot):
    if snapshot['provenance'] != 'observed':
        return dict(status='not_applicable', series=[], missing=[], rejected_rows=0, note='합성 원문과 실측 쇼핑 지표를 결합하지 않습니다.')
    groups, rejected = archive(); series = []; missing = []
    concepts = {n['id']: n for n in snapshot['ontology']['concepts']}
    for c in snapshot['candidates']:
        feature = concepts.get(c.get('feature_id'), {}); item = concepts.get(c.get('item_id'), {})
        fs = {normalized(x) for x in [feature.get('label',''), *feature.get('aliases',[])] if x}
        its = {normalized(x) for x in [item.get('label',''), *item.get('aliases',[])] if x}
        exact = {f+i for f in fs for i in its} | {i+f for f in fs for i in its}
        candidates = defaultdict(list)
        for g in groups:
            category_scope=CATEGORIES[g['metadata']['category_code']]
            if category_scope!='clothing' and c.get('item_id')!=category_scope:continue
            term = normalized(g['query'])
            scope = 'item_feature_query' if term in exact else 'feature_proxy' if term in fs else 'item_proxy' if term in its else None
            if not scope or any(g['metadata'].get(k) for k in ('device','gender','ages')): continue
            # Saved overall series may use entity="unit=week;cat=...".
            if g['entity'] and any(not p.startswith(('unit=','cat=')) for p in g['entity'].split(';')): continue
            knowledge_cutoff = snapshot.get('observed_cutoff') or (snapshot.get('contract') or {}).get('cutoff')
            if knowledge_cutoff:
                if utc(g['collected_at']) > utc(knowledge_cutoff): continue
            candidates[(g['query'],g['metadata']['category_code'])].append((g,scope,compare(g,snapshot['periods'])))
        for choices in candidates.values():
            # Choose an entire comparable request, never stitch convenient points across requests.
            g, scope, comparison = max(choices, key=lambda x:(x[2]['observed_change'] is not None,
                len(x[2]['seasonal_history']), x[2]['current']['covered_days'],utc(x[0]['collected_at']),x[0]['id']))
            usable = set(comparison['previous']['point_dates']+comparison['current']['point_dates'])
            for h in comparison['seasonal_history']:
                usable.update(h['previous']['point_dates']+h['current']['point_dates'])
            points = [g['points'][d] for d in sorted(usable)]
            series.append(dict(id=g['id']+'-'+digest(c['id'])[:8], candidate_id=c['id'],
                concept_ids=([c['feature_id']] if scope=='feature_proxy' else [c['item_id']] if scope=='item_proxy'
                             else [c['item_id'],c['feature_id']]),
                query=g['query'], mapping=scope, category=g['metadata']['category_code'],
                request_id=g['run_id'], request_scope=g['metadata'], collected_at=g['collected_at'],
                archive_latest=max(g['points']), points=points, points_sha256=digest(points), comparison=comparison,
                knowledge_scope='as_of_saved_cutoff' if knowledge_cutoff else 'retrospective_archive_review',
                limitation='특징·품목 단독 검색어는 후보 조합의 직접 측정이 아닌 대리 지표입니다.' if scope!='item_feature_query' else '검색 관심은 원문의 평가 이유를 증명하지 않습니다.'))
        if not candidates: missing.append(c['id'])
    return dict(status='available' if series else 'unavailable', series=series, missing=missing, rejected_rows=rejected, note=NOTE)


def issues(snapshot):
    docs = snapshot.get('documents',snapshot.get('corpus',{}).get('documents',[]))
    findings=[]; counts=Counter(); scanned=[]
    for d in docs:
        if excluded_source(d): continue
        scanned.append(d['id']); text=d.get('text',d.get('body',''))
        for kind, pattern in CUES.items():
            found = re.search(pattern,text)
            if not found: continue
            counts[kind]+=1; a=max(0,found.start()-70); b=min(len(text),found.end()+110)
            findings.append(dict(id='issue-cue-'+digest([d['id'],kind,a,b])[:20], kind='excerpt',
                document_id=d['id'], cue_kind=kind, quote=text[a:b], start=a, end=b,
                period=d.get('period'), source=d.get('source',d.get('source_id')), url=d.get('url',''),
                attribution='cooccurrence_only_not_cause'))
    return dict(status='cues_found' if findings else 'no_cues_detected', counts=dict(counts),
        scanned_document_ids=sorted(scanned), total_cues=len(findings),
        excerpts=findings[:24], displayed_cues=min(24,len(findings)),
        method='literal_cues_v1', note='원문에 함께 등장한 단서입니다. 영향·인과·이슈 부재를 확정하지 않습니다. 표시는 최대 24개, 집계는 조회 원문 전체입니다.')


def attach(snapshot):
    snapshot['context_review']=dict(version=VERSION, market=market(snapshot), issues=issues(snapshot),
        policy='preserve_observed_reaction_and_report_context_separately', note=NOTE)
    snapshot.pop('snapshot_sha256',None)
    snapshot['snapshot_sha256']=digest(snapshot)
    return snapshot


def evidence(snapshot):
    review=snapshot.get('context_review')
    if not review:return []
    out=[dict(id='context-market',kind='context_check',period='comparison',text=market_summary(review['market'])),
         dict(id='context-issues',kind='context_check',text=issue_summary(review['issues']))]
    for s in review['market']['series']:
        out.append(dict(id=s['id'],kind='archived_series',period='comparison',candidate_id=s['candidate_id'],
            query=s['query'],mapping=s['mapping'],comparison=s['comparison'],points_sha256=s['points_sha256']))
        for k in ('observed_change','seasonal_expected_change','excess_over_seasonal_change'):
            out.append(dict(id=s['id']+'/'+k,kind='fact',candidate_id=s['candidate_id'],period='comparison',
                            metric=k,value=s['comparison'][k],unit='relative_index_points'))
    return out+review['issues']['excerpts']


def market_summary(m):
    if not m['series']:return '저장 쇼핑 지표 비교 미확인. '+m.get('note',NOTE)
    labels={'above_reference_range':'과거 계절 증감 범위보다 높음', 'within_reference_range':'과거 계절 증감 범위 안',
            'below_reference_range':'과거 계절 증감 범위보다 낮음', 'insufficient':'계절 비교 자료 부족'}
    lines=[]
    for s in m['series']:
        c=s['comparison'];mapping={'feature_proxy':'특징 단독','item_proxy':'품목 단독','item_feature_query':'품목·특징 검색어'}[s['mapping']]
        values=('전후 비교 자료 부족' if c['observed_change'] is None else f"전후 {c['observed_change']:+.5f} 지수점")
        if c['excess_over_seasonal_change'] is not None:
            values+=f", 과거 같은 시기 증감 중앙값 대비 {c['excess_over_seasonal_change']:+.5f} 지수점"
        line=f"{s['query']}({mapping}): {values}, {labels[c['seasonal_position']]}"
        if line not in lines:lines.append(line)
    shown=' / '.join(lines[:8])
    if len(lines)>8:shown+=f' / 전체 {len(lines)}개 조회 중 8개 표시. 나머지 비교는 저장 근거에 보존했습니다.'
    return shown+'. '+NOTE


def issue_summary(i):
    return ('원문에 계절·행사·홍보 단서가 있습니다. ' if i['total_cues'] else '조회 원문에서 등록된 계절·행사·홍보 단서를 찾지 못했습니다. ')+i['note']


def answer(snapshot,q):
    review=snapshot['context_review']; refs=evidence(snapshot)
    text=market_summary(review['market']) if q=='Q12' else issue_summary(review['issues'])
    ids=([e['id'] for e in refs if e['id']!='context-issues' and e['kind']!='excerpt'] if q=='Q12'
         else ['context-issues',*[e['id'] for e in review['issues']['excerpts']]])
    claim=dict(id=q+'-context',kind='fact',text=text,candidate_ids=[c['id'] for c in snapshot['candidates']],
        period='all',evidence_ids=ids,relation_ids=[],citations=[],
        metrics=[dict(fact_id=e['id'],value=e['value']) for e in refs if e['kind']=='fact'] if q=='Q12' else [])
    return dict(question_id=q,status='bounded',computed_by='code',summary=text,claims=[claim],
        counterevidence=[],limitations=[NOTE],unresolved=[])


def graph_nodes(snapshot):
    """Existing graph/UI contract, without turning query mappings into ontology facts."""
    refs=evidence(snapshot); nodes=[]; edges=[]
    known={d['id'] for d in snapshot.get('documents',[])} | {c['id'] for c in snapshot['ontology']['concepts']}
    for e in refs:
        nodes.append(dict(id=e['id'],type='Span' if e['kind']=='excerpt' else 'Metric' if e['kind']=='fact' else 'ContextEvidence',
            label=e.get('quote',e.get('text',e.get('query',e.get('metric',e['id'])))),layer='evidence',ref=e))
        targets=[e['document_id']] if e.get('document_id') in known else []
        series=next((s for s in snapshot['context_review']['market']['series'] if s['id']==e['id']),None)
        if series: targets=series['concept_ids']
        for target in targets:
            edges.append(dict(id='context-edge-'+digest([e['id'],target])[:20],source=e['id'],target=target,
                type='GROUNDED_IN' if e['kind']=='excerpt' else 'QUERY_MAPPING',layer='evidence',ref=dict(evidence_id=e['id'],target_id=target)))
    def link(a,b,kind):
        edges.append(dict(id='context-edge-'+digest([a,b,kind])[:20],source=a,target=b,type=kind,
            layer='evidence',ref=dict(source_id=a,target_id=b)))
    if refs:
        for summary in ('context-market','context-issues'):
            link(snapshot['contract']['candidate_id'],summary,'HAS_CONTEXT_CHECK')
        for s in snapshot['context_review']['market']['series']:
            link('context-market',s['id'],'BASED_ON')
            for k in ('observed_change','seasonal_expected_change','excess_over_seasonal_change'):
                link(s['id']+'/'+k,s['id'],'COMPUTED_FROM')
        for e in snapshot['context_review']['issues']['excerpts']:
            link('context-issues',e['id'],'BASED_ON')
    return nodes,edges
