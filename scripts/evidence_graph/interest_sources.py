"""Select the same approved collection panels across KST first-observation windows."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta
import json
import sqlite3

from discovery.detector import coverage, panel_key
from discovery.store import KST
from . import interest_fixture
from .service import eligible, excluded


def local_time(value):
    parsed=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    return parsed.replace(tzinfo=KST) if parsed.tzinfo is None else parsed.astimezone(KST)


def panel_covers(runs, window):
    start=local_time(window['start']).date()
    end=local_time(window['end']).date()
    return coverage(runs,start,end)['complete']


def ledger(path, provenance, cutoff, windows):
    if not path.is_file():
        return [], {}, 0
    groups=defaultdict(list)
    documents={}
    rejected=0
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute('BEGIN')
        memberships=defaultdict(set)
        for row in db.execute('SELECT payload FROM collection_runs'):
            run=json.loads(row[0])
            if run.get('provenance','observed') != provenance:
                continue
            approval=run.get('fashionScope')
            url=approval.get('url','') if isinstance(approval,dict) else ''
            if not eligible(run) or not run.get('source') or excluded({'url':url}):
                rejected+=1
                continue
            # Coverage from a collection completed after an historical cutoff
            # cannot establish a denominator that was known at the cutoff.
            finished=run.get('endedAt') or run.get('startedAt')
            if finished and local_time(finished)>cutoff:
                continue
            panel=(run['source'],panel_key(run))
            groups[panel].append(run)
            for (did,) in db.execute('SELECT document_id FROM run_documents WHERE run_id=?',(run['id'],)):
                memberships[did].add(panel)
        if not memberships:
            return [],groups,rejected
        versions=defaultdict(list)
        for row in db.execute('SELECT * FROM documents ORDER BY first_observed_at,id'):
            panels=memberships.get(row['id'])
            if not panels:
                continue
            observed=local_time(row['first_observed_at'])
            if observed>cutoff:
                continue
            item=json.loads(row['payload'])
            if item.get('provenance','observed')!=provenance or excluded(item):
                continue
            versions[row['source_key']].append((observed,row['id'],item,panels))
        # A later edit must neither create new interest nor rewrite the account
        # of a prior period with information unavailable at its historical cutoff.
        for source_key,history in versions.items():
            history.sort(key=lambda v:(v[0],v[1]))
            first=history[0][0]; day=first.date().isoformat()
            window=next((w for w in windows.values() if w['start']<=day<=w['end']),None)
            if not window:continue
            end=datetime.combine(local_time(window['end']).date(),cutoff.time(),KST)
            visible=[v for v in history if v[0]<=end]
            if not visible:continue
            _,did,item,_=visible[-1]
            item.update(id=did,source_key=source_key,first_observed_at=first.isoformat(),day=day,
                        _end=end,_panels=set().union(*(v[3] for v in visible)))
            documents[source_key]=item
        for item in documents.values():
            row=db.execute('SELECT payload FROM readings WHERE document_id=? ORDER BY rowid DESC LIMIT 1',
                           (item['id'],)).fetchone()
            if row:
                saved=json.loads(row[0])
                if not saved.get('readAt') or local_time(saved['readAt'])<=item['_end']:
                    item['reading']=saved
    return list(documents.values()),groups,rejected


def load(path, dataset, selected, windows, cutoff):
    if dataset=='observed-published':
        from .interest_published import load as load_published
        return load_published(path,selected,windows,cutoff)
    first=min(w['start'] for w in windows.values())
    current_start=local_time(windows['current']['start']).date()
    days=[current_start+timedelta(days=i) for i in range((cutoff.date()-current_start).days+1)]
    if dataset=='synthetic':
        docs=list(interest_fixture.records(local_time(first).date(),cutoff.date()))
        docs=[d for d in docs if local_time(d['first_observed_at'])<=cutoff]
        sources=interest_fixture.SOURCES
        if selected!='all':
            if selected not in sources:raise ValueError('선택할 수 없는 출처입니다.')
            docs=[d for d in docs if d['source']==selected]
        covered={k: w['start']>=str(interest_fixture.FIRST) and w['end']<=str(interest_fixture.LAST) for k,w in windows.items()}
        audit=dict(unapprovedCollections=0,backfillDocuments=0,backfillBySource=[],excludedSources=[],
                   dayCoverage={str(d):interest_fixture.FIRST<=d<=interest_fixture.LAST for d in days})
        return docs, list(sources) if selected=='all' else [selected], sources, covered, audit

    docs,groups,rejected=ledger(path,'synthetic' if dataset=='synthetic-ledger' else 'observed',cutoff,windows)
    labels={source:source for source,_ in groups}
    labels.update({k:v for k,v in {'dcinside':'의류 커뮤니티', 'eomisae':'어미새', 'musinsa_review':'구매 후기'}.items() if k in labels})
    if selected!='all' and selected not in labels:raise ValueError('선택할 수 없는 출처입니다.')
    panels={p:runs for p,runs in groups.items() if selected in ('all',p[0])}
    stable={p:runs for p,runs in panels.items() if runs[0].get('samplingTrack')=='baseline'
            and all(panel_covers(runs,windows[w]) for w in ('previous','current'))}
    active=stable or panels
    excluded_sources=sorted({p[0] for p in panels}-{p[0] for p in stable})
    # Incomplete or exploratory panels can still be inspected when no comparison exists.
    # Never merge them with panels that have a comparable historical denominator.
    filtered=[]
    backfills=defaultdict(list)
    for d in docs:
        if not d['_panels'].intersection(active) or d['day']<first:continue
        window=next((w for w in windows.values() if w['start']<=d['day']<=w['end']),None)
        if not window:continue
        try:
            published=local_time(d['published_at']).date().isoformat() if d.get('published_at') else None
        except ValueError:
            published=None
        if d.get('backfill') or (published and published<window['start']):
            if window is windows['current']:
                backfills[d['source']].append((published,d['day']))
            continue
        filtered.append({k:v for k,v in d.items() if not k.startswith('_')})
    covered={k:bool(stable) and all(panel_covers(runs,w) for runs in stable.values()) for k,w in windows.items()}
    day_coverage={str(d):bool(active) and all(runs[0].get('samplingTrack')=='baseline' and coverage(runs,d,d)['complete']
                                              for runs in active.values()) for d in days}
    backlog=[]
    for source, dates in sorted(backfills.items()):
        published=sorted(p for p,_ in dates if p)
        collected=sorted(c for _,c in dates)
        backlog.append(dict(source=source,documents=len(dates),firstCollected=collected[0],lastCollected=collected[-1],
                            earliestPublished=published[0] if published else None,latestPublished=published[-1] if published else None))
    audit=dict(unapprovedCollections=rejected,backfillDocuments=sum(len(v) for v in backfills.values()),
               backfillBySource=backlog,excludedSources=excluded_sources,dayCoverage=day_coverage)
    return filtered,sorted({p[0] for p in active}),labels,covered,audit
