"""Compare a stable collection panel on three equal, weekday-aligned periods."""
from datetime import timedelta

from monitor_index import days
DAY=timedelta(days=1)
PANELS=('expanded','theme','synthetic','panel','menswear')


def common_panels(db,windows,cutoff):
    first,last=windows[0]
    # Keep the selected start and drop only a terminal partial date. Never cherry-pick high-signal days.
    coverage={}
    for k,d,v in db.execute('SELECT dataset,day,complete FROM monitor_coverage WHERE day BETWEEN ? AND ?',
                            (str(windows[-1][0]),str(last))):
        if k in PANELS: coverage.setdefault(k,{})[d]=v
    has_profiles=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='monitor_profile_days'").fetchone()
    if has_profiles:
        for k,d,v in db.execute("""SELECT profile,day,max(complete) FROM monitor_profile_days
              WHERE day BETWEEN ? AND ? AND substr(checked_at,1,10)<=? GROUP BY profile,day""",
              (str(windows[-1][0]),str(last),cutoff)):
            coverage.setdefault(k,{})[d]=v
    partial=any(c.get(str(last))==0 and c.get(str(last-DAY),0)>0 for c in coverage.values())
    trim=1 if last>first and partial else 0
    periods=[(a,b-timedelta(days=trim)) for a,b in windows]
    eligible=[]
    for k,c in coverage.items():
        modes={c.get(d,0) for a,b in periods for d in days(str(a),str(b))}
        if len(modes)==1 and 0 not in modes: eligible.append(k)
    if not eligible: return None,{}
    db.execute('DROP TABLE IF EXISTS temp.paired')
    db.execute('CREATE TEMP TABLE paired(id TEXT PRIMARY KEY,period INTEGER,author TEXT,root TEXT,source TEXT,native_source TEXT,native_id TEXT,kind TEXT,UNIQUE(native_source,native_id,kind)) WITHOUT ROWID')
    db.execute('DROP TABLE IF EXISTS temp.panel_rows')
    db.execute('CREATE TEMP TABLE panel_rows(id TEXT PRIMARY KEY,period INTEGER,author TEXT,root TEXT,source TEXT,native_source TEXT,native_id TEXT,kind TEXT) WITHOUT ROWID')
    groups=[]
    for cohort in sorted(eligible):
        db.execute('DELETE FROM panel_rows')
        for period,(a,b) in enumerate(periods):
            if cohort.startswith('collection:'):
                db.execute("""INSERT OR IGNORE INTO panel_rows SELECT c.id,?,c.author,c.root,replace(c.source,'_comment',''),
                    c.source,c.native_id,coalesce(c.origin_kind,'') FROM monitor_profile_documents m JOIN scope c ON c.id=m.doc
                    JOIN monitor_profile_days p ON p.profile=m.profile AND p.batch=m.batch AND p.day=c.day
                    WHERE m.profile=? AND c.day BETWEEN ? AND ? AND p.complete=1 AND substr(p.checked_at,1,10)<=?""",
                    (period,cohort,str(a),str(b),cutoff))
                continue
            db.execute("""INSERT OR IGNORE INTO panel_rows SELECT min(c.id),?,c.author,c.root,replace(c.source,'_comment',''),
                c.source,c.native_id,coalesce(c.origin_kind,'') FROM monitor_documents d JOIN monitor_origins o ON o.doc=d.id
                JOIN scope c ON c.source=d.source AND c.native_id=d.native_id AND c.day=d.day AND c.origin_kind IS o.kind
                WHERE d.cohort=? AND d.day BETWEEN ? AND ? AND (o.collected_at IS NULL OR substr(o.collected_at,1,10)<=?)
                GROUP BY c.source,c.native_id,c.origin_kind""",
                (period,cohort,str(a),str(b),cutoff))
        totals=dict(db.execute('SELECT period,count(*) FROM panel_rows GROUP BY period'))
        if any(not totals.get(p) for p in range(3)): continue
        # A changing source panel can create spurious volume growth despite identical date coverage.
        sources=[set(r[0] for r in db.execute('SELECT DISTINCT source FROM panel_rows WHERE period=?',(p,))) for p in range(3)]
        common=sources[0]&sources[1]&sources[2]
        if not common: continue
        slots=','.join('?' for _ in common)
        db.execute(f'INSERT OR IGNORE INTO paired SELECT * FROM panel_rows WHERE source IN ({slots})',tuple(sorted(common)))
        groups.append(dict(panel=cohort,sources=sorted(common)))
    if not groups: return None,{}
    den=dict(db.execute('SELECT period,count(*) FROM paired GROUP BY period'))
    counts={}
    for nid,p,n,authors,roots in db.execute("""SELECT r.node,p.period,count(*),count(DISTINCT nullif(p.author,'')),
          count(DISTINCT nullif(p.root,'')) FROM paired p CROSS JOIN monitor_reactions r ON r.doc=p.id GROUP BY r.node,p.period"""):
        node=counts.setdefault(nid,dict(counts=[0,0,0],authors=0,roots=0))
        node['counts'][p]=n
        if p==0: node.update(authors=authors,roots=roots)
    scope=dict(groups=groups,periods=[dict(start=str(a),end=str(b),documents=den[p]) for p,(a,b) in enumerate(periods)],
               excludedPartialDay=str(last) if trim else None,mode='common_panel')
    return scope,counts
