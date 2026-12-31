"""Find changes in a confirmed garment relation and the evaluations actually attached to it."""
from collections import Counter, defaultdict
from math import sqrt

# The historical graph and its dated reaction metrics must use identical relationship identities.
EDGE_CLAIMS = """
    SELECT doc,claim,right_id other,item,relation,start,end,garment,
           CASE WHEN relation IN ('person_feature','has_feature') THEN right_id ELSE '' END focus
      FROM monitor_claims WHERE left_id=?
    UNION ALL SELECT doc,claim,left_id,item,relation,start,end,garment,
           CASE WHEN relation IN ('person_feature','has_feature') THEN right_id ELSE '' END
      FROM monitor_claims WHERE right_id=?
    UNION ALL SELECT a.doc,a.claim,b.right_id,a.item,'garment_brand_feature',min(a.start,b.start),max(a.end,b.end),a.garment,
           CASE WHEN a.relation='has_feature' THEN a.right_id ELSE b.right_id END
      FROM monitor_claims a JOIN monitor_claims b ON b.doc=a.doc AND b.garment=a.garment AND b.item=a.item
        AND b.left_id=a.left_id AND b.left_id=b.item
     WHERE a.right_id=? AND a.garment<>'' AND ((a.relation='has_brand' AND b.relation='has_feature')
         OR (a.relation='has_feature' AND b.relation='has_brand'))
"""
LABELS=dict(positive='긍정',negative='부정',mixed='긍정·부정 함께',mention='단순 언급',unknown='판단 보류')


def percent(num,den):
    return round(100*num/den,2) if den else None


class Support:
    def __init__(self):
        self.count=0
        self.authors=set()
        self.roots=Counter()

    def add(self,author,root):
        self.count+=1
        if author: self.authors.add(author)
        if root: self.roots[root]+=1

    def independent(self):
        # Unidentified roots do not dilute concentration. Three qualifying originals can still be shown individually.
        return (self.count>=3 and len(self.authors)>=2 and len(self.roots)>=2
                and 3*max(self.roots.values()) <= 2*self.roots.total())

    def describe(self):
        return dict(documents=self.count,authors=len(self.authors),roots=len(self.roots),
                    largestRootShare=max(self.roots.values())/self.roots.total() if self.roots else None)


def period_stats():
    return {k:Support() for k in ('attention','positive','negative')}


def noticeable_shift(values,documents):
    # One-sided 90% score screen against the pooled comparison periods. Direction must also
    # beat each historical period. This only suppresses small fluctuations in the candidate list.
    current,old=documents[0],sum(documents[1:])
    pooled=sum(values)/(current+old)
    se=sqrt(pooled*(1-pooled)*(1/current+1/old))
    return se>0 and values[0]/current-sum(values[1:])/old>1.282*se


def current_tone(counts,supports):
    valued=sum(counts[k] for k in ('positive','negative','mixed'))
    if not valued:
        return 'neutral',('이 연결의 평가 방향을 특정할 수 없습니다.' if counts['unknown'] else '이 연결에서 긍정·부정 평가를 확인하지 못했습니다.')
    winner='positive' if counts['positive']>counts['negative'] else 'negative'
    # Mixed documents enter the denominator but cannot vote for either dominant direction.
    # A lower one-sided 95% Wilson bound over one half requires this score against 0.5.
    clearly_ahead=counts[winner]-valued/2>1.645*sqrt(valued)/2
    if not clearly_ahead or not supports[winner].independent():
        return 'neutral',f'평가 문서 {valued}건에서 한 방향의 우세와 독립 작성자·원글 반복을 함께 확인하지 못했습니다.'
    return winner,f'단순 언급과 판단 보류를 제외한 평가 문서 {valued}건 중 {counts[winner]}건이 {LABELS[winner]}이며 여러 작성자·원글에서 반복됐습니다.'


