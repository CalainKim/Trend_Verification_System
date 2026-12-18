"""Transactional run claims, checkpoints, append-only events and paid-call claims."""
from contextlib import contextmanager
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid

from .snapshot import ROOT
from trend_poc.review import canonical,digest,now


class Store:
    def __init__(self,path=None):
        self.path=Path(path or os.environ.get('ISSUE_ANALYSIS_DB',ROOT/'private/local_demo/issue_analysis/runs.sqlite3'))
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.path,timeout=30);self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,input_hash TEXT UNIQUE,payload TEXT NOT NULL,worker TEXT,heartbeat TEXT,cancelled INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,run_id TEXT,at TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY,role TEXT,status TEXT,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS run_calls(run_id TEXT,call_id TEXT,PRIMARY KEY(run_id,call_id));
        ''')

    def __enter__(self):return self
    def __exit__(self,*args):self.db.close()

    def snapshot(self,value):
        key=digest(value)
        self.db.execute('INSERT OR IGNORE INTO snapshots VALUES(?,?)',(key,canonical(value)));self.db.commit();return key

    def get_snapshot(self,key):
        r=self.db.execute('SELECT payload FROM snapshots WHERE id=?',(key,)).fetchone()
        if not r:raise ValueError('분석 사본이 없습니다. 먼저 준비하세요.')
        value=json.loads(r[0])
        if digest(value)!=key:raise ValueError('분석 사본의 해시가 다릅니다.')
        return value

    def create(self,snapshot_id,options,versions):
        self.get_snapshot(snapshot_id);key=digest([snapshot_id,options,versions])
        state=dict(id='analysis-'+key[:24],snapshot_id=snapshot_id,input_hash=key,options=options,versions=versions,
            status='prepared',created_at=now(),steps=[],expanded=False,retrievals=[],unresolved=[],retry_epoch=0,final=None,error=None)
        self.db.execute('INSERT OR IGNORE INTO runs(id,input_hash,payload) VALUES(?,?,?)',(state['id'],key,canonical(state)));self.db.commit()
        return self.get(state['id'])

    def get(self,ident):
        r=self.db.execute('SELECT * FROM runs WHERE id=?',(ident,)).fetchone()
        if not r:raise ValueError('분석 실행을 찾을 수 없습니다.')
        state=json.loads(r['payload']);state['cancel_requested']=bool(r['cancelled'])
        if r['worker'] and r['heartbeat'] and (datetime.now(timezone.utc)-datetime.fromisoformat(r['heartbeat'])).total_seconds()>300:
            state['status']='interrupted';state['error']='작업자 응답이 끊겼습니다. 진행 중이던 호출의 과금 여부는 미확인입니다.'
        return state

    def save(self,state):
        self.db.execute('UPDATE runs SET payload=?,heartbeat=? WHERE id=?',(canonical(state),now(),state['id']));self.db.commit()

    def event(self,ident,kind,**fields):
        value=dict(type=kind,**fields)
        self.db.execute('INSERT INTO events(run_id,at,payload) VALUES(?,?,?)',(ident,now(),canonical(value)))
        self.db.execute('UPDATE runs SET heartbeat=? WHERE id=?',(now(),ident));self.db.commit()

    def events(self,ident,after=0):
        rows=self.db.execute('SELECT * FROM events WHERE run_id=? AND seq>? ORDER BY seq LIMIT 300',(ident,after)).fetchall()
        return [dict(json.loads(r['payload']),cursor=r['seq'],at=r['at']) for r in rows]

    def claim(self,ident):
        token=uuid.uuid4().hex
        with self.db:
            cur=self.db.execute('UPDATE runs SET worker=?,heartbeat=? WHERE id=? AND worker IS NULL',(token,now(),ident))
        return token if cur.rowcount else None

    def release(self,ident,token):
        self.db.execute('UPDATE runs SET worker=NULL WHERE id=? AND worker=?',(ident,token));self.db.commit()

    def cancel(self,ident):
        self.db.execute('BEGIN IMMEDIATE')
        row=self.db.execute('SELECT payload,worker FROM runs WHERE id=?',(ident,)).fetchone()
        if not row:self.db.rollback();raise ValueError('분석 실행을 찾을 수 없습니다.')
        state=json.loads(row['payload'])
        if row['worker'] is None and state['status']=='prepared':state['status']='cancelled'
        self.db.execute('UPDATE runs SET cancelled=1,payload=? WHERE id=?',(canonical(state),ident));self.db.commit()
        self.event(ident,'cancel_requested');return self.get(ident)

    def resume(self,ident,retry_failed=False):
        state=self.get(ident)
        if state['status'] not in ('failed','partial','cancelled','interrupted'):return state
        if state['status'] in ('failed','interrupted') and not retry_failed:raise ValueError('실패/중단 단계 재호출은 retryFailed=true로 명시하세요.')
        if not retry_failed and any(c['status'] in ('failed','running','cancelled') and c.get('attempt_count',0)>0 for c in self.calls(ident)):
            raise ValueError('전송이 시작된 중단 호출은 retryFailed=true로 명시해야 합니다.')
        if retry_failed:state['retry_epoch']+=1
        state.update(status='prepared',error=None)
        self.db.execute('UPDATE runs SET cancelled=0,worker=NULL,payload=? WHERE id=?',(canonical(state),ident));self.db.commit()
        self.event(ident,'resumed',retry_failed=retry_failed);return state

    def calls(self,ident):
        return [json.loads(r[0]) for r in self.db.execute('SELECT c.payload FROM calls c JOIN run_calls l ON l.call_id=c.id WHERE l.run_id=? ORDER BY c.rowid',(ident,))]
