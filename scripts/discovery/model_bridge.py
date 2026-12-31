"""Bridge immutable discovery originals to the existing BERT/Kanana queue.

Reader configuration is isolated per module instance; the running UI's fast mode
and profile file are never modified. Original payloads and rule readings remain.
"""
from collections import Counter
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts/reaction_demo'))
VERSION='discovery-common-reader-bridge-v2-topic-only'


def reader(mode=None,dbpath=None):
    name='_issue_reader_'+uuid.uuid4().hex
    spec=importlib.util.spec_from_file_location(name,ROOT/'scripts/reaction_demo/model_readings.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    if mode:module.configure(mode)
    if dbpath:module.DB=Path(dbpath)
    return module


def original(record):
    from tag_reader import tagged_spans
    text=record.get('text',record.get('body',''))
    hits=tagged_spans(text)
    # Parent text is context only. Never copy its item, feature or sentiment.
    return dict(provenance=record['provenance'],source=record['source'],record_id=record['record_id'],
        day=record['day'],text=text,parent_context=record.get('parent_context') or '',hits=hits,
        url=record.get('url',''),origin_id=record.get('root_id') or record['record_id'],
        bridge=dict(version=VERSION,document_id=record['id'],body_sha256=hashlib.sha256(text.encode()).hexdigest(),
            parent_sha256=hashlib.sha256((record.get('parent_context') or '').encode()).hexdigest()))


def valid_result(row,result,model):
    if result.get('models',{}).get('version')!=model.VERSION:return False
    if result.get('outcome')=='no_candidates' and model.candidates(row):return False
    allowed={(h['item_id'],h['feature_id'],h['quote'],h['start'],h['end']) for h in model.candidates(row)}
    for h in result.get('decisions',[]):
        if (h['item_id'],h['feature_id'],h['quote'],h['start'],h['end']) not in allowed:return False
        if row['text'][h['start']:h['end']]!=h['quote']:return False
    for s in result.get('spans',[]):
        if type(s['start']) is not int or type(s['end']) is not int or not 0<=s['start']<s['end']<=len(row['text']) or row['text'][s['start']:s['end']]!=s['text']:return False
    return True


def lookup(records,dbpath=None,mode=None):
    models=[reader(m,dbpath) for m in ([mode] if mode else ['dual','fast'])];path=models[0].DB;result={}
    if not path.exists():return {r['id']:dict(status='unprocessed',mode=None) for r in records}
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        for record in records:
            row=original(record);matches=[]
            for model in models:
                key=model.identity(row);saved=db.execute('SELECT * FROM readings WHERE key=?',(key,)).fetchone()
                # Older candidate annotations can be reused only when every identity component matches.
                if saved is None:
                    for candidate in db.execute('SELECT * FROM readings WHERE source=? AND record_id=? AND version=?',(row['source'],row['record_id'],model.VERSION)):
                        previous=json.loads(candidate['input_json'])
                        if all(previous.get(k,'')==row.get(k,'') for k in ('text','parent_context','provenance','day')) and model.candidates(previous)==model.candidates(row):saved=candidate;break
                if saved:
                    value=json.loads(saved['result_json']) if saved['result_json'] else {}
                    status=saved['status']
                    if status=='complete' and not valid_result(row,value,model):status='incompatible'
                    matches.append(dict(status=status,mode=model.MODE,key=saved['key'],models=model.MODELS,
                        updated_at=saved['updated_at'],result=value if status=='complete' else None,
                        parent_context_complete=len(row['parent_context'])<=600,
                        note='공통 모델 처리 완료는 정확성 검증이 아닙니다. fast는 카나나 미실행이며 후보 없음도 무반응 증명이 아닙니다.'))
            result[record['id']]=next((x for x in matches if x['status']=='complete'),matches[0] if matches else dict(status='unprocessed',mode=None))
    return result


def enqueue(records,mode=None,dbpath=None,priority=20):
    model=reader(mode,dbpath);keys=[];inserted=0
    with model.connect() as db:
        db.execute('CREATE TABLE IF NOT EXISTS discovery_sources(document_id TEXT,reading_key TEXT,body_hash TEXT,parent_hash TEXT,bridge_version TEXT,PRIMARY KEY(document_id,reading_key))')
        for record in records:
            row=original(record);key=model.identity(row);keys.append(key)
            inserted+=db.execute("""INSERT OR IGNORE INTO readings
                (key,version,provenance,source,record_id,day,status,input_json,updated_at,priority)
                VALUES (?,?,?,?,?,?,'pending',?,?,?)""",(key,model.VERSION,row['provenance'],row['source'],row['record_id'],row['day'],model.encoded(row),model.now(),priority)).rowcount
            db.execute('INSERT OR IGNORE INTO discovery_sources VALUES(?,?,?,?,?)',(record['id'],key,row['bridge']['body_sha256'],row['bridge']['parent_sha256'],VERSION))
    return dict(keys=keys,inserted=inserted,mode=model.MODE,models=model.MODELS,database=str(model.DB),version=VERSION)


def enqueue_collection(store,run):
    records=[dict(json.loads(r['payload']),id=r['id']) for r in store.db.execute('SELECT d.id,d.payload FROM documents d JOIN run_documents r ON r.document_id=d.id WHERE r.run_id=?',(run['id'],))]
    # Temporary discovery DBs get a sibling model DB, never the user's real model store.
    canonical=(ROOT/'private/discovery/signals.sqlite3').resolve()
    dbpath=Path(os.environ['REACTION_READINGS_DB']) if os.environ.get('REACTION_READINGS_DB') else None if store.path.resolve()==canonical else store.path.with_name('common-model-readings.sqlite3')
    info=enqueue(records,dbpath=dbpath)
    return {k:v for k,v in info.items() if k!='keys'}|dict(originals=len(records),status='queued',inference_started=False)


def run_records(records,mode='dual',dbpath=None,device='cpu',threads=6):
    info=enqueue(records,mode,dbpath);model=reader(mode,info['database'])
    model.run_worker(threads=threads,device=device,keys=info['keys'])
    return dict(**info,statuses=dict(Counter(x['status'] for x in lookup(records,info['database'],mode=mode).values())))
