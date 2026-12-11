"""One date-bound source of interest rankings, graph drilldowns and question inputs."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from statistics import median
import os

from discovery.store import KST, ROOT, digest
from build_term_discovery import allow_form, key, mask_links, seed_forms
from . import interest_fixture, interest_published, interest_sources
from .graph import Graph
from .interest_catalog import CATALOG_PAGE, file_version
from .reader import PERSON, STOP_PEOPLE, VERSION, normalized
from .service import expressions, fingerprint

SIZES = (1,2,3,7,14)
MENTION_VERSION = 'same-sentence-v4-registered-garment-forms'
TYPE_LABELS = {'person':'인물','item':'품목','expression':'표현','market_name':'상품 명칭',
               'brand':'브랜드','length':'기장','pattern':'무늬','material':'소재','product':'상품'}
STATE_LABELS = {'new':'새로 관측','returning':'다시 증가','rising':'관심 증가','sparse':'근거 적음',
                'observed':'비교 자료 부족','steady':'급상승 기준 미충족'}


def _cutoff(params, dataset, published_path=None):
    if dataset=='synthetic':
        latest=datetime.combine(interest_fixture.LAST,time.max,KST)
    elif dataset==interest_published.DATASET:
        # A sealed sample has a collection timestamp and a separate, inclusive
        # publication-date horizon, including completed within-day follow-up.
        latest=interest_published.latest_cutoff(published_path)
    else:
        latest=datetime.now(KST)
    end=date.fromisoformat(params['end']) if params.get('end') else latest.date()
    if end>latest.date():raise ValueError('관측 범위 이후의 날짜입니다.')
    limit=datetime.combine(end,time.max,KST)
    if params.get('asOf'):
        stamp=interest_sources.local_time(params['asOf'])
        if stamp.date()!=end or stamp>latest:raise ValueError('자료 마감 시각을 확인하세요.')
        return stamp
    if dataset==interest_published.DATASET:
        return min(limit,latest)
    # As-of is returned to the caller and reused by detail and evidence requests.
    return min(limit,latest).replace(microsecond=0) if end==latest.date() and dataset in ('observed','synthetic-ledger') else limit


def _windows(cutoff, days):
    result={}
    for offset,name in enumerate(('current','previous','past2','past3','past4','past5')):
        end=cutoff.date()-timedelta(days=days*offset)
        result[name]=dict(start=str(end-timedelta(days=days-1)),end=str(end))
    return result


def _dictionary(records):
    # Registered personal names remain useful before any garment has been identified.
    seeds={e['id']:dict(e) for e in expressions()}
    people={'제니','민희진','주우재'}
    for record in records:
        text=record['text']
        people.update(m[1] for m in PERSON.finditer(text) if m[1] not in STOP_PEOPLE)
        # Unreviewed names stay local to the documents in which a naming pattern
        # is attested. They never become new ontology registrations automatically.
        new_hits=[]
        for (start,end),_ in seed_forms(mask_links(text)):
            term=text[start:end]
            if allow_form(term):
                new_hits.append(dict(term=term,target=dict(kind='expression',expression=key(term),label=term)))
        if new_hits:
            saved=record.get('reading',{})
            record['reading']=dict(saved,status=saved.get('status','unprocessed'),hits=[*saved.get('hits',[]),*new_hits])
    aliases={form for entry in seeds.values() for form in entry.get('forms',[])}
    for person in sorted(people-aliases):
        ident='expression:'+normalized(person)
        seeds[ident]=dict(id=ident,label=person,forms=[person],type='person')
    return list(seeds.values())


def _period_stats(graph, document_ids, period):
    tally=graph.tally(document_ids,period)
    tally['share']=tally['documents']/tally['denominatorDocuments'] if tally['denominatorDocuments'] else None
    return tally


def _rank(graph, windows, covered, sources, day_coverage, literal=None, term_queue=None):
    periods=list(windows)
    all_days=[str(date.fromisoformat(windows['current']['start'])+timedelta(days=i))
              for i in range((date.fromisoformat(windows['current']['end'])-date.fromisoformat(windows['current']['start'])).days+1)]
    population={(p,s):len(graph.select(graph.windows[p],source=s)) for p in periods for s in sources}
    def usable(p):
        return covered[p] and bool(sources) and all(population[p,s]>0 for s in sources)
    comparable=all(usable(p) for p in ('previous','current'))
    historical=[p for p in periods[1:] if usable(p)]
    candidates=[]
    nodes=literal.nodes if literal is not None else graph.nodes
    for ident in sorted(literal.by_node if literal is not None else nodes):
        ids={did for did,_ in literal.by_node[ident]} if literal is not None else graph.node_docs[ident]
        now=_period_stats(graph,ids,'current')
        if not now['documents']:continue
        prior=_period_stats(graph,ids,'previous')
        counts=defaultdict(int);by_day=defaultdict(int)
        for did in ids:
            doc=graph.docs[did]
            counts[doc['period'],doc['source']]+=1
            if doc['period']=='current':by_day[doc['day']]+=1
        def share(p):
            if not usable(p):return None
            return sum(counts[p,s]/population[p,s] for s in sources)/len(sources)
        current,before=share('current'),share('previous')
        baseline=[share(p) for p in historical]
        past=median(baseline) if baseline else None
        steady=comparable and (now['documents']<=prior['documents'] or current<=before or current<=past)
        methods=getattr(graph,'term_methods',{}).get(ident)
        if steady and not methods:
            continue
        earlier=any(counts[p,s] for p in historical if p!='previous' for s in sources)
        state='observed'
        if steady:
            state='steady'
        elif comparable:
            if not prior['documents']:state='returning' if earlier else 'new'
            else:state='rising'
        enough=comparable and not steady and now['documents']>=3 and len(historical)>=2
        if state=='rising' and not enough:state='sparse'
        delta=(current-before)*100 if comparable else None
        percent=(now['documents']/prior['documents']-1)*100 if comparable and prior['documents'] else None
        percentile=sum(v < current for v in baseline)/len(baseline) if comparable else None
        gap=(current-past)*100 if comparable else None
        node=nodes[ident]; kind=node['type']
        if not comparable:reason='비교 가능한 이전 수집 범위를 확보하지 못했습니다.'
        elif steady:reason='선택 기간의 문서 수와 비중이 급상승 기준을 충족하지 않았습니다.'
        elif not enough:reason='관측 이력 또는 이번 기간의 근거 문서가 적습니다.'
        elif state=='new':reason='이전 기간에는 없었고 이번 기간에 처음 관측됐습니다.'
        elif state=='returning':reason='앞선 기간에 등장한 뒤 다시 관측됐습니다.'
        else:reason=f'평소 문서 비중보다 {gap:.1f}%p 높습니다.'
        row=dict(id=ident,label=node['label'],type=kind,typeLabel=node.get('typeLabel') or TYPE_LABELS.get(kind,'특징'),
            current=now,previous=prior,state=state,statusLabel=STATE_LABELS[state],reason=reason,
            rankable=enough,changePercent=percent,changePoints=delta,percentile=percentile,
            baselineShare=past,baselineGapPoints=gap,historyWindows=len(historical),
            daily=[dict(day=day,documents=by_day[day] if day_coverage[day] or by_day[day] else None,
                        partial=not day_coverage[day]) for day in all_days])
        if methods and term_queue is not None:
            row['nominationMethods']=methods
            term_queue.append(row)
        if not steady:
            candidates.append(row)
    candidates.sort(key=lambda c:(not c['rankable'],-(c['percentile'] or 0),
                                  -(c['baselineGapPoints'] or 0),-c['current']['documents'],c['id']))
    return candidates,comparable


@lru_cache(maxsize=6)
def _cached(pathstr, files, dataset, source, cutoff_iso, days, mention_spec):
    cutoff=interest_sources.local_time(cutoff_iso);windows=_windows(cutoff,days)
    records,sources,labels,covered,audit=interest_sources.load(Path(pathstr),dataset,source,windows,cutoff)
    # Apply the same elapsed time of day to the last day of *every* comparison window.
    last_days={w['end'] for w in windows.values()}
    published=dataset==interest_published.DATASET
    visible=list(records) if published else [d for d in records if d['day'] not in last_days or
             interest_sources.local_time(d['first_observed_at']).time()<=cutoff.time()]
    date_field='published_at' if published else 'first_observed_at'
    visible.sort(key=lambda d:(d[date_field],d['id']))
    seeds=_dictionary(visible)
    provenance='synthetic' if dataset in ('synthetic','synthetic-ledger') else 'observed'
    scope=dict(dataset=dataset,provenance=provenance,asOf=cutoff_iso,days=days,source=source,
               samplingTrack='published-panel' if published else 'synthetic' if dataset=='synthetic' else 'collection',audit=audit,
               comparable=covered['previous'] and covered['current'])
    history=Graph(visible,windows,expressions=seeds,scope=scope)
    if published:
        interest_published.sample_metrics(audit,visible,history)
    literal=None
    term_queue=[]
    if mention_spec:
        from .interest_terms import corpus_version,discover
        from .interest_mentions import literal_index
        history.term_forms,history.term_methods=discover(history,registered={e['id'] for e in expressions()})
        literal=literal_index(history)
    candidates,comparable=_rank(history,windows,covered,sources,audit['dayCoverage'],literal,term_queue)
    scope['comparable']=comparable
    recent={p:windows[p] for p in ('current','previous')}
    graph=Graph([d for d in history.docs.values() if d['period'] in recent],recent,
                expressions=seeds,scope=scope,keep_mentions=True)
    if mention_spec:
        graph.term_forms=history.term_forms
        graph.review_corpus_version=corpus_version(graph)
    # Include the baseline membership in the snapshot identity: an older import
    # can change the ranking even when current and previous originals are intact.
    analysis_version='interest-'+digest([VERSION,history.version,graph.version,covered,files])[:24]
    graph.version='mentions-'+digest([analysis_version,mention_spec])[:24] if mention_spec else analysis_version
    note='같은 출처의 고유 문서 비중을 이전 기간과 비교합니다.' if comparable else '비교할 수 있는 이전 기간 자료가 부족합니다.'
    if audit['backfillDocuments']:
        note+=f" 늦게 확보한 과거 자료 {audit['backfillDocuments']}건은 현재 변화에서 제외했습니다."
    if published:
        note=('같은 일별 선정 기준과 댓글 추적 범위에서 게시일별 고유 문서 비중을 비교했습니다.'
              if comparable else '게시일 표본의 비교 기간 또는 일별 수집 범위가 부족합니다.')
    for c in ([] if mention_spec else candidates):
        new=[]
        if comparable:
            for eid in sorted(graph.adjacent[c['id']]):
                edge=graph.edges[eid]
                if edge['status']!='supported':continue
                m=graph.metrics(edge)
                if m['change']['state']=='new':
                    other=edge['source'] if edge['target']==c['id'] else edge['target']
                    new.append(dict(id=eid,nodeId=other,label=graph.nodes[other]['label'],
                                    relation=edge['label'],documents=m['current']['documents']))
        c['newRelations']=sorted(new,key=lambda e:(-e['documents'],e['id']))
    result=dict(dataset=dataset,source=source,provenance=provenance,asOf=cutoff_iso,days=days,end=str(cutoff.date()),periods=recent,
                currentDocuments=len(graph.windows['current']),previousDocuments=len(graph.windows['previous']),
                version=graph.version,readerVersion=VERSION,sources=[dict(id=k,label=v) for k,v in sorted(labels.items())],
                coverage=dict(comparable=comparable,sources=sources,excludedSources=audit['excludedSources'],
                              backfillDocuments=audit['backfillDocuments'],backfillBySource=audit['backfillBySource'],note=note),
                candidates=candidates)
    if published:
        result['coverage'].update(dateBasis='published',sample=audit['sample'])
    if mention_spec:
        result['analysisVersion']=analysis_version
        result['termCandidates']=sorted(term_queue,key=lambda r:(-r['current']['documents'],r['label'],r['id']))
    return graph,result


def _base_scope(params, dbpath=None):
    dataset=params.get('dataset','observed')
    if dataset not in ('synthetic','observed','synthetic-ledger',interest_published.DATASET):raise ValueError('자료 구분을 확인하세요.')
    days=int(params.get('days',7))
    if days not in SIZES:raise ValueError('기간은 오늘, 2일, 3일, 7일, 14일 중 선택하세요.')
    path=(interest_published.panel_path() if dataset==interest_published.DATASET else
          Path(dbpath or os.environ.get('DISCOVERY_DB',ROOT/'private/discovery/signals.sqlite3')))
    cutoff=_cutoff(params,dataset,path);source=params.get('source','all')
    files=fingerprint(Path(interest_fixture.__file__) if dataset=='synthetic' else path)
    mention_spec=(MENTION_VERSION,file_version(CATALOG_PAGE)) if params.get('view')=='cooccurrence' else None
    graph,result=_cached(str(path),files,dataset,source,cutoff.isoformat(),days,mention_spec)
    if params.get('version') and params['version'] not in (result['version'], result.get('analysisVersion')):
        raise ValueError('관심 자료 버전이 바뀌었습니다. 목록을 다시 조회하세요.')
    return graph,result


def interest_scope(params, dbpath=None):
    graph,result=_base_scope(params,dbpath)
    if not result.get('termCandidates'):
        return graph,result
    from .interest_mentions import literal_index
    from .interest_term_reviews import cached_reviews
    from .interest_terms import overlay,review_scope
    ids=[row['id'] for row in result['termCandidates']]
    reviews=cached_reviews(review_scope(result),ids,dbpath)
    return graph,overlay(result,literal_index(graph),reviews)


def board(params, dbpath=None):
    return interest_scope(params,dbpath)[1]
