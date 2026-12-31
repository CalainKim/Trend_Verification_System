"""Read a fixed daily sample of real community threads by each record's publication date."""
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from functools import lru_cache
import json
import os
from pathlib import Path

from discovery.store import KST, ROOT
from .interest_catalog import file_version
from .service import excluded


DATASET = 'observed-published'
DEFAULT_PATH = ROOT/'private/discovery/published-panel.json'
TYPES = {'post':'post', 'comment':'comment', 'reply':'reply'}


def panel_path():
    return Path(os.environ.get('INTEREST_PUBLISHED_PANEL') or DEFAULT_PATH)


def timestamp(raw):
    if not isinstance(raw,str) or 'T' not in raw and ' ' not in raw:
        raise ValueError('게시·수집 시각을 확인하세요.')
    value = datetime.fromisoformat(raw.replace('Z','+00:00'))
    return value.replace(tzinfo=KST) if value.tzinfo is None else value.astimezone(KST)


@lru_cache(maxsize=3)
def manifest(path, version):
    if version is None:
        return {}
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    approved = data.get('fashionScope',{})
    if (data.get('schemaVersion') != 1 or not data.get('source') or not data.get('sourceLabel')
            or not data.get('scopeUrl') or not isinstance(approved,dict) or approved.get('approved') is not True
            or approved.get('url')!=data['scopeUrl']
            or not all(approved.get(k) for k in ('url','reason','checkedAt'))
            or not all(not excluded({'source':data['source'], 'url':url}) for url in (data['scopeUrl'],approved['url']))
            or not data.get('selectionRule') or type(data.get('rootsPerDay')) is not int or data['rootsPerDay']<1
            or not isinstance(data.get('days'),list) or not isinstance(data.get('documents'),list)):
        raise ValueError('게시일 회고 표본의 승인 출처와 일별 수집 명세를 확인하세요.')
    date.fromisoformat(data['dataThrough'])
    timestamp(data['collectedAt'])
    return data


def latest_cutoff(path):
    data = manifest(path, file_version(path))
    if not data:
        return datetime.now(KST)
    return min(datetime.combine(date.fromisoformat(data['dataThrough']),time.max,KST),
               timestamp(data['collectedAt']))


def date_range(window):
    start,end = (date.fromisoformat(window[k]) for k in ('start','end'))
    return [(start+timedelta(days=i)).isoformat() for i in range((end-start).days+1)]


def _windows(windows, completed, selections, quota):
    result = {}
    for period, window in windows.items():
        days = date_range(window)
        complete = sum(completed.get(d,False) for d in days)
        result[period] = dict(window, days=len(days), completeDays=complete, complete=complete==len(days),
            selectedRoots=sum(len(selections.get(d,())) for d in days), expectedRoots=quota*len(days),
            records=dict(posts=0,comments=0,replies=0,documents=0,duplicates=0))
    return result


