"""Attribute-origin snapshots without creating detection runs, events or signal IDs."""
from collections import Counter
from contextlib import closing
from datetime import date,timedelta
import json
import os
from pathlib import Path
import sqlite3

from .snapshot import ROOT,days
from .corpus import manifest
from common import VOCAB,ITEMS
from detail_flow import valid_link
from reasoning_evidence import graph,dictionary
from trend_poc.review import digest
from tag_reader import tagged_spans
from .stored_context import attach,excluded_source
from . import corpus_archive,style_archive


def db_path(value=None):return Path(value or os.environ.get('DISCOVERY_DB',ROOT/'private/discovery/signals.sqlite3'))


def metadata():
    _,version=dictionary();path=db_path();last=None;channels=[]
    if path.exists():
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            rows=[v for r in db.execute('SELECT payload FROM documents') if not excluded_source(v:=json.loads(r[0]))]
            last=max((r.get('day','') for r in rows if r['provenance']=='observed'),default=None)
            channels=sorted({r['source'] for r in rows})
    if style_archive.path().is_file():
        channels.append(style_archive.CHANNEL)
    if corpus_archive.DATABASE.is_file():
        channels.append(corpus_archive.CHANNEL)
    if corpus_archive.EXPANDED_DATABASE.is_file():
        channels.append(corpus_archive.EXPANDED_CHANNEL)
    return dict(dictionaryVersion=version,attributes=[dict(id=k,label=v['label'],axis=v['axis']) for k,v in VOCAB.items() if v['axis']!='item'],
        channels=channels,channelLabels={style_archive.CHANNEL:style_archive.LABEL,corpus_archive.CHANNEL:corpus_archive.LABEL,
            corpus_archive.EXPANDED_CHANNEL:'15만 건 원문 보관본'},latestDay=last,items=ITEMS)


