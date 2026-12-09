"""Dated, document-deduplicated observations, including historical garment relations."""
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
import hashlib
import json

from monitor_index import DATASETS, TEAM, days, use_team
from monitor_baseline import common_panels
from monitor_node_context import editorial_reference, pilot_references, search_interest, search_watch_nodes
from monitor_relation_signals import EDGE_CLAIMS, annotate

COHORTS = {'all': ('observed', 'synthetic', 'theme', 'expanded'), 'expanded': ('expanded',),
           'observed': ('observed',), 'panel': ('panel',), 'menswear': ('menswear',),
           'synthetic': ('synthetic', 'theme', 'expanded'), 'theme': ('theme',)}
SOURCE = {'pap_fashion':'PAP 매거진 패션','fashionn_style':'패션엔 스타일','theqoo_fashion':'더쿠 패션',
          'dcinside':'디시 남자패션','musinsa_purchase_review':'무신사 구매 후기','ssf_diver':'SSF 스타일',
          'ootdkorea':'OOTD Korea','eomisae':'어미새 패션후기','allure_style':'얼루어 스타일',
          'dec-fashion-look':'착장 문장','dec-fashion-review':'구매 후기 문장','dec-fashion-style':'코디 문장',
          'sim-mockneck':'패션 커뮤니티 예시'}
REACTIONS = dict(positive='긍정',negative='부정',mixed='긍정·부정 함께',mention='단순 언급',unknown='판단 보류')
RELATIONS = dict(has_feature='특징',has_brand='브랜드',wears='착장',person_feature='착장을 통한 특징',
                 person_brand='착장을 통한 브랜드',garment_brand_feature='같은 옷의 브랜드·특징')
DAY = timedelta(days=1)


@lru_cache(maxsize=1)
def definitions():
    use_team(TEAM)
    from common import VOCAB
    from theme_corpus.expand_20261208 import SEEDS
    features = {k for k,v in VOCAB.items() if v['axis'] not in ('item','market_name','style')}
    seeds = {v['id'] for v in SEEDS if v['type'] == 'brand' or v.get('definition') and v['type'] == 'detail'}
    return features | seeds


def eligible(node):
    incompatible={'person','item','product','market_name','expression','style'}
    ok = (node['id'] in definitions() and node['kind'] not in incompatible
          and node['id'].startswith('brand:')==(node['kind']=='brand'))
    return dict(analysisEligible=ok, analysisReason='' if ok else '정의가 확인된 브랜드 또는 구체적인 의류 특징을 선택하세요.')


def scope(params):
    key = params.get('dataset','all')
    if key not in COHORTS:
        raise ValueError('등록된 자료를 선택하세요.')
    default = ('2026-12-02','2026-12-08') if key in ('all','expanded') else ('2026-11-23','2026-11-29') if key in ('synthetic','theme') else (
        ('2026-12-01','2026-12-07') if key in ('panel','menswear') else ('2026-11-23','2026-12-07'))
    first, last = (date.fromisoformat(params.get(k,v)) for k,v in zip(('start','end'),default))
    if not 0 <= (last-first).days <= 365 or first.year<2000 or last.year>2100:
        raise ValueError('하루에서 366일 사이의 기간을 선택하세요.')
    return key, first, last, first - (last-first+DAY)


def source_name(raw):
    code=raw.removesuffix('_comment')
    return SOURCE.get(code,code)


def change(now, previous, comparable):
    pct=round(100*(now-previous)/previous,1) if comparable and previous else None
    status='관찰' if not comparable else '직전 없음' if pct is None else '증가' if pct>0 else '감소' if pct<0 else '동일'
    return dict(percent=pct,status=status)


def quote(row):
    a,b=int(row['a'] or 0),int(row['b'] or 0)
    body=row['body']
    return dict(document=row['native_id'],date=row['day'],source=source_name(row['source']),
                before=body[max(0,a-55):a],hit=body[a:min(b,a+240)],after=body[min(b,a+240):min(len(body),b+55)][:65])


def table_exists(db,name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())


def comparison_sql(db,key):
    if key in ('panel','menswear','theme','expanded','synthetic'): return '1'
    if not table_exists(db,'monitor_batches') or not table_exists(db,'monitor_collection_memberships'):
        return '0'
    return """EXISTS(SELECT 1 FROM monitor_collection_memberships m JOIN monitor_batches b ON b.batch=m.batch
              WHERE m.doc=d.id AND b.comparison_eligible=1 AND substr(m.checked_at,1,10)<=:cutoff)"""


