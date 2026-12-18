"""Register comparable collection profiles only from completed, dated chronological captures."""
from datetime import datetime,timedelta
import hashlib
import json


SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_profile_days(
 profile TEXT,batch TEXT,day TEXT,complete INTEGER,checked_at TEXT,PRIMARY KEY(profile,batch,day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS monitor_profile_documents(
 profile TEXT,batch TEXT,doc TEXT,PRIMARY KEY(profile,batch,doc)) WITHOUT ROWID;
"""


def prepare_tables(db):
    for stmt in SCHEMA.split(';'):
        if stmt.strip(): db.execute(stmt)


def instant(value):
    if not value: return None
    try: return datetime.fromisoformat(value.replace('Z','+00:00'))
    except (ValueError,TypeError): return None


def register(db,batch,capture):
    scope=capture.get('scope',{})
    hours=scope.get('commentWindowHours')
    if (scope.get('approved') is not True or scope.get('samplingMode')!='chronological'
            or scope.get('comparisonEligible') is not True or not isinstance(hours,(int,float)) or not 0<hours<=168):
        return
    fields=('source','url','selection','rootsPerDay','timezone','commentScope','commentWindowHours')
    if not all(scope.get(k) for k in fields): return
    version=hashlib.sha256(json.dumps({k:scope[k] for k in fields},sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:20]
    profile='collection:'+scope['source']+':'+version
    checked=instant(capture.get('collectedAt'))
    if not checked or checked.utcoffset() is None: return
    horizon=timedelta(hours=hours)
    roots={}
    rows=capture.get('documents',[])
    for row in rows:
        if row.get('record_type')=='post':
            t=instant(row.get('published_at'))
            if t and t.utcoffset() is not None and row.get('root_id'):
                roots[row['root_id']]=t
    eligible_days=set()
    for day in capture.get('days',[]):
        stamp=day.get('day','')
        dated=[t for t in roots.values() if t.date().isoformat()==stamp]
        ok=(day.get('complete') is True and day.get('commentsComplete') is True and not day.get('partialDay')
            and stamp<checked.date().isoformat() and len(dated)==scope['rootsPerDay'] and all(t+horizon<=checked for t in dated))
        db.execute('INSERT OR REPLACE INTO monitor_profile_days VALUES(?,?,?,?,?)',(profile,batch,stamp,int(ok),checked.isoformat()))
        if ok: eligible_days.add(stamp)
    for row in rows:
        root=roots.get(row.get('root_id'))
        published=instant(row.get('published_at'))
        if not root or root.date().isoformat() not in eligible_days or not published or published.utcoffset() is None or not root<=published<=root+horizon: continue
        source=row.get('source','')
        native=row.get('record_id') or row.get('id')
        if source=='dcinside':
            reply=row.get('record_type')!='post'
            source='dcinside_comment' if reply else source
            native=('comment:' if reply else '')+str(row.get('native_id',''))
        doc='observed/'+source+'/'+str(native)
        db.execute('INSERT OR IGNORE INTO monitor_profile_documents VALUES(?,?,?)',(profile,batch,doc))