def prepare(body,dbpath=None):
    attribute=body.get('attributeId');_,version=dictionary()
    if attribute not in VOCAB or VOCAB[attribute]['axis']=='item':raise ValueError('실제 온톨로지 속성 ID를 선택하세요.')
    if body.get('dictionaryVersion') and body['dictionaryVersion']!=version:raise ValueError('사전 버전이 변경됐습니다. 다시 조회하세요.')
    start,end=date.fromisoformat(body['start']),date.fromisoformat(body['end'])
    if start>end:raise ValueError('시작일과 종료일을 확인하세요.')
    source=body.get('source','observed');channel=body.get('channel','all');item=body.get('itemId') or None
    if source not in ('observed','synthetic'):raise ValueError('실측과 합성 자료를 나누어 선택하세요.')
    allowed=[i for i in ITEMS if valid_link(i,attribute)]
    if item and item not in allowed:raise ValueError('선택 속성을 적용할 수 없는 품목입니다.')
    if item:allowed=[item]
    size=(end-start).days+1;windows={p:dict(start=str(start-timedelta(days=size*n)),end=str(end-timedelta(days=size*n))) for p,n in [('older',2),('previous',1),('current',0)]}
    records=[];collections=[];path=db_path(dbpath)
    frozen_archive = channel in (corpus_archive.CHANNEL, corpus_archive.EXPANDED_CHANNEL)
    if channel == style_archive.CHANNEL or frozen_archive:
        if channel == style_archive.CHANNEL and source != 'observed':
            raise ValueError('착장 보관본은 실제 수집 자료입니다.')
        forms = [x.casefold() for x in [VOCAB[attribute]['label'], *VOCAB[attribute].get('aliases', [])]]
        first = windows['older']['start']
        archive_rows = (style_archive.records(first, str(end)) if channel == style_archive.CHANNEL
                        else corpus_archive.records(first, str(end), source, channel))
        for record in archive_rows:
            body_text = record['text'] or ''
            if source == 'synthetic':
                hits = record.pop('hits')
            else:
                hits = tagged_spans(body_text) if any(form in body_text.casefold() for form in forms) else []
            record['attribute_hits'] = [h for h in hits if h['feature_id'] == attribute and h['item_id'] in allowed]
            records.append(record)
    elif path.exists():
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            db.row_factory=sqlite3.Row;db.execute('BEGIN');latest={}
            for row in db.execute('SELECT * FROM documents ORDER BY first_observed_at,id'):
                r=json.loads(row['payload'])
                if excluded_source(r):continue
                if r['provenance']!=source or channel!='all' and r['source']!=channel:continue
                if not windows['older']['start']<=r.get('day','')<=str(end):continue
                # Only resolve literal targets, preserving uncertainty; no model or network call.
                hs=tagged_spans(r['text']);hits=[dict(target=dict(kind='feature',itemId=h['item_id'],featureId=h['feature_id']),**h) for h in hs]
                saved=db.execute('SELECT payload FROM readings WHERE document_id=? ORDER BY rowid DESC LIMIT 1',(row['id'],)).fetchone()
                reading=json.loads(saved[0]) if saved else dict(status='unprocessed',hits=[])
                latest[row['source_key']]=dict(r,id=row['id'],reading=reading,attribute_hits=[h for h in hits if h['feature_id']==attribute and h['item_id'] in allowed])
            records=list(latest.values())
            member_ids={r[0] for record in records for r in db.execute('SELECT run_id FROM run_documents WHERE document_id=?',(record['id'],))}
            for row in db.execute('SELECT payload FROM collection_runs'):
                c=json.loads(row[0])
                if excluded_source(c):continue
                if c.get('provenance','observed')==source and (channel=='all' or c['source']==channel):collections.append(c)
    observed_items=sorted({h['item_id'] for r in records for h in r['attribute_hits']})
    candidates=[dict(id='attribute:'+attribute+':'+i,item_id=i,feature_id=attribute,label=ITEMS[i]+' / '+VOCAB[attribute]['label'],
        main=n==0,resolved=True,raw_target=dict(kind='feature',itemId=i,featureId=attribute,label=VOCAB[attribute]['label']),relation_ids=[]) for n,i in enumerate(observed_items or allowed)]
    ontology=graph(candidates)
    if not candidates:
        candidates=[dict(id='attribute:'+attribute,item_id=None,feature_id=attribute,label=VOCAB[attribute]['label'],main=True,resolved=False,raw_target=dict(kind='feature',itemId=None,featureId=attribute,label=VOCAB[attribute]['label']),relation_ids=[])]
        ontology['concepts'].append(dict(id=attribute,label=VOCAB[attribute]['label'],axis=VOCAB[attribute]['axis'],aliases=VOCAB[attribute].get('aliases',[])))
    pool=[];periods={}
    for name,w in windows.items():
        rows=[r for r in records if w['start']<=r['day']<=w['end']];selected=[r for r in rows if r['attribute_hits']]
        originals_by_day=Counter(r['day'] for r in rows)
        daily=[]
        for day in days(w['start'],w['end']):
            applicable=[c for c in collections if (c.get('requestedStart') or c.get('coverageStart') or '9999')<=day<=(c.get('requestedEnd') or c.get('coverageEnd') or '0000')]
            # Completeness requires every contributing collection to explicitly cover this day.
            complete=bool(applicable) and all(c.get('coverageComplete') and c['status']=='complete' and not c.get('missing') and (c.get('coverageStart') or '9999')<=day<=(c.get('coverageEnd') or '0000') for c in applicable)
            observed=originals_by_day[day]
            state='success' if complete else 'partial' if observed or any(c['status']!='failed' for c in applicable) else 'failed' if applicable else 'not_collected'
            daily.append(dict(day=day,state=state,originals=observed,collection_ids=[c['id'] for c in applicable]))
        pending=sum(r['reading']['status'] not in ('complete','no_candidate') for r in rows)
        counts=dict(documents=len(selected),authors=len({(r['source'],r['author_key']) for r in selected if r.get('author_key')}),
            origins=len({(r['source'],r.get('root_id') or r['record_id']) for r in selected}),pendingDocuments=pending,
            denominatorDocuments=len(rows),denominatorAuthors=len({(r['source'],r['author_key']) for r in rows if r.get('author_key')}),
            authorShare=None,largestOriginShare=0,sentiments={s:sum(any(h['sentiment']==s for h in r['attribute_hits']) for r in selected) for s in ('positive','negative','mention')},
            basis='synthetic_design' if frozen_archive and source=='synthetic' else 'literal_attribute_target_query_not_detection')
        periods[name]=dict(**w,originals=len(rows),raw_versions=len(rows),authors=counts['denominatorAuthors'],
            unknown_author_originals=sum(not r.get('author_key') for r in rows),roots=len({(r['source'],r.get('root_id') or r['record_id']) for r in rows}),
            record_types=dict(Counter(r.get('record_type','unknown') for r in rows)),reading=dict(Counter(r['reading']['status'] for r in rows)),
            promotions=dict(Counter('disclosed' if r['reading'].get('disclosed') else 'not_marked_not_proven_organic' for r in rows)),
            exact_repost_suspects=sum(n-1 for n in Counter(r['text'] for r in rows if len(r['text'])>=80).values()),daily=daily,target_counts=counts,
            zero_state='nonzero' if selected else 'confirmed_zero' if all(x['state']=='success' for x in daily) and not pending else 'not_established')
        for r in selected:
            for h in r['attribute_hits']:
                c=next(c for c in candidates if c['item_id']==h['item_id']);offset=r['text'].find(h['quote'])
                pool.append(dict(id='attribute-e-'+digest([c['id'],r['id'],offset,h['quote']])[:20],kind='excerpt',candidate_id=c['id'],document_id=r['id'],
                    source=r['source'],record_id=r['record_id'],url=r.get('url',''),day=r['day'],period=name,provenance=source,quote=h['quote'],term=h['term'],
                    sentiment=h['sentiment'],basis='synthetic_design' if frozen_archive and source=='synthetic' else 'literal_attribute_query',item_id=h['item_id'],feature_id=attribute,root_id=r.get('root_id') or r['record_id'],
                    author_id=digest([r['source'],r['author_key']])[:20] if r.get('author_key') else None,start=offset,end=offset+len(h['quote']),original_sha256=digest(r['text']),
                    context=r['text'][max(0,offset-400):offset+len(h['quote'])+400],parent_context=r.get('parent_context','')))
    safe=[{k:c.get(k) for k in ('id','source','scope','samplingTrack','selectionRule','sort','query','collectorVersion','requestedStart','requestedEnd','coverageStart','coverageEnd','coverageComplete','startedAt','endedAt','status','pageCap','postCap','missing','documents')} for c in collections]
    corpus=manifest(records,candidates,ontology,periods,'attribute-literal-query-v1',include_unprocessed=False,forced_ids={r['id'] for r in records if r['attribute_hits']})
    query=dict(kind='attribute',attributeId=attribute,dictionaryVersion=version,start=str(start),end=str(end),source=source,channel=channel,itemId=item)
    result=dict(version='attribute-snapshot-v1',input=query,issue=dict(target=dict(kind='attribute',featureId=attribute,label=VOCAB[attribute]['label']),
        status='attribute_query',label='선택 속성',reasons=['사전 속성 조회이며 탐지 이벤트가 아닙니다.','이 조회의 출처 혼합을 패널별 변화 검증으로 일반화하지 않습니다.'],
        change=dict(comparable=False),readingVersion='attribute-literal-query-v1',samplingTrack='attribute_scope'),
        cutoff=str(end),observed_cutoff=None,provenance=source,collections=safe,periods=periods,candidates=candidates,ontology=ontology,corpus=corpus,evidence_pool=pool,
        source_manifest=dict(documents_sha256=digest(records),ledger_sha256=digest(safe),dictionary_sha256=version),
        retrieval=dict(context=True,more_examples=len(pool)>8,related_items=len({e['item_id'] for e in pool})>1,earlier_archive=True,network_collection=False),
        scope_notes=['속성 ID와 사전 버전, 기간, 출처로 보관 원문을 조회했다. 탐지 실행이나 이슈 ID를 생성하지 않았다.','품목 적용 관계와 실제 관측은 별도다.','광고 포함 원장 구성과 모델 판독 상태를 보존한다.'])
    if channel == style_archive.CHANNEL:
        result['scope_notes'].append(style_archive.NOTE)
        result['issue']['reasons'] = [style_archive.NOTE]
        result['source_manifest']['date_basis'] = 'published_retrospective'
        result['source_manifest']['last_collected_at'] = max((r['first_observed_at'] for r in records), default=None)
    if frozen_archive:
        label = '15만 건' if channel==corpus_archive.EXPANDED_CHANNEL else '10만 건'
        note = (label+' 보관본에서 승인된 패션 출처의 실제 글을 게시일로 조회했습니다. 품목과 특징이 있는 글을 선별한 표본입니다.'
                if source=='observed' else label+' 보관본의 합성 문장입니다. 날짜, 품목과 특징의 연결, 반응은 시험용 설계값입니다.')
        result['issue']['reasons'] = [note]
        result['scope_notes'].append(note)
        result['source_manifest']['date_basis'] = 'published_retrospective' if source=='observed' else 'synthetic_design'
    return attach(result)
