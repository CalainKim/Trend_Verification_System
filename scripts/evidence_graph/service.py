"""Read-only graph API over immutable originals. No external model calls."""
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
import gzip
import json
import os
from pathlib import Path
import sqlite3
import threading

from discovery.store import ROOT, digest
from .graph import Graph
from .reader import concept, normalized, target_node, VERSION

LOCK=threading.RLock()
FIXTURE=ROOT.parent/'outputs/fashion-relations-50k/documents.jsonl.gz'


def registry_path():
    return Path(os.environ.get('RELATION_REGISTRY',ROOT/'private/term_discovery_review/registry.json'))


def expressions():
    path=registry_path()
    if not path.exists():return []
    rows=json.loads(path.read_text(encoding='utf8')).get('groups',[])
    return [dict(id=g.get('conceptId') or 'expression:'+normalized(g['name']),label=g['name'],
                 type={'인물':'person','브랜드':'brand','소재':'material','품목':'item'}.get(g.get('kind'),g.get('axis') or 'expression'),
                 forms=g.get('forms') or [g['name']],excludedDocs=g.get('excludedDocs',[])) for g in rows]


def excluded(record):
    value=(record.get('source','')+' '+record.get('url','')).casefold()
    return any(x in value for x in ('fanplus','fanmaum','팬플러스','팬마음','팬덤'))


def eligible(run):
    if excluded(run):return False
    if run.get('provenance')=='synthetic':return True
    approval=run.get('fashionScope',{})
    if isinstance(approval,dict) and approval.get('approved') is True and all(approval.get(k) for k in ('url','reason','checkedAt')):return True
    # Exact board/product scopes of the existing clothing collectors, never whole domains.
    source,scope=run.get('source'),run.get('scope','')
    return (source=='dcinside' and scope in ('mf/posts-only','mf/threads') or
            source=='eomisae' and scope=='fe/threads' or
            source=='musinsa_review' and scope.startswith('fixed-product:') and scope.partition(':')[2].isdigit())


def fingerprint(path):
    return tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in (path,Path(str(path)+'-wal'),registry_path(),ROOT/'fashion_mvp/collection_export/vocabulary.json') if p.exists())


def request_scope(params,dbpath=None):
    dataset=params.get('dataset','ledger')
    if dataset not in ('ledger','synthetic-panel'):raise ValueError('자료 구분을 확인하세요.')
    path=Path(dbpath or os.environ.get('DISCOVERY_DB',ROOT/'private/discovery/signals.sqlite3'))
    if dataset=='synthetic-panel':
        start=params.get('start','2026-11-23');end=params.get('end','2026-11-29')
        ident='expression:주우재';label='주우재';provenance='synthetic';issue=None
    else:
        start=params.get('start');end=params.get('end');ident=params.get('center');label=params.get('label',ident);issue=None
        provenance=params.get('provenance','observed')
        if provenance not in ('observed','synthetic'):raise ValueError('자료 구분을 확인하세요.')
        if params.get('detectionRunId'):
            if not path.exists():raise ValueError('저장된 탐지 원장이 없습니다.')
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                row=db.execute('SELECT payload FROM detection_runs WHERE id=?',(params['detectionRunId'],)).fetchone()
                if not row:raise ValueError('저장된 탐지 실행이 없습니다.')
                run=json.loads(row[0]);issue=next((c for c in run['candidates'] if c['signalId']==params.get('signalId')),None)
                if not issue:raise ValueError('이 실행에 없는 이슈입니다.')
                start,end=issue['current']['start'],issue['current']['end'];provenance=run['provenance']
                ident=target_node(issue['target']);label=issue['target']['label']
                issue=dict(issue,observedCutoff=run.get('observedCutoff'),detectionRunId=run['id'])
        if not end:end=date.today().isoformat()
        if not start:start=str(date.fromisoformat(end)-timedelta(days=6))
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    if a>b or (b-a).days>730:raise ValueError('관계 조회 기간은 1~731일입니다.')
    size=(b-a).days+1
    periods=dict(previous=dict(start=str(a-timedelta(days=size)),end=str(a-timedelta(days=1))),current=dict(start=str(a),end=str(b)))
    return path,dict(dataset=dataset,provenance=provenance,root=ident,label=label,issue=issue,periods=periods)