def load(path, selected, windows, cutoff):
    data = manifest(path,file_version(path))
    source = data.get('source')
    if selected!='all' and selected!=source:
        raise ValueError('선택할 수 없는 회고 표본 출처입니다.')
    labels = {source:data['sourceLabel']} if source else {}
    quota = data.get('rootsPerDay',0)
    followup = data.get('followupHours')
    if data and (type(followup) not in (int,float) or followup<=0):
        raise ValueError('회고 표본의 댓글 추적 시간을 확인하세요.')
    collected = timestamp(data['collectedAt']) if data else None
    daily = {d['day']:d for d in data.get('days',())}
    if len(daily)!=len(data.get('days',())):
        raise ValueError('회고 표본의 게시일이 중복되었습니다.')
    selected_ids = {day:{str(i) for i in d.get('selectedRootIds',())} for day,d in daily.items()}
    originals = []
    roots_by_key = {}
    for raw in data.get('documents',()):
        if (raw.get('provenance','observed')!='observed' or raw.get('source',source)!=source
                or excluded(raw) or not raw.get('id') or not raw.get('text','').strip()):
            continue
        published, observed = timestamp(raw['published_at']), timestamp(raw['first_observed_at'])
        if observed< published or observed>collected or published>collected:
            continue
        day = published.date().isoformat()
        kind = TYPES.get(raw.get('record_type'))
        if not kind:
            continue
        ident = str(raw['id'])
        native = str(raw.get('record_id') or ident)
        item = dict(raw,id=ident, record_id=native, source=source, day=day, record_type=kind,
                    provenance='observed',published_at=published.isoformat(), first_observed_at=observed.isoformat())
        originals.append((item,published))
        if kind=='post' and {ident,native}.intersection(selected_ids.get(day,())):
            for key in (ident,native):
                if key in roots_by_key and roots_by_key[key][0]['id']!=ident:
                    raise ValueError('회고 표본의 원글 식별자가 중복되었습니다.')
                roots_by_key[key] = item,published

    selections = {}
    completed = {}
    for day,d in daily.items():
        ids = selected_ids[day]
        roots = {roots_by_key[i][0]['id']:roots_by_key[i] for i in ids if i in roots_by_key
                 and roots_by_key[i][0]['day']==day}
        selections[day] = set(roots)
        # Each selected root needs its entire follow-up before both verified
        # collection and the real publication cutoff, wherever its day falls.
        mature = all(t+timedelta(hours=followup)<=min(cutoff,timestamp(
                     root.get('followupCheckedAt') or root['first_observed_at'])) for root,t in roots.values())
        completed[day] = bool(d.get('complete') is True and d.get('commentsComplete') is True
                         and d.get('selectionRule',data['selectionRule'])==data['selectionRule']
                         and d.get('rootsPerDay',quota)==quota and len(ids)==len(roots)==quota
                         and day<=data['dataThrough'] and mature)
    lower = min(w['start'] for w in windows.values())
    visible = []
    by_id = {}
    native_ids = set()
    duplicates = Counter()
    for doc, published in originals:
        day = doc['day']
        if not lower<=day<=windows['current']['end'] or published>cutoff:
            continue
        root_key = str(doc.get('root_id') or (doc['id'] if doc['record_type']=='post' else ''))
        root = roots_by_key.get(root_key)
        if not root:
            continue
        root_doc, root_date = root
        if doc['record_type']=='post' and doc['id']!=root_doc['id']:
            continue
        last_possible = published+timedelta(seconds=59) if doc.get('timestamp_precision')=='minute' else published
        if last_possible<root_date or published>root_date+timedelta(hours=followup):
            continue
        if last_possible>root_date+timedelta(hours=followup):
            # The original only resolves this boundary minute, not whether the
            # comment arrived within six hours. Preserve it in the archive.
            completed[day] = False
            continue
        doc['root_id'] = root_doc['id']
        if doc['record_type']=='comment' and (doc.get('depth',0) or
                str(doc.get('parent_id') or root_doc['id']) not in (root_doc['id'],root_doc['record_id'])):
            doc['record_type']='reply'
        if doc['id'] in by_id:
            if by_id[doc['id']]!=doc:
                raise ValueError('같은 회고 문서 ID에 다른 원문이 저장되어 있습니다.')
            duplicates[day]+=1
            continue
        native_key = (doc['record_type']=='post',doc['record_id'])
        if native_key in native_ids:
            duplicates[day]+=1
            continue
        native_ids.add(native_key)
        by_id[doc['id']] = doc
        visible.append(doc)
    states = _windows(windows,completed,selections,quota)
    for p,w in states.items():
        w['records']['duplicates']=sum(duplicates[d]+int(daily.get(d,{}).get('duplicateRecords',0)) for d in date_range(w))
    sample = dict(start=min(daily,default=None),end=max(daily,default=None),
        sourceLabel=labels.get(source),selectionRule=data.get('selectionRule'),rootsPerDay=quota,
        collectedAt=data.get('collectedAt'),latestPublicationDate=data.get('dataThrough'),
        followupHours=followup,windows=states)
    audit = dict(dateBasis='published',sample=sample, unapprovedCollections=0,backfillDocuments=0,backfillBySource=[],
                 excludedSources=[],dayCoverage={d:completed.get(d,False) for d in date_range(windows['current'])})
    return visible,list(labels),labels,{p:w['complete'] for p,w in states.items()},audit


def sample_metrics(audit, visible, graph):
    """Expose the same exact document population used for ranking and detail."""
    sample = audit['sample']
    for p,window in sample['windows'].items():
        counts = Counter(graph.docs[i]['record_type'] for i in graph.windows[p])
        records = window['records']
        records.update(posts=counts['post'], comments=counts['comment'], replies=counts['reply'],
                       documents=sum(counts.values()))
        records['duplicates'] += sum(window['start']<=row['day']<=window['end'] for row in visible) - records['documents']