def prepare_evaluations(db,center):
    for name in ('relation_garments','relation_opinions'):
        db.execute('DROP TABLE IF EXISTS temp.'+name)
    db.execute(f"""CREATE TEMP TABLE relation_garments AS SELECT DISTINCT e.doc,e.other,e.item,e.relation,e.garment,e.focus
        FROM ({EDGE_CLAIMS}) e JOIN scope d ON d.id=e.doc""",(center,center,center))
    # Direct, garment-bound readings only. For a feature edge, a comment on a different feature of the same
    # garment cannot supply its direction. An item/outfit edge may cite directly attributed features of that garment.
    db.execute("""CREATE TEMP TABLE relation_opinions AS
        SELECT DISTINCT g.doc,g.other,g.item,g.relation,g.garment,r.target,r.start,r.end,
               CASE WHEN r.polarity IN ('review','unknown') THEN 'unknown' ELSE r.polarity END polarity
          FROM relation_garments g CROSS JOIN monitor_reaction_details r ON r.doc=g.doc AND r.garment=g.garment
         WHERE g.garment<>'' AND r.scope='direct' AND r.node=r.target AND r.polarity IN ('positive','negative','review','unknown')
           AND ((g.focus<>'' AND r.target=g.focus) OR (g.focus='' AND (r.target=g.item OR EXISTS (
               SELECT 1 FROM monitor_claims f WHERE f.doc=g.doc AND f.garment=g.garment AND f.item=g.item
                 AND f.relation='has_feature' AND f.right_id=r.target))))""")
    db.execute('CREATE INDEX relation_opinion_key ON relation_opinions(doc,other,item,relation)')


def comparison_for(edge,periods,stats,mode,reason):
    entries=[]
    for i,period in enumerate(periods):
        total,pos,neg=(stats[i][k] for k in ('attention','positive','negative'))
        entries.append(dict(**period,**total.describe(),share=percent(total.count,period['denominator']),
                            positive=pos.count,negative=neg.count,positiveShare=percent(pos.count,total.count),
                            negativeShare=percent(neg.count,total.count),positiveSupport=pos.describe(),negativeSupport=neg.describe()))
    out=dict(eligible=len(entries)==3,mode=mode,periods=entries,reason=reason)
    if not entries:
        return out,[],'동일하게 수집된 세 비교 기간이 없습니다.'
    current=stats[0]
    signals=[]
    if current['attention'].independent():
        counts=[p['documents'] for p in entries]
        if counts[0]>max(counts[1:]) and all(counts[0]*p['denominator']>p['documents']*entries[0]['denominator'] for p in entries[1:]):
            signals.append('attention')
    for direction in ('positive','negative'):
        counts=[p[direction] for p in entries]
        # A never-observed old relation has no previous sentiment composition. Keep an attention-only signal.
        if (current[direction].independent() and all(p['documents'] for p in entries)
                and counts[0]>=max(counts[1:])
                and all(counts[0]*p['documents']>p[direction]*entries[0]['documents'] for p in entries[1:])
                and noticeable_shift(counts,[p['documents'] for p in entries])):
            signals.append(direction)
    if signals:
        reasons=[]
        if 'attention' in signals: reasons.append('관계 문서 수와 전체 비교 자료에서의 비중이 두 이전 기간을 모두 웃돕니다.')
        directions='·'.join(LABELS[k] for k in signals if k in ('positive','negative'))
        if directions: reasons.append(f'{directions} 평가 비중이 두 이전 기간보다 높고 해당 평가 문서 수도 유지되거나 늘었습니다.')
        return out,signals,' '.join(reasons)
    if not edge['now']: detail='선택 기간에는 관계가 확인되지 않았습니다.'
    elif not current['attention'].independent(): detail='독립 작성자·원글의 반복이 부족하거나 하나의 원글에 집중됐습니다.'
    else: detail='두 이전 기간을 모두 웃도는 관계 관심이나 평가 방향의 변화를 확인하지 못했습니다.'
    return out,[],detail