def load(params,dbpath=None):
    path,scope=request_scope(params,dbpath)
    key=json.dumps(scope,ensure_ascii=False,sort_keys=True)
    with LOCK:
        graph=_load(str(path),key,fingerprint(FIXTURE if scope['dataset']=='synthetic-panel' else path))
    expected=params.get('version')
    if expected and expected!=graph.version:raise ValueError('자료 버전이 변경됐습니다. 관계를 다시 조회하세요.')
    return graph,scope


@lru_cache(maxsize=4)
def _load(path,key,files):
    spec=json.loads(key);periods=spec['periods'];records=[];runs=[];audit=dict(excludedSources=0,unapprovedCollections=0)
    if spec['dataset']=='synthetic-panel':
        if not FIXTURE.exists():raise ValueError('합성 관계 자료가 없습니다.')
        with gzip.open(FIXTURE,'rt',encoding='utf8') as stream:
            for line in stream:
                d=json.loads(line)
                records.append(dict(d,id='synthetic-'+str(d['id']),record_id=str(d['id']),day=d['written_at'][:10],
                    root_id=str(d['root_id']),author_key=d.get('author') or '',record_type=d['kind']))
        comparable=True
    else:
        dbpath=Path(path)
        if dbpath.exists():
            with closing(sqlite3.connect(dbpath.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                db.row_factory=sqlite3.Row;db.execute('BEGIN')
                allruns=[json.loads(row[0]) for row in db.execute('SELECT payload FROM collection_runs')]
                for run in allruns:
                    if run.get('provenance','observed')!=spec['provenance']:continue
                    if spec.get('issue') and run.get('samplingTrack')!=spec['issue']['samplingTrack']:continue
                    if not eligible(run):audit['unapprovedCollections']+=1;continue
                    runs.append(run)
                if not spec.get('issue') and runs:
                    track='baseline' if any(r.get('samplingTrack')=='baseline' for r in runs) else 'exploration'
                    runs=[r for r in runs if r.get('samplingTrack','exploration')==track]
                ids={r[0] for run in runs for r in db.execute('SELECT document_id FROM run_documents WHERE run_id=?',(run['id'],))}
                latest={};cutoff=(spec.get('issue') or {}).get('observedCutoff')
                for row in db.execute('SELECT * FROM documents WHERE day>=? AND day<=? ORDER BY first_observed_at,id',
                    (periods['previous']['start'],periods['current']['end'])):
                    if row['id'] not in ids or cutoff and row['first_observed_at']>cutoff:continue
                    d=json.loads(row['payload'])
                    if excluded(d):audit['excludedSources']+=1;continue
                    if d.get('provenance')!=spec['provenance']:continue
                    d.update(id=row['id'],source_key=row['source_key'],first_observed_at=row['first_observed_at'])
                    reading=db.execute('SELECT payload FROM readings WHERE document_id=? ORDER BY rowid DESC LIMIT 1',(row['id'],)).fetchone()
                    if reading:d['reading']=json.loads(reading[0])
                    latest[row['source_key']]=d
                records=list(latest.values())
        from discovery.detector import coverage
        sources={r['source'] for r in runs}
        comparable=bool(sources) and all(coverage([r for r in runs if r['source']==s],date.fromisoformat(w['start']),date.fromisoformat(w['end']))['complete'] for s in sources for w in periods.values())
    scope=dict(dataset=spec['dataset'],provenance=spec['provenance'],issueId=(spec.get('issue') or {}).get('signalId'),
        detectionRunId=(spec.get('issue') or {}).get('detectionRunId'),root=spec['root'],comparable=comparable,audit=audit,
        authorDenominator='선택 출처 전체 식별 계정. 출처 사이의 동일 인물 여부는 합치지 않습니다.',
        samplingTrack=(spec.get('issue') or {}).get('samplingTrack','synthetic' if spec['dataset']=='synthetic-panel' else (runs[0].get('samplingTrack','exploration') if runs else 'unknown')))
    if scope['samplingTrack'] not in ('baseline','synthetic'):scope['comparable']=False
    seeds=expressions()
    if spec['root'] and spec['label'] and spec['root'].startswith('expression:'):
        seeds.append(dict(id=spec['root'],label=spec['label'],type='expression',forms=[spec['label']]))
    graph=Graph(records,periods,expressions=seeds,scope=scope)
    if spec['root'] and spec['root'] not in graph.nodes:graph.nodes[spec['root']]=concept(spec['root'],spec['label'])
    return graph


def handle(params,operation='neighborhood',dbpath=None):
    graph,spec=load(params,dbpath)
    source=params.get('source','all')
    if source!='all' and source not in graph.sources:raise ValueError('선택 범위에 없는 출처입니다.')
    center=params.get('center') or spec['root'] or next(iter(sorted(graph.nodes)),None)
    if operation=='search':
        q=normalized(params.get('q',''))
        nodes=[n for n in graph.nodes.values() if q in normalized(n['label'])]
        return dict(version=graph.version,nodes=sorted(nodes,key=lambda n:n['label'])[:50],total=len(nodes))
    offset=int(params.get('offset',0));limit=int(params.get('limit',20))
    if offset<0 or not 1<=limit<=100:raise ValueError('페이지 범위를 확인하세요.')
    if operation=='evidence':
        period=params.get('period','current')
        if period not in ('previous','current'):raise ValueError('기간을 확인하세요.')
        return graph.evidence(params['edgeId'],source,period,offset,min(limit,20))
    if operation!='neighborhood':raise ValueError('관계 조회 경로를 확인하세요.')
    if not center:return dict(version=graph.version,scope=graph.scope,periods=graph.periods,center=None,nodes=[],edges=[],total=0,nextOffset=None,inferredCount=0,sources=sorted(graph.sources))
    return graph.neighborhood(center,source,params.get('inferred') in (True,'true','1'),offset,limit,contextual=params.get('view')=='context')


def attach(snapshot,dbpath=None):
    if snapshot.get('input',{}).get('kind')!='issue':return snapshot
    graph,spec=load(snapshot['input'],dbpath)
    bundle=graph.analysis_bundle(spec['root'])
    snapshot['relation_context']=bundle
    # Keep all relevant original bodies in the immutable corpus, with separate source scope.
    existing={d['id'] for d in snapshot['corpus']['documents']}
    from issue_analysis.corpus import manifest
    additional=[]
    for did in bundle['documentIds']:
        if did in existing:continue
        d=dict(graph.docs[did]);d.setdefault('reading',dict(status='unprocessed',hits=[]));additional.append(d)
    if additional:
        extra=manifest(additional,snapshot['candidates'],snapshot['ontology'],snapshot['periods'],VERSION,forced_ids=set(bundle['documentIds']))
        snapshot['corpus']['documents'].extend(extra['documents'])
        snapshot['corpus']['counts']['issue_target']=len(snapshot['corpus']['documents'])
        snapshot['corpus']['counts']['relation_comparison_documents']=len(extra['documents'])
    snapshot['scope_notes'].append('관계 비교 자료는 출처별로 별도 집계한다. 원래 탐지 이슈의 분모를 변경하지 않는다. 관계 서술과 사실 검증·감정은 구분한다.')
    snapshot['snapshot_sha256']=digest({k:v for k,v in snapshot.items() if k!='snapshot_sha256'})
    return snapshot


def analysis_evidence(snapshot):
    bundle=snapshot.get('relation_context')
    if not bundle:return []
    result=list(bundle['evidence'])
    for edge in bundle['edges']:
        for period in ('previous','current'):
            for metric,value in edge['metrics'][period].items():
                result.append(dict(id=edge['id']+'/'+period+'/'+metric,kind='fact',period=period,metric=metric,value=value,
                    scope='relation_panel',relation_ids=[edge['id']],source_node=edge['source'],target_node=edge['target']))
    return result


def prepare_relation(body,dbpath=None):
    """Explicit relation entry; this is not a fabricated detection event."""
    graph,spec=load(body,dbpath)
    center=body.get('center') or spec['root'] or next(iter(sorted(graph.nodes)),None)
    if center not in graph.nodes:raise ValueError('분석할 원문 대상이 없습니다.')
    return relation_snapshot(graph,spec,center)


def relation_snapshot(graph,spec,center,*,interest=False):
    """Freeze this graph as analysis input without loading a different period."""
    from issue_analysis.corpus import manifest
    from issue_analysis.stored_context import attach as attach_context
    from reasoning_evidence import graph as dictionary_graph
    from common import ITEMS
    bundle=graph.analysis_bundle(center);main=graph.nodes[center]
    windows=dict(graph.periods);first=date.fromisoformat(windows['previous']['start']);size=(date.fromisoformat(windows['previous']['end'])-first).days+1
    if not interest:
        windows['older']=dict(start=str(first-timedelta(days=size)),end=str(first-timedelta(days=1)))
    periods={}
    for period,w in windows.items():
        population=graph.select(graph.docs,period);t=graph.tally(graph.node_docs[center],period)
        target=dict(t,origins=t['roots'],pendingDocuments=t['documents'],largestOriginShare=0,
                    sentiments=dict(positive=0,negative=0,mention=t['documents']),evidence=[])
        periods[period]=dict(w,originals=len(population),authors=len({(graph.docs[i]['source'],graph.docs[i].get('author_key')) for i in population if graph.docs[i].get('author_key')}),
            roots=len({(graph.docs[i]['source'],graph.docs[i].get('root_id')) for i in population}),
            unknown_author_originals=sum(not graph.docs[i].get('author_key') for i in population),exact_repost_suspects=0,
            promotions={},reading={},daily=[],target_counts=target,detector=target,zero_state='nonzero' if t['documents'] else 'not_established')
    target=dict(kind='item' if center in ITEMS else 'expression',itemId=center if center in ITEMS else None,featureId=None,
                expression=None if center in ITEMS else center,productId=None,label=main['label'])
    candidate=dict(id='relation-'+digest([center,graph.version])[:24],label=main['label'],item_id=center if center in ITEMS else None,
        feature_id='',resolved=center in ITEMS,raw_target=target,main=True,relation_ids=[])
    ontology=dictionary_graph([candidate] if candidate['resolved'] else [])
    if not candidate['resolved']:ontology['concepts'].append(dict(id=center,label=main['label'],axis=main['type']))
    records=[dict(graph.docs[i],reading=graph.docs[i].get('reading',dict(status='unprocessed',hits=[]))) for i in bundle['documentIds']]
    corpus=manifest(records,[candidate],ontology,periods,VERSION,forced_ids=set(bundle['documentIds']))
    edge_nodes={e['id']:{e['source'],e['target']} for e in bundle['edges']}
    pool=[]
    for e in bundle['evidence']:
        d=graph.docs[e['document_id']]
        belongs=any(center in edge_nodes[r] for r in e['relation_ids'])
        pool.append(dict(e,candidate_id=candidate['id'] if belongs else None,root_id=d.get('root_id') or d['id'],
            author_id=d.get('author_key') or '',record_id=d.get('record_id',d['id']),provenance=d.get('provenance','observed'),
            verification='rule_unverified',basis=VERSION,context=d['text'],parent_context=d.get('parent_context','')))
    snapshot=dict(version='relation-snapshot-v1',input=dict(kind='relation',dataset=spec['dataset'],center=center,start=windows['current']['start'],end=windows['current']['end'],provenance=spec['provenance']),
        issue=dict(target=target,status='relation_review',label='관계 검토',reasons=[],change=dict(comparable=graph.scope['comparable'])),
        candidates=[candidate],ontology=ontology,provenance=spec['provenance'],periods=periods,collections=[],
        evidence_pool=pool,corpus=corpus,relation_context=bundle,policy={},cutoff=windows['current']['end'],
        retrieval=dict(context=True,more_examples=True,related_items=True,earlier_archive=False,network_collection=False),
        source_manifest=dict(graph_version=graph.version,documents_sha256=digest(bundle['documentIds'])),
        scope_notes=['관계 탐색에서 선택한 대상의 고정 자료다. 탐지 실행이나 상승 판정이 아니다.',bundle['note'],
            '원문의 착용 서술은 실제 착용 사실의 외부 검증이나 긍정 반응을 뜻하지 않는다.'])
    return snapshot if interest else attach_context(snapshot)
