"""Explicit, idempotent expression reviews. Corpus and ontology stores are read-only."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
from threading import Event, Thread
import time
from uuid import uuid4

from discovery.store import ROOT, digest, dumps
from issue_analysis.rate_limits import ProviderStop
from . import interest_term_model as model
from .interest_terms import review_input


LEASE = 180
ERROR_MESSAGES = {
    'unavailable':'선택한 판독 모델을 사용할 수 없습니다.',
    'interrupted':'이전 판독이 중단되었습니다. 다시 검토할 수 있습니다.',
    'invalid_citation':'모델이 선택한 근거를 저장 문장에서 확인할 수 없습니다.',
    'invalid_catalog_target':'모델의 연결 대상을 검토용 사전 항목에서 확인할 수 없습니다.',
    'invalid_decision':'모델 답변의 판정 형식을 확인할 수 없습니다.',
    'no_evidence':'이 기간에 검토할 용례를 확보하지 못했습니다.',
}


def review_file(dbpath=None, review_path=None):
    corpus = Path(dbpath or os.environ.get('DISCOVERY_DB') or ROOT/'private/discovery/signals.sqlite3').resolve()
    path = Path(review_path or os.environ.get('INTEREST_TERM_REVIEWS_DB') or
                corpus.with_name('interest-term-reviews.sqlite3')).resolve()
    if path == corpus or (path.exists() and corpus.exists() and path.samefile(corpus)):
        raise ValueError('표현 검토 저장소와 원문 저장소의 경로가 같습니다.')
    return path


def panel(scope):
    return digest([model.POLICY, scope['dataset'], scope.get('source') or 'all',
                   int(scope['days']), scope['end'], scope['windows']])


def error(code):
    return dict(code=code, message=ERROR_MESSAGES.get(code,'판독을 마치지 못했습니다. 다시 검토할 수 있습니다.'))


def public(row, cached=True):
    status = row['status']
    issue = json.loads(row['error']) if row['error'] else None
    if status=='running' and row['updated'] + LEASE < time.time():
        status, issue = 'pending', error('interrupted')
    return dict(reviewId=row['id'], termId=row['term'], status=status, provider=row['provider'], model=row['model'],
                result=json.loads(row['result']) if row['result'] else None, error=issue, cached=cached,
                reviewedScope=json.loads(row['scope']), fingerprint=row['fingerprint'])


def existing(path, where, args):
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=10)) as db:
        db.row_factory = sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='term_reviews'").fetchone():
            return []
        return db.execute('SELECT * FROM term_reviews WHERE '+where+
                          " ORDER BY (status='complete') DESC, updated DESC, id",args).fetchall()


def cached_reviews(scope, ids, dbpath=None, *, review_path=None):
    path = review_file(dbpath, review_path)
    if not ids or not path.is_file():
        return {}
    rows = existing(path, 'panel=?', (panel(scope),))
    from .interest_term_kanana import MODEL_VERSION
    wanted, result, fingerprints = set(ids), {}, {}
    for row in rows:
        term = row['term']
        if term not in wanted or term in result or (row['provider']=='local' and row['model']!=MODEL_VERSION):
            continue
        original = json.loads(row['scope'])
        if (original['version'],original['asOf']) != (scope['version'],scope['asOf']):
            # A current-day cutoff can advance with no change in the originals.
            if term not in fingerprints:
                packet = review_input(dict(scope,id=term),dbpath)
                fingerprints[term] = packet['fingerprint']
            if row['fingerprint'] != fingerprints[term]:
                continue
        result[term] = public(row)
    return result


def claim(path, ident, frozen, info, retry):
    path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path,timeout=20)) as db, db:
        db.row_factory = sqlite3.Row
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='collection_runs'").fetchone():
            raise ValueError('원문 수집 저장소에 표현 검토 결과를 쓸 수 없습니다.')
        db.execute('''CREATE TABLE IF NOT EXISTS term_reviews (
            id TEXT PRIMARY KEY,panel TEXT NOT NULL,term TEXT NOT NULL,fingerprint TEXT NOT NULL,
            scope TEXT NOT NULL,provider TEXT NOT NULL,model TEXT NOT NULL,status TEXT NOT NULL,
            owner TEXT,updated REAL NOT NULL,result TEXT,error TEXT)''')
        db.execute('CREATE INDEX IF NOT EXISTS term_panel ON term_reviews(panel,term)')
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM term_reviews WHERE id=?',(ident,)).fetchone()
        owner = uuid4().hex
        if row:
            old = public(row)
            if old['status']!='pending' or not retry:
                return None,old
            db.execute("""UPDATE term_reviews SET owner=?,status='running',updated=?,error=NULL,scope=? WHERE id=?""",
                       (owner,time.time(),dumps(frozen['scope']),ident))
        else:
            db.execute("""INSERT INTO term_reviews
                (id,panel,term,fingerprint,scope,provider,model,status,owner,updated)
                VALUES (?,?,?,?,?,?,?,'running',?,?)""",
                (ident,panel(frozen['scope']),frozen['id'],frozen['fingerprint'],dumps(frozen['scope']),
                 info['provider'],info['model'],owner,time.time()))
        return owner,None


@contextmanager
def heartbeat(path, ident, owner):
    stopped = Event()
    def touch():
        while not stopped.wait(LEASE/3):
            with closing(sqlite3.connect(path,timeout=10)) as db, db:
                db.execute("UPDATE term_reviews SET updated=? WHERE id=? AND owner=? AND status='running'",
                           (time.time(),ident,owner))
    thread = Thread(target=touch,daemon=True)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        thread.join()


def review_expression(params, dbpath=None, *, execute=False, review_path=None, client=None):
    """Reads never call models. Only a fresh explicit execution or explicit retry owns a claim."""
    frozen = review_input(params,dbpath)
    provider = params.get('provider','local')
    info = model.provider_info(provider, client)
    ident = 'term-review-' + digest([model.POLICY,panel(frozen['scope']),frozen['fingerprint'],
                                     frozen['id'],provider,info['model']])[:40]
    path = review_file(dbpath,review_path)
    if not execute:
        rows = existing(path, 'id=?', (ident,))
        if rows:
            return dict(public(rows[0]), **info)
        return dict(info,reviewId=ident,termId=frozen['id'],status='pending',result=None,error=None,cached=False,
                    reviewedScope=frozen['scope'],fingerprint=frozen['fingerprint'])
    owner, found = claim(path,ident,frozen,info,params.get('retry') is True)
    if found:
        return dict(found, **info)
    result, issue = None,None
    try:
        if not info['available']:
            raise ProviderStop('unavailable')
        if not frozen['evidence']:
            raise ProviderStop('no_evidence')
        with heartbeat(path,ident,owner):
            raw = model.classify(frozen,provider,info['model'],client)
            result = model.validate(raw,frozen)
    except ProviderStop as exc:
        issue = error(exc.code)
    except (ValueError, KeyError, TypeError):
        issue = error('invalid_decision')
    except Exception:
        # Model exceptions may contain excerpts, credentials or HTTP bodies.
        issue = error('model_failed')
    with closing(sqlite3.connect(path,timeout=20)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""UPDATE term_reviews SET status=?,result=?,error=?,owner=NULL,updated=?
                      WHERE id=? AND owner=?""",
                   ('pending' if issue else 'complete', dumps(result) if result else None,
                    dumps(issue) if issue else None,time.time(),ident,owner))
        row = db.execute('SELECT * FROM term_reviews WHERE id=?',(ident,)).fetchone()
        return dict(public(row,cached=False), **info)