def annotate(db,center,edges,first,windows,panel_scope,full_comparison,denominators,quote):
    if not edges: return
    prepare_evaluations(db,center)
    if panel_scope:
        membership='LEFT JOIN paired p ON p.id=d.id'
        period_expr='p.period'
        periods=[dict(start=p['start'],end=p['end'],denominator=p['documents']) for p in panel_scope['periods']]
        mode='common_panel'
    elif full_comparison:
        membership=''
        period_expr='CASE WHEN d.compare_ok THEN CASE WHEN d.day>=? THEN 0 WHEN d.day>=? THEN 1 ELSE 2 END END'
        periods=[dict(start=str(a),end=str(b),denominator=n) for (a,b),n in zip(windows,denominators)]
        mode='same_collection'
    else:
        membership,period_expr,periods,mode='','NULL',[],'unavailable'
    parameters=tuple(str(windows[i][0]) for i in (0,1)) if full_comparison and not panel_scope else ()
    rows=db.execute(f"""WITH edge_docs AS (SELECT DISTINCT doc,other,item,relation FROM relation_garments)
        SELECT e.other,e.item,e.relation,e.doc,d.day,d.author,d.root,{period_expr} period,
               max(CASE WHEN v.polarity='positive' THEN 1 ELSE 0 END) pos,
               max(CASE WHEN v.polarity='negative' THEN 1 ELSE 0 END) neg,
               max(CASE WHEN v.polarity='unknown' THEN 1 ELSE 0 END) uncertain
          FROM edge_docs e JOIN scope d ON d.id=e.doc {membership}
          LEFT JOIN relation_opinions v ON v.doc=e.doc AND v.other=e.other AND v.item=e.item AND v.relation=e.relation
         GROUP BY e.other,e.item,e.relation,e.doc""",parameters)
    comparisons=defaultdict(lambda:[period_stats() for _ in range(3)])
    polarities=defaultdict(Counter)
    tone_support=defaultdict(lambda:{'positive':Support(),'negative':Support()})
    for row in rows:
        key=(row['other'],row['item'],row['relation'])
        pos,neg=row['pos'],row['neg']
        if row['day']>=first:
            polarity=('mixed' if pos and neg else 'positive' if pos else 'negative' if neg else 'unknown' if row['uncertain'] else 'mention')
            polarities[key][polarity]+=1
            if polarity in ('positive','negative'): tone_support[key][polarity].add(row['author'],row['root'])
        if row['period'] is None: continue
        bucket=comparisons[key][row['period']]
        bucket['attention'].add(row['author'],row['root'])
        if pos: bucket['positive'].add(row['author'],row['root'])
        if neg: bucket['negative'].add(row['author'],row['root'])
    samples=defaultdict(list)
    rows=db.execute("""WITH proofs AS (
        SELECT v.*,row_number() OVER (PARTITION BY v.other,v.item,v.relation,v.polarity ORDER BY d.day DESC,d.id,v.start,v.end,v.target) ordinal
          FROM relation_opinions v JOIN scope d ON d.id=v.doc WHERE d.day>=?
      ) SELECT q.*,q.start a,q.end b,d.native_id,d.day,d.body,d.source,n.label targetLabel
          FROM proofs q JOIN scope d ON d.id=q.doc LEFT JOIN monitor_nodes n ON n.id=q.target WHERE q.ordinal=1
          ORDER BY q.polarity,q.target""",(first,))
    for r in rows:
        samples[(r['other'],r['item'],r['relation'])].append(dict(quote(r),polarity=r['polarity'],target=r['target'],targetLabel=r['targetLabel'],garment=r['garment']))
    for edge in edges:
        key=(edge['other'],edge['item'],edge['relationType'])
        counts=polarities[key]
        comparison,signals,reason=comparison_for(edge,periods,comparisons[key],mode,'' if periods else '동일한 수집 범위가 부족합니다.')
        directions='·'.join(LABELS[k] for k in signals if k!='attention')
        issue_label=directions+' 반응 비중 증가' if directions else '관심 증가' if signals else '관찰'
        tone,tone_reason=current_tone(counts,tone_support[key])
        edge.update(issueCandidate=bool(signals),issueLabel=issue_label,issueReason=reason,signals=signals,comparison=comparison,
                    reactionTone=tone,toneReason=tone_reason,
                    reactions=[dict(id=k,label=v,count=counts[k],percent=percent(counts[k],edge['now']) or 0) for k,v in LABELS.items()],
                    reactionEvidence=samples[key])