def visible_sql(db):
    # Origins keep the first observation. The current body may come from a later refresh.
    # A historic query cannot use that refreshed wording before its collection.
    if not table_exists(db,'monitor_collection_memberships'): return '1'
    return """NOT EXISTS(SELECT 1 FROM monitor_collection_memberships vm
              WHERE vm.doc=d.id AND vm.batch=o.batch AND substr(vm.checked_at,1,10)>:through)"""


def evidence(db,center,first,reaction,limit,offset,context=False):
    if reaction=='all': reaction=None
    if reaction and reaction not in REACTIONS:
        raise ValueError('등록된 반응 방향을 선택하세요.')
    params=[center,first]
    clause=' AND r.reaction=?' if reaction else ''
    if reaction: params.append(reaction)
    base=' FROM scope d JOIN monitor_reactions r ON r.doc=d.id WHERE r.node=? AND d.day>=?'+clause
    count=db.execute('SELECT count(*)'+base,params).fetchone()[0]
    rows=db.execute("""SELECT d.*,r.reaction,r.evidence FROM scope d JOIN monitor_reactions r
        ON r.doc=d.id WHERE r.node=? AND d.day>=?"""+clause+
        " ORDER BY (r.reaction='mention'),d.day DESC,d.id LIMIT ? OFFSET ?",(*params,limit,offset))
    out=[]
    detailed=table_exists(db,'monitor_reaction_details')
    for row in rows:
        spans=[]
        if detailed:
            spans=[dict(x) for x in db.execute("""SELECT e.target,n.label targetLabel,e.scope,e.polarity,
                e.start a,e.end b,e.reader,e.garment FROM monitor_reaction_details e
                LEFT JOIN monitor_nodes n ON n.id=e.target WHERE e.doc=? AND e.node=?
                ORDER BY (e.polarity IN ('mention','unknown')),e.start,e.end,e.target""",(row['id'],center))]
        if not spans:
            spans=[dict(target=center,scope='direct',polarity=p,a=a,b=b) for p,a,b in json.loads(row['evidence'])]
        parts=[dict(quote({**dict(row),**s}),**s) for s in spans]
        if parts:
            entry=dict(**parts[0],reaction=REACTIONS[row['reaction']],reactionId=row['reaction'],parts=parts)
            if context:
                a,b=parts[0]['a'],parts[0]['b']
                entry.update(text=row['body'][max(0,a-720):max(b,a+1)+720],textComplete=a<=720 and len(row['body'])<=b+720)
                parent=db.execute("""SELECT d.body,d.native_id FROM scope d JOIN monitor_origins o ON o.doc=d.id
                    WHERE o.root=? AND d.id<>? AND d.day<=? AND d.cohort=? AND d.id=d.cohort||'/'||o.root
                    ORDER BY d.day,d.id LIMIT 1""",(row['root'],row['id'],row['day'],row['cohort'])).fetchone() if row['root'] else None
                if parent: entry['parentContext']=dict(document=parent['native_id'],text=parent['body'][:900])
            out.append(entry)
    return out,count


