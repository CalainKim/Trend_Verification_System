"""Read-only collection ledger audit before any model call."""
from collections import Counter
from contextlib import closing
from datetime import date,timedelta
import json
import os
from pathlib import Path
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'scripts/reaction_demo'),str(ROOT/'src')]
from common import ITEMS,VOCAB
from reasoning_evidence import graph,dictionary
from detail_flow import valid_link
from trend_poc.review import digest

VERSION='issue-snapshot-v2'


def days(start,end):
    first,last=date.fromisoformat(start),date.fromisoformat(end)
    return [str(first+timedelta(days=i)) for i in range((last-first).days+1)]


def prepare(body,dbpath=None):
    from .feature_questions import freeze
    return freeze(_prepare(body,dbpath))


def _prepare(body,dbpath=None):
    if body.get('kind')=='interest':
        from evidence_graph.interest_analysis import prepare_interest
        return prepare_interest(body,dbpath)
    if body.get('kind')=='relation':
        from evidence_graph.service import prepare_relation
        return prepare_relation(body,dbpath)
    if body.get('kind')=='candidate':
        from .candidate import prepare as prepare_candidate
        return prepare_candidate(body)
    if body.get('kind')=='attribute':
        from .attribute import prepare as prepare_attribute
        return prepare_attribute(body,dbpath)
    if body.get('kind','issue')!='issue':raise ValueError('탐지 이슈 또는 온톨로지 속성을 선택하세요.')
    run_id=body.get('detectionRunId');signal_id=body.get('signalId')
    if not isinstance(run_id,str) or not isinstance(signal_id,str):
        raise ValueError('탐지 실행 ID와 이슈 ID가 필요합니다.')
    dbpath=Path(dbpath or os.environ.get('DISCOVERY_DB',ROOT/'private/discovery/signals.sqlite3'))
    with closing(sqlite3.connect(dbpath.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row;db.execute('BEGIN')
        saved=db.execute('SELECT payload FROM detection_runs WHERE id=?',(run_id,)).fetchone()
        if not saved:raise ValueError('탐지 실행을 찾을 수 없습니다.')
        run=json.loads(saved[0]);issue=next((c for c in run['candidates'] if c['signalId']==signal_id),None)
        if not issue:raise ValueError('이 실행에 없는 이슈입니다.')
        panel=next(p for p in run['panels'] if p['panelId']==issue['panelId'])
        collections=[]
        for cid in panel['collectionRunIds']:
            row=db.execute('SELECT payload FROM collection_runs WHERE id=?',(cid,)).fetchone()
            if row:collections.append(json.loads(row[0]))
        ids={row[0] for c in collections for row in db.execute('SELECT document_id FROM run_documents WHERE run_id=?',(c['id'],))}
        records=[]
        for ident in sorted(ids):
            r=db.execute('SELECT * FROM documents WHERE id=?',(ident,)).fetchone()
            if not r or r['first_observed_at']>run['observedCutoff']:continue
            value=json.loads(r['payload'])
            if value['provenance']!=run['provenance']:continue
            reading=db.execute('SELECT payload FROM readings WHERE document_id=? AND version=?',(ident,issue['readingVersion'])).fetchone()
            records.append(dict(value,id=ident,source_key=r['source_key'],first_observed_at=r['first_observed_at'],
                                reading=json.loads(reading[0]) if reading else {'status':'unprocessed','hits':[]}))
        latest={}
        for r in sorted(records,key=lambda r:(r['first_observed_at'],r['id'])):latest[r['source_key']]=r
        unique=list(latest.values())
        from .stored_context import excluded_source
        if any(excluded_source(r) for r in unique):
            raise ValueError('이 탐지 패널에 제외된 팬덤 출처가 있습니다. 패션 출처만 포함한 속성 조회 또는 새 패널을 선택하세요.')
        # Retain promotional sources in this audit; the original detector's policy stays unchanged.
        safe_collections=[]
        for c in collections:
            safe_collections.append({k:c.get(k) for k in ('id','source','scope','samplingTrack','selectionRule','sort','query','collectorVersion',
                'requestedStart','requestedEnd','coverageStart','coverageEnd','coverageComplete','startedAt','endedAt','status','pageCap','postCap',
                'missing','listedPosts','fetchedPosts','documents')})
        periods={}
        for name in ('older','previous','current'):
            w=issue[name];rs=[r for r in unique if w['start']<=r.get('day','')<=w['end']]
            day_states=[]
            for day in days(w['start'],w['end']):
                applicable=[c for c in collections if (c.get('requestedStart') or c.get('coverageStart') or '9999')<=day<=
                            (c.get('requestedEnd') or c.get('coverageEnd') or '0000')]
                complete=any(c.get('coverageComplete') and c['status']=='complete' and not c.get('missing') and
                             (c.get('coverageStart') or '9999')<=day<=(c.get('coverageEnd') or '0000') for c in applicable)
                observed=sum(r['day']==day for r in rs)
                state='success' if complete else 'partial' if observed or any(c['status']!='failed' for c in applicable) else 'failed' if applicable else 'not_collected'
                day_states.append(dict(day=day,state=state,originals=observed,collection_ids=[c['id'] for c in applicable]))
            authors={(r['source'],r['author_key']) for r in rs if r.get('author_key')}
            read_counts=Counter(r['reading']['status'] for r in rs)
            promotion=Counter('disclosed' if r['reading'].get('disclosed') else 'not_marked_not_proven_organic' for r in rs)
            texts=Counter(' '.join(r['text'].casefold().split()) for r in rs if r.get('text') and (r.get('record_type')=='post' or len(r['text'])>=80))
            periods[name]=dict(start=w['start'],end=w['end'],raw_versions=sum(w['start']<=r.get('day','')<=w['end'] for r in records),
                originals=len(rs),authors=len(authors),unknown_author_originals=sum(not r.get('author_key') for r in rs),
                roots=len({(r['source'],r.get('root_id') or r['record_id']) for r in rs}),record_types=dict(Counter(r.get('record_type','unknown') for r in rs)),
                promotions=dict(promotion),exact_repost_suspects=sum(max(0,n-1) for n in texts.values()),reading=dict(read_counts),
                daily=day_states,detector={k:v for k,v in w.items() if k!='evidence'},
                zero_state='nonzero' if w['documents'] else 'confirmed_zero' if all(x['state']=='success' for x in day_states) and not w['pendingDocuments'] else 'not_established')
        # Other items are optional context, never required for an individual issue.
        related=[c for c in run['candidates'] if c['panelId']==issue['panelId'] and c['signalId']!=signal_id and c['target'].get('featureId') and
                 c['target'].get('featureId')==issue['target'].get('featureId') and c['target'].get('itemId') in ITEMS and
                 c['target'].get('itemId')!=issue['target'].get('itemId') and c['current']['documents']][:3]
        candidates=[];pool=[];source_docs={};known=[]
        for c in [issue,*related]:
            t=c['target'];item,feature=t.get('itemId'),t.get('featureId') or ''
            valid=item in ITEMS and (not feature or valid_link(item,feature)) and t['kind'] in ('item','feature')
            target=dict(id=c['signalId'],item_id=item,feature_id=feature,label=t['label'],resolved=valid,main=c is issue,
                        raw_target=t,relation_ids=[])
            candidates.append(target)
            if valid:known.append(target)
            for pname in ('previous','current'):
                for e in c[pname]['evidence']:
                    did=e['documentId']
                    if did not in source_docs:
                        raw=db.execute('SELECT payload FROM documents WHERE id=?',(did,)).fetchone()
                        if not raw:raise ValueError('원문 버전이 없습니다.')
                        source_docs[did]=json.loads(raw[0])
                    r=source_docs[did]
                    if not e['quote'] or e['quote'] not in r['text'] or e['date']!=r['day'] or e['provenance']!=r['provenance']:
                        raise ValueError('원문 구절과 저장된 이슈 근거가 일치하지 않습니다.')
                    offset=r['text'].find(e['quote']);eid='e-'+digest([c['signalId'],did,e['quote']])[:20]
                    pool.append(dict(id=eid,kind='excerpt',candidate_id=c['signalId'],document_id=did,source=r['source'],
                        record_id=r['record_id'],url=r.get('url',''),day=r['day'],period=pname,provenance=r['provenance'],
                        quote=e['quote'],term=e['term'],sentiment=e['sentiment'],basis=e['basis'],item_id=item,feature_id=feature,
                        root_id=e['rootId'],author_id=digest([r['source'],r['author_key']])[:20] if r.get('author_key') else None,
                        start=offset,end=offset+len(e['quote']),original_sha256=digest(r['text']),
                        context=r['text'][max(0,offset-400):offset+len(e['quote'])+400],parent_context=r.get('parent_context','')[:1000]))
        ontology=graph(known)
        for c in candidates:
            if not c['resolved']:
                key='unresolved/'+c['id'];ontology['concepts'].append(dict(id=key,label=c['label'],axis='unresolved_expression'))
        pool=list({e['id']:e for e in pool}.values())
        from .corpus import manifest
        corpus=manifest(unique,candidates,ontology,periods,issue['readingVersion'])
        first=db.execute('SELECT issued_at FROM events WHERE signal_id=? ORDER BY cursor LIMIT 1',(signal_id,)).fetchone()
        result=dict(version=VERSION,issue={k:issue[k] for k in ('signalId','target','status','label','reasons','change','readingVersion','panelId','samplingTrack')},
            input=dict(kind='issue',detectionRunId=run_id,signalId=signal_id),
            detection_run_id=run_id,issued_at=run['issuedAt'],first_issued_at=first[0] if first else None,
            cutoff=run['dataCutoff'],observed_cutoff=run['observedCutoff'],provenance=run['provenance'],
            detector_version=run.get('detectorVersion','unknown'),policy=run['policy'],collections=safe_collections,periods=periods,
            candidates=candidates,ontology=ontology,evidence_pool=pool,corpus=corpus,
            source_manifest=dict(documents_sha256=digest(source_docs),corpus_sha256=digest(corpus),detection_sha256=digest(run),ledger_sha256=digest(safe_collections)),
            retrieval=dict(context=True,more_examples=len(pool)>8,related_items=bool(related),
                earlier_archive=True,network_collection=False,network_note='이 분석은 고정된 원장만 조회한다. 새 수집을 실행하지 않는다.'),
            scope_notes=['자료 현황은 서버가 수집 원장으로 계산했다. 날짜 범위만으로 완전 수집을 추정하지 않는다.',
                '광고 표시와 재공유는 출처 구성이다. 광고 표시 없음이 자발적 반응의 증명은 아니다.',
                '탐지기의 기존 제외 정책과 광고를 포함한 원장 현황을 분리한다. 원래 탐지 분모를 바꾸지 않는다.',
                '다른 품목의 근거는 별도 표본이다. 원래 이슈의 분모에 더하지 않는다. 이후 지속은 현재 자료로 확정하지 않는다.'])
        from .stored_context import attach
        from evidence_graph.service import attach as attach_relations
        return attach(attach_relations(result,dbpath))


def select(snapshot,expanded=False):
    """Deterministic strata selection; expansion only reads already frozen originals."""
    pool=snapshot['evidence_pool'];selected=[]
    per=8 if expanded else 2
    for c in snapshot['candidates']:
        for period in ('current','previous'):
            for sentiment in ('negative','positive','review','mention'):
                rows=[e for e in pool if e['candidate_id']==c['id'] and e['period']==period and e['sentiment']==sentiment]
                origins=set()
                for e in sorted(rows,key=lambda e:(e['day'],e['id']),reverse=True):
                    if e['root_id'] in origins:continue
                    origins.add(e['root_id']);selected.append(e)
                    if len(origins)>=per:break
    return selected


def target_counts(window):return window.get('target_counts',window.get('detector',{}))


def facts(snapshot):
    result=[]
    for name,w in snapshot['periods'].items():
        for key in ('originals','authors','unknown_author_originals','roots','exact_repost_suspects'):
            result.append(dict(id=f'f-{name}-{key}',kind='fact',period=name,metric=key,value=w[key],scope='source_panel_ledger',
                               start=w['start'],end=w['end']))
        for key in ('documents','authors','denominatorAuthors','denominatorDocuments','authorShare','pendingDocuments'):
            is_attribute=snapshot.get('input',{}).get('kind')=='attribute'
            result.append(dict(id=f'f-{name}-target-{key}',kind='fact',period=name,metric=key,value=target_counts(w)[key],scope='attribute_scope_literal_query' if is_attribute else 'frozen_detector_target',
                               start=w['start'],end=w['end'],zero_state=w['zero_state'],candidate_id=None if is_attribute else snapshot['candidates'][0]['id']))
    return result