def relationships(db,center,cohorts,first,prior,last,comparable,key):
    slots=','.join('?' for _ in cohorts)
    visible=visible_sql(db)
    rows=db.execute(f"""
        WITH edges AS ({EDGE_CLAIMS}), grouped AS (
            SELECT e.other,e.item,e.relation,d.day,d.id,{comparison_sql(db,key).replace(':cutoff','?')} compare_ok,MIN(e.start) a,
                   MAX(e.end) b
              FROM edges e JOIN monitor_documents d ON d.id=e.doc
              JOIN monitor_origins o ON o.doc=d.id
             WHERE d.cohort IN ({slots}) AND d.day<=?
               AND (o.collected_at IS NULL OR substr(o.collected_at,1,10)<=?)
               AND {visible.replace(':through','?')}
             GROUP BY e.other,e.item,e.relation,d.id
        ), ranked AS (
            SELECT *,row_number() OVER (PARTITION BY other,item,relation ORDER BY day DESC,id) n FROM grouped
        )
        SELECT g.other,n.label,n.kind,g.item,coalesce(i.label,'') itemLabel,g.relation relationType,
               sum(g.day>=?) now,sum(g.day>=? AND g.day<?) previous,count(*) history,
               sum(g.compare_ok AND g.day>=?) comparableNow,sum(g.compare_ok AND g.day>=? AND g.day<?) comparablePrevious,
               min(g.day) firstDate,max(g.day) lastDate,max(CASE WHEN g.n=1 THEN g.id END) sample
          FROM ranked g JOIN monitor_nodes n ON n.id=g.other LEFT JOIN monitor_nodes i ON i.id=g.item
         GROUP BY g.other,g.item,g.relation
    """,(center,center,center,*([last] if ':cutoff' in comparison_sql(db,key) else []),*cohorts,last,last,
         *([last] if ':through' in visible else []),first,prior,first,first,prior,first))
    result=[]
    for row in rows:
        edge=dict(row)
        sample=edge.pop('sample')
        if edge['relationType']=='garment_brand_feature':
            proof=db.execute("""SELECT d.*,min(a.start,b.start) a,max(a.end,b.end) b,a.garment,
                  a.right_id left_id,b.right_id right_id,a.claim,b.claim second_claim,a.item,a.start a1,a.end b1,b.start a2,b.end b2
                FROM monitor_claims a JOIN monitor_claims b ON a.doc=b.doc AND a.garment=b.garment AND a.item=b.item
                    AND a.left_id=b.left_id AND a.left_id=a.item
                JOIN monitor_documents d ON d.id=a.doc WHERE a.doc=? AND a.item=? AND a.right_id=? AND b.right_id=?
                  AND a.garment<>'' AND ((a.relation='has_brand' AND b.relation='has_feature')
                    OR (a.relation='has_feature' AND b.relation='has_brand')) ORDER BY a.start,b.start,a.claim,b.claim LIMIT 1""",
                    (sample,edge['item'],center,edge['other'])).fetchone()
            path=dict(path=[center,edge['item'],edge['other']],claims=[proof['claim'],proof['second_claim']],
                      passages=[proof['body'][proof['a1']:proof['b1']],proof['body'][proof['a2']:proof['b2']]])
        else:
            path={}
            proof=db.execute("""SELECT d.*,c.start a,c.end b,c.garment,c.left_id,c.right_id,c.claim
            FROM monitor_claims c JOIN monitor_documents d ON d.id=c.doc WHERE c.doc=? AND c.item=? AND c.relation=?
            AND ((c.left_id=? AND c.right_id=?) OR (c.right_id=? AND c.left_id=?))
            ORDER BY c.start,c.claim LIMIT 1""",
            (sample,edge['item'],edge['relationType'],center,edge['other'],center,edge['other'])).fetchone()
        edge.update(change(edge['comparableNow'],edge['comparablePrevious'],comparable),evidence=dict(quote(proof),garment=proof['garment'],
                    claim=proof['claim'],sourceNode=proof['left_id'],targetNode=proof['right_id'],**path),
                    edgeId=hashlib.sha256(json.dumps([center,edge['other'],edge['item'],edge['relationType']]).encode()).hexdigest()[:20],
                    relation=RELATIONS.get(edge['relationType'],edge['relationType']))
        result.append(edge)
    return sorted(result,key=lambda e:(not bool(e['now']),-(e['now']-e['previous']) if comparable else 0,-e['now'],-e['history'],e['other'],e['item'],e['relationType']))


def explore(db,params):
    key,first,last,prior=scope(params)
    baseline=prior-(first-prior)
    cohorts=COHORTS[key]
    slots=','.join('?' for _ in cohorts)
    db.execute('DROP TABLE IF EXISTS temp.scope')
    comparison=comparison_sql(db,key)
    visible=visible_sql(db)
    db.execute(f"""CREATE TEMP TABLE scope AS SELECT d.*,o.author,o.root,o.kind origin_kind,o.batch,{comparison.replace(':cutoff','?')} compare_ok
        FROM monitor_documents d JOIN monitor_origins o ON o.doc=d.id WHERE d.cohort IN ({slots})
        AND d.day BETWEEN ? AND ? AND (o.collected_at IS NULL OR substr(o.collected_at,1,10)<=?)
        AND {visible.replace(':through','?')}""",
        (*([last.isoformat()] if ':cutoff' in comparison else []),*cohorts,str(baseline),str(last),str(last),*([str(last)] if ':through' in visible else [])))
    db.execute('CREATE UNIQUE INDEX scope_id ON scope(id)')
    db.execute('CREATE INDEX scope_native ON scope(source,native_id,origin_kind)')
    coverage=dict(db.execute('SELECT day,complete FROM monitor_coverage WHERE dataset=? AND day BETWEEN ? AND ?',
                             (key,baseline.isoformat(),last.isoformat())))
    windows=[(first,last),(prior,first-DAY),(baseline,prior-DAY)]
    modes=[{coverage.get(d,0) for d in days(str(a),str(b))} for a,b in windows]
    complete=[len(m)==1 and 0 not in m for m in modes]
    totals=[db.execute('SELECT COUNT(*) FROM scope WHERE day BETWEEN ? AND ?',(a.isoformat(),b.isoformat())).fetchone()[0] for a,b in windows]
    compare_totals=[db.execute('SELECT count(*) FROM scope WHERE compare_ok AND day BETWEEN ? AND ?',(str(a),str(b))).fetchone()[0] for a,b in windows]
    comparable=all(complete[:2]) and modes[0]==modes[1] and all(compare_totals[:2])
    comparable=bool(comparable)
    reason='' if comparable else ('두 기간의 같은 수집 범위와 일별 완료 기록이 필요합니다.' if not all(complete[:2]) or modes[0]!=modes[1] else '비교 기간의 수집 문서가 없습니다.')
    source_counts=Counter()
    for raw,n in db.execute('SELECT source,count(*) FROM scope WHERE day>=? GROUP BY source',(first.isoformat(),)):
        source_counts[source_name(raw)]+=n
    metrics={}
    for period,(a,b) in enumerate(windows):
        for r in db.execute("""SELECT n.id,n.label,n.kind,count(*) documents,count(DISTINCT nullif(d.author,'')) authors,
                         count(DISTINCT nullif(d.root,'')) roots,count(DISTINCT replace(d.source,'_comment','')) sources,
                         sum(d.compare_ok) comparableDocuments,count(DISTINCT CASE WHEN d.compare_ok THEN nullif(d.author,'') END) comparableAuthors,
                         count(DISTINCT CASE WHEN d.compare_ok THEN nullif(d.root,'') END) comparableRoots
                         FROM scope d CROSS JOIN monitor_reactions r ON r.doc=d.id JOIN monitor_nodes n ON n.id=r.node
                         WHERE d.day BETWEEN ? AND ? GROUP BY n.id""",(a.isoformat(),b.isoformat())):
            n=metrics.setdefault(r['id'],dict(id=r['id'],label=r['label'],kind=r['kind'],now=0,previous=0,baseline=0,
                                              authors=0,roots=0,sources=0,previousAuthors=0,previousRoots=0,previousSources=0,
                                              comparableNow=0,comparablePrevious=0,comparableBaseline=0,comparableAuthors=0,comparableRoots=0))
            n[['now','previous','baseline'][period]]=r['documents']
            n[['comparableNow','comparablePrevious','comparableBaseline'][period]]=r['comparableDocuments']
            if period==0: n.update(comparableAuthors=r['comparableAuthors'],comparableRoots=r['comparableRoots'])
            if period<2:
                for k in ('authors','roots','sources'):
                    n['previous'+k.title() if period else k]=r[k]
    panel_scope,panel_counts=common_panels(db,windows,str(last)) if key=='all' and not comparable else (None,{})
    candidate_den=[p['documents'] for p in panel_scope['periods']] if panel_scope else compare_totals
    for n in metrics.values():
        if panel_scope:
            stable=panel_counts.get(n['id'],dict(counts=[0,0,0],authors=0,roots=0))
            n['comparableNow'],n['comparablePrevious'],n['comparableBaseline']=stable['counts']
            n.update(comparableAuthors=stable['authors'],comparableRoots=stable['roots'])
        pair_comparable=comparable or panel_scope is not None
        n.update(eligible(n),**change(n['comparableNow'],n['comparablePrevious'],pair_comparable))
        shares=[n[k]/den if den else 0 for k,den in zip(('comparableNow','comparablePrevious','comparableBaseline'),candidate_den)]
        n['rankable']=bool((panel_scope or comparable and complete[2] and modes[1]==modes[2]) and candidate_den[2] and n['comparableNow']>=3 and n['comparableAuthors']>=2 and n['comparableRoots']>=2
                           and n['comparableNow']>max(n['comparablePrevious'],n['comparableBaseline']) and shares[0]>max(shares[1:]))
        n['status']='관심 증가' if n['rankable'] else '관찰'
        n['shareChange']=round(100*(shares[0]-shares[1]),3) if pair_comparable else None
    search_watch=search_watch_nodes(last) if key in ('all','expanded','synthetic') else set()
    for node in search_watch & metrics.keys():
        metrics[node]['searchWatch']=True
    candidates=sorted((n for n in metrics.values() if n['now']),
                      key=lambda n:(not n.get('searchWatch'),not n['rankable'],
                                    -(n['shareChange'] or 0) if n['rankable'] else 0,-n['now'],n['id']))
    center=params.get('center')
    chosen=metrics.get(center) if center else next(iter(candidates),None)
    if center and not chosen:
        historic=db.execute(f"""SELECT n.* FROM monitor_nodes n WHERE n.id=? AND EXISTS(
            SELECT 1 FROM monitor_reactions r JOIN monitor_documents d ON d.id=r.doc JOIN monitor_origins o ON o.doc=d.id
            WHERE r.node=n.id AND d.cohort IN ({slots}) AND d.day<=?
            AND (o.collected_at IS NULL OR substr(o.collected_at,1,10)<=?) AND {visible.replace(':through','?')})""",
            (center,*cohorts,str(last),str(last),*([str(last)] if ':through' in visible else []))).fetchone()
        if not historic: raise ValueError('선택한 날짜까지 이 대상의 수집 근거가 없습니다.')
        chosen=dict(historic)
        chosen.update(eligible(chosen),now=0,previous=0,baseline=0,authors=0,roots=0,sources=0,previousAuthors=0,
                      previousRoots=0,previousSources=0,status='관찰',rankable=False,percent=None,shareChange=None)
    out=dict(dataset=key,label=DATASETS[key],datasets=DATASETS,start=str(first),end=str(last),previousStart=str(prior),
             previousEnd=str(first-DAY),total=totals[0],previousTotal=totals[1],baselineTotal=totals[2],
             comparable=comparable,comparableScope=panel_scope,comparisonTotal=candidate_den[0],previousComparisonTotal=candidate_den[1],
             coverageReason=reason,sources=source_counts,candidates=candidates,center=chosen,relations=[],evidence=[],
             evidenceTotal=0,offset=0,reactions=[],version=db.execute('SELECT version FROM monitor_meta WHERE id=1').fetchone()[0])
    if not chosen: return out
    center=chosen['id']
    chosen.update(searchInterest=search_interest(center,last), editorialReference=editorial_reference(center,last),
                  pilotReferences=pilot_references(center,last))
    dates={r['day']:dict(r) for r in db.execute("""SELECT d.day,count(*) documents,count(DISTINCT nullif(d.author,'')) authors,
          count(DISTINCT nullif(d.root,'')) roots FROM scope d JOIN monitor_reactions r ON r.doc=d.id
          WHERE r.node=? AND d.day>=? GROUP BY d.day""",(center,str(prior)))}
    series=[dates.get(d,dict(day=d,documents=0,authors=0,roots=0)) for d in days(str(prior),str(last))]
    by_source=[dict(source=source_name(s),now=n,previous=p) for s,n,p in db.execute("""SELECT replace(d.source,'_comment',''),
            sum(d.day>=?),sum(d.day<?) FROM scope d JOIN monitor_reactions r ON r.doc=d.id WHERE r.node=? AND d.day>=?
            GROUP BY replace(d.source,'_comment','') ORDER BY 2 DESC,1""",(str(first),str(first),center,str(prior)))]
    concentration=db.execute("""SELECT max(n) FROM (SELECT count(*) n FROM scope d JOIN monitor_reactions r ON r.doc=d.id
        WHERE r.node=? AND d.day>=? AND nullif(d.root,'') IS NOT NULL GROUP BY d.root)""",(center,str(first))).fetchone()[0]
    chosen.update(series=series,sourceDistribution=by_source,largestRootShare=concentration/chosen['now'] if concentration else None)
    out.update(series=series,sourceDistribution=by_source)
    counts=dict(db.execute('SELECT reaction,count(*) FROM scope d JOIN monitor_reactions r ON r.doc=d.id WHERE r.node=? AND d.day>=? GROUP BY reaction',(center,str(first))))
    out['reactions']=[dict(id=k,label=v,count=counts.get(k,0),percent=round(100*counts.get(k,0)/chosen['now'],1) if chosen['now'] else 0) for k,v in REACTIONS.items()]
    out['relations']=relationships(db,center,cohorts,str(first),str(prior),str(last),comparable,key)
    full_comparison=bool(comparable and complete[2] and modes[1]==modes[2] and compare_totals[2])
    out['relationComparison']=dict(eligible=bool(panel_scope or full_comparison),
        periods=panel_scope['periods'] if panel_scope else [dict(start=str(a),end=str(b)) for a,b in windows],
        reason='' if panel_scope or full_comparison else '동일한 수집 범위의 세 비교 기간이 부족합니다.')
    annotate(db,center,out['relations'],str(first),windows,panel_scope,full_comparison,candidate_den,quote)
    offset=max(0,int(params.get('offset',0)))
    limit=max(1,min(100,int(params.get('limit',8))))
    out['evidence'],out['evidenceTotal']=evidence(db,center,str(first),params.get('reaction'),limit,offset)
    out['offset']=offset
    return out
