"""Exact finite-panel arithmetic and traceable decisions, never model arithmetic."""
from collections import Counter
from fractions import Fraction

from .candidate import VERSION,timestamp
from trend_poc.review import digest
from . import stored_context


def aggregate(snapshot, uncertain_ids=()):
    c=snapshot['contract'];claim=c['claim'];scope=c['scope'];uncertain_ids=set(uncertain_ids)
    result=[]
    for period in ('previous','current'):
        rows=[d for d in snapshot['documents'] if d['period']==period]
        excluded=[d['id'] for d in rows if d['eligible'] is False or (scope['promotion_policy']=='exclude_identified_promotions' and d['promotion'])]
        rows=[d for d in rows if d['id'] not in excluded]
        known=set();lower=set();possible=set();roots=set();possible_roots=set();unknown_origins=0
        supporting=[];opposing=[];ambiguous=[];reasons=[];root_authors={}
        ledger=snapshot['ledger']['periods'][period]
        windows=c['periods']
        if (timestamp(windows['previous']['end_exclusive'])-timestamp(windows['previous']['start_inclusive'])) != (timestamp(windows['current']['end_exclusive'])-timestamp(windows['current']['start_inclusive'])):
            reasons.append('unequal_period_duration')
        for key in ('source_id','panel_id','sampling_policy_id','eligibility_policy_id'):
            if ledger[key]!=scope[key]:reasons.append('scope_mismatch:'+key)
        if ledger['coverage']!='complete':reasons.append('coverage_'+ledger['coverage'])
        if not ledger['baseline_sample']:reasons.append('non_baseline_sample')
        if not ledger['denominator_known']:reasons.append('unknown_denominator')
        if ledger['reading_policy_version']!=c['snapshot']['reading_policy_version']:reasons.append('reading_policy_changed')
        for d in rows:
            author=d['author_id'];rd=d['reading']
            if author is None:reasons.append('unknown_author_identity')
            else:known.add(author)
            if d['eligible'] is None:reasons.append('unknown_eligibility')
            clear=False;maybe=rd['status']!='complete' or rd['version']!=c['snapshot']['reading_policy_version'] or d['id'] in uncertain_ids
            if rd['version']!=c['snapshot']['reading_policy_version']:reasons.append('reading_policy_changed')
            for h in rd['hits']:
                if h['garment_id']!=claim['garment_id'] or h['feature_id']!=claim['feature_id']:continue
                matches=claim['reaction']=='any_mention' or h['reaction']==claim['reaction']
                uncertain=h['status']=='ambiguous' or h['reaction']=='review' or h['id'] in uncertain_ids or rd['version']!=c['snapshot']['reading_policy_version']
                if uncertain:
                    maybe=True;ambiguous.append(h['id'])
                elif matches:
                    clear=True;supporting.append(h['id'])
                else:opposing.append(h['id'])
            if clear and author is not None:
                lower.add(author)
                if d['origin_id'] is not None:
                    roots.add(d['origin_id']);root_authors.setdefault(d['origin_id'],set()).add(author)
            if (clear or maybe) and author is not None:
                possible.add(author)
                if d['origin_id'] is not None:possible_roots.add(d['origin_id'])
                else:unknown_origins+=1
            if maybe and not d['reading']['hits']:ambiguous.append(d['id'])
        possible|=lower
        denominator=len(known)
        if denominator==0:reasons.append('zero_denominator')
        valid_denominator=not any(x in reasons for x in ('unknown_denominator','unknown_author_identity','unknown_eligibility','zero_denominator'))
        result.append(dict(id='metric-'+period,period=period,metric='eligible_author_share',
            documents=len(rows),document_ids=sorted(d['id'] for d in rows),excluded_document_ids=sorted(excluded),
            denominator_authors=denominator if valid_denominator else None,identified_accounts=denominator,denominator_author_ids=sorted(known),
            numerator_lower=len(lower),numerator_upper=len(possible),lower_author_ids=sorted(lower),upper_author_ids=sorted(possible),
            share_lower=float(Fraction(len(lower),denominator)) if valid_denominator else None,
            share_upper=float(Fraction(len(possible),denominator)) if valid_denominator else None,
            share_lower_exact=str(Fraction(len(lower),denominator)) if valid_denominator else None,
            share_upper_exact=str(Fraction(len(possible),denominator)) if valid_denominator else None,
            origins_lower=len(roots),origins_upper=len(possible_roots)+unknown_origins,origin_ids=sorted(roots),
            unknown_origin_documents=unknown_origins,largest_origin_author_share=max((len(a)/len(lower) for a in root_authors.values()),default=0),
            duplicate_author_posts=len([d for d in rows if d['author_id']])-len(known),
            promotion_documents=sum(d['promotion'] for d in rows),
            evidence_ids=sorted(set(supporting)),opposing_evidence_ids=sorted(set(opposing)),ambiguous_evidence_ids=sorted(set(ambiguous)),
            comparable=not reasons,limitations=sorted(set(reasons)),
            formula='unique source-scoped reacting accounts / eligible source-scoped accounts',
            policy_version=c['policy_version'],computation_version=VERSION))
    p,n=result
    comparable=p['comparable'] and n['comparable']
    low=Fraction(n['share_lower_exact'])-Fraction(p['share_upper_exact']) if comparable else None
    high=Fraction(n['share_upper_exact'])-Fraction(p['share_lower_exact']) if comparable else None
    result.append(dict(id='metric-delta',period='comparison',metric='eligible_author_share_delta',
        lower=float(low) if low is not None else None,upper=float(high) if high is not None else None,
        lower_exact=str(low) if low is not None else None,upper_exact=str(high) if high is not None else None,
        minimum_delta_share=claim['minimum_delta_share'],comparable=comparable,
        formula='[L_current - U_previous, U_current - L_previous]',
        uncertainty='reading_assignment_bounds_not_confidence_interval',evidence_ids=[p['id'],n['id']]))
    for m in result[:2]:
        m.update(label='고유 작성자 반응 비중',numerator=m['numerator_lower'],
            denominator=m['denominator_authors'] if m['share_lower'] is not None else None,
            lower=m['share_lower'],upper=m['share_upper'],unit='출처별 계정 (분자는 확실한 반응 하한)',
            note='같은 계정의 반복 원문은 기간별 한 번 집계합니다. 원글 다양성은 통계적 독립성이 아닙니다.',
            provenance_refs=m['document_ids'])
    result[-1].update(label='현재 비중 − 이전 비중',note='기간 간 비중 차이입니다. 0.10은 10%p이며 증가율 10%가 아닙니다.')
    return result


def decisions(snapshot, metrics, unresolved_claims=()):
    c=snapshot['contract'];prefix=c['claim']['claim_id'];p,n,delta=metrics;policy=snapshot['policy']
    def result(kind,verdict,reason,evidence,dependencies=()):
        return dict(claim_id=prefix+'/'+kind,kind=kind,required=True,verdict=verdict,
            reason=reason,evidence_ids=evidence,depends_on=[prefix+'/'+x for x in dependencies],
            rule_version=VERSION,scope=c['scope'],periods=c['periods'],
            change_conditions=['같은 정책의 완전한 기본 패널, 확인된 계정·원글과 원문 판독을 추가한 새 사본에서 재판정합니다.'])
    target='CONFIRM' if n['evidence_ids'] else 'REJECT' if n['comparable'] and not n['numerator_upper'] else 'HOLD'
    if not snapshot['candidates'][0]['resolved']:target='HOLD'
    repeat='HOLD'
    if n['numerator_lower']>=policy['minimum_authors'] and n['origins_lower']>=policy['minimum_origins']:
        repeat='CONFIRM'
    elif n['comparable'] and (n['numerator_upper']<policy['minimum_authors'] or n['origins_upper']<policy['minimum_origins']):
        repeat='REJECT'
    increase='HOLD'
    if delta['comparable']:
        threshold=Fraction(str(c['claim']['minimum_delta_share']))
        if Fraction(delta['lower_exact'])>=threshold:increase='CONFIRM'
        elif Fraction(delta['upper_exact'])<threshold:increase='REJECT'
    limitation_names={'coverage_unknown':'수집 완결성 미확인','coverage_partial':'일부 수집',
        'non_baseline_sample':'기본 표본이 아님','unknown_denominator':'전체 자격 작성자 분모 미확인',
        'unknown_author_identity':'계정 식별 누락','unknown_eligibility':'표본 자격 미확인','zero_denominator':'자격 작성자 분모 0',
        'reading_policy_changed':'판독 버전 불일치','unequal_period_duration':'비교 기간 길이 불일치'}
    missing=[('직전' if m['period']=='previous' else '현재')+' 기간: '+limitation_names.get(code,'표본 범위 불일치') for m in metrics[:2] for code in m['limitations']]
    growth_reason=(f"비중 차이 가능 범위 [{delta['lower_exact']}, {delta['upper_exact']}]를 고정 기준 {c['claim']['minimum_delta_share']} 이상과 비교했습니다."
        if delta['comparable'] else '기간 비교를 확정할 수 없습니다. '+'; '.join(missing))
    out=[result('target_reaction',target,f"현재 원문에서 요청한 대상·특징·반응에 연결된 명확한 구절 {len(n['evidence_ids'])}개와 모호한 근거 {len(n['ambiguous_evidence_ids'])}개를 확인했습니다.",n['evidence_ids']+n['ambiguous_evidence_ids']),
         result('repeated_reaction',repeat,f"확인 계정 {n['numerator_lower']}개, 확인 원글 {n['origins_lower']}개입니다. 고정 기준은 고유 계정 {policy['minimum_authors']}개 이상과 원글 {policy['minimum_origins']}개 이상입니다.",[n['id']],['target_reaction']),
         result('observed_increase',increase,growth_reason,[delta['id']],['target_reaction','repeated_reaction'])]
    out[0]['change_conditions']=['모호한 근거 구절의 평가 대상과 반응을 확인할 원문 문맥을 확보합니다.']
    out[1]['change_conditions']=['중복 계정과 원글 계보를 확인해 고정된 작성자·원글 반복 기준으로 다시 집계합니다.']
    out[2]['change_conditions']=[*('동일 정책의 자료로 '+reason+' 상태를 해소합니다.' for reason in missing)] or [
        '불확실한 판독 구절을 재확인한 뒤 같은 분모와 임계값으로 비중 차이 범위를 다시 계산합니다.']
    if not snapshot['candidates'][0]['resolved']:
        for row in out:row.update(verdict='HOLD',reason='미등록 개념의 연결을 확인할 수 없습니다. 사전 부재를 반응 부재로 바꾸지 않습니다.')
    for r in out:
        if r['kind'] in unresolved_claims or r['claim_id'] in unresolved_claims:
            r.update(verdict='HOLD',reason=r['reason']+' 원문 의미 검토 충돌이 해결되지 않았습니다.')
            r['change_conditions'].append('충돌 기록에 연결된 원문·문맥·집계에서 해당 주장을 다시 확인합니다. 검토자 투표로 해소하지 않습니다.')
    verdict='REJECT' if any(r['verdict']=='REJECT' for r in out) else 'CONFIRM' if all(r['verdict']=='CONFIRM' for r in out) else 'HOLD'
    return out,verdict


def evidence_graph(snapshot,metrics,atomics,verdict):
    nodes={};edges={};candidate=snapshot['contract']['candidate_id']
    def node(ident,kind,label,ref,layer='evidence'):
        nodes[ident]=dict(id=ident,type=kind,label=label,ref=ref,layer=layer)
    def edge(source,target,kind,ref=None,ident=None,layer='evidence'):
        key=ident or 'edge-'+digest([source,target,kind])[:20]
        edges[key]=dict(id=key,source=source,target=target,type=kind,ref=ref or dict(source_id=source,target_id=target),layer=layer)
    for n in snapshot['ontology']['concepts']:
        node(n['id'],'GarmentClass' if n['axis']=='item' else 'FeatureConcept',n['label'],dict(concept_id=n['id']), 'fashion')
    for r in snapshot['ontology']['relations']:
        edge(r['source'],r['target'],r['relation'],dict(relation_id=r['id'],basis=r['basis']),r['id'],'fashion')
    node(candidate,'Candidate',snapshot['candidates'][0]['label'],dict(candidate_id=candidate))
    policy_id='policy-'+snapshot['contract']['policy_version']
    node(policy_id,'Policy','고정 검증 기준',dict(policy_id=policy_id,policy=snapshot['policy'],scope=snapshot['contract']['scope']))
    for period in ('previous','current'):
        node('period-'+period,'Period',period,dict(period=period,window=snapshot['contract']['periods'][period]))
        node('collection-'+period,'CollectionRun',period+' 수집 원장',dict(period=period,ledger=snapshot['ledger']['periods'][period]))
    node('ledger','CollectionRun','고정 수집 원장',dict(ledger_id='ledger'))
    for period in ('previous','current'):edge('ledger','collection-'+period,'INCLUDES')
    for d in snapshot['documents']:
        node(d['id'],'Document',d['text'],dict(document_id=d['id'],url=d['url'],provenance=d['provenance'],sha256=d['text_sha256'],eligible=d['eligible'],promotion=d['promotion']))
        edge(d['id'],'period-'+d['period'],'IN_PERIOD');edge(d['id'],'collection-'+d['period'],'COLLECTED_IN')
        if d['author_id'] is not None:
            aid='account-'+digest([d['source_id'],d['author_id']])[:20]
            node(aid,'AuthorAccount',d['author_id'],dict(source_id=d['source_id'],author_id=d['author_id']));edge(d['id'],aid,'AUTHORED_BY')
        if d['origin_id'] is not None:
            rid='origin-'+digest([d['source_id'],d['origin_id']])[:20]
            node(rid,'Origin',d['origin_id'],dict(origin_id=d['origin_id']));edge(d['id'],rid,'ROOTED_IN')
        for h in d['reading']['hits']:
            node(h['id'],'Span',h['quote'],dict(evidence_id=h['id'],document_id=d['id'],start=h['start'],end=h['end']))
            edge(d['id'],h['id'],'HAS_SPAN')
            rid='reading-'+h['id'];node(rid,'ReactionReading',h['reaction'],dict(evidence_id=h['id'],status=h['status'],version=d['reading']['version']))
            edge(rid,h['id'],'GROUNDED_IN')
            if h['garment_id'] in nodes:edge(rid,h['garment_id'],'TARGETS')
            if h['feature_id'] in nodes:edge(rid,h['feature_id'],'ABOUT_FEATURE')
    for m in metrics:
        node(m['id'],'Metric',m['metric'],dict(metric_id=m['id']))
        edge(m['id'],policy_id,'USES_POLICY')
        for key,value in m.items():
            if type(value) in (int,float) or value is None:
                node(m['id']+'/'+key,'Metric',key,dict(metric_id=m['id'],value=value));edge(m['id'],m['id']+'/'+key,'HAS_VALUE')
        for ident in m.get('document_ids',m.get('evidence_ids',[])):
            if ident in nodes:edge(m['id'],ident,'COMPUTED_FROM')
        for ident in m.get('excluded_document_ids',[]):edge(m['id'],ident,'EXCLUDES_BY_POLICY',dict(policy_id=policy_id,document_id=ident))
    for a in atomics:
        aid=a['claim_id'];node(aid,'AtomicClaim',a['kind'],dict(claim_id=aid));edge(candidate,aid,'HAS_CLAIM')
    for a in atomics:
        aid=a['claim_id']
        for dep in a['depends_on']:edge(aid,dep,'REQUIRES')
        fid='finding-'+aid;node(fid,'Finding',a['reason'],dict(claim_id=aid,verdict=a['verdict']))
        edge(fid,aid,{'CONFIRM':'SUPPORTS','REJECT':'CONTRADICTS','HOLD':'UNRESOLVED'}[a['verdict']])
        for ident in a['evidence_ids']:
            if ident in nodes:edge(fid,ident,'BASED_ON')
    if verdict:
        node('decision','Decision',verdict,dict(verdict=verdict));edge('decision',candidate,'DECIDES')
        for a in atomics:edge('decision','finding-'+a['claim_id'],'BASED_ON')
    extra_nodes,extra_edges=stored_context.graph_nodes(snapshot)
    return dict(nodes=[*nodes.values(),*extra_nodes],edges=[*edges.values(),*extra_edges])


def result(snapshot,state):
    metrics=aggregate(snapshot,state.get('uncertain_evidence_ids',[]))
    atomics,verdict=decisions(snapshot,metrics,state.get('unresolved_atomic_claims',[]))
    single_pass=state.get('options',{}).get('execution_mode')=='single_pass'
    completed=state.get('status')=='complete' and not single_pass
    if not completed:
        atomics=[dict(a,verdict=None) for a in atomics];verdict=None
    # Running entries are actual persisted work, never fabricated completed answers.
    trace=[dict(question_id=s['question_id'],title=s['title'],status=s['status'],
        selection_source=s['selection']['source'],selection_reason=s['selection']['selection_reason'],depends_on=s['depends_on'],
        concept_ids=s['concept_ids'],relation_ids=s['relation_ids'],evidence_ids=s['evidence_ids'],claim_ids=s['claim_ids'],
        answer=s.get('answer',s.get('active_attempt',{}).get('answer')),review=s.get('semantic',s.get('active_attempt',{}).get('semantic')),disputes=s.get('disputes',[]),
        parallel_group=s.get('parallel_group'),review_status=s.get('review_status'),execution_mode=s.get('execution_mode'),
        recheck_count=max(0,len(s.get('attempts',[]))-1)) for s in state.get('steps',[])]
    graph_atomics=atomics if completed else []
    graph=evidence_graph(snapshot,metrics,graph_atomics,verdict)
    from .candidate_engine import entries
    evidence=[*entries(snapshot),*[e for e in stored_context.evidence(snapshot) if e['kind']=='excerpt']]
    known={n['id'] for n in graph['nodes']}
    for e in evidence:
        if e['id'] not in known:
            graph['nodes'].append(dict(id=e['id'],type='Span',label=e['quote'],layer='evidence',ref=dict(evidence_id=e['id'],document_id=e['document_id'],start=e['start'],end=e['end'])))
            graph['edges'].append(dict(id='span-'+e['id'],source=e['document_id'],target=e['id'],type='HAS_SPAN',layer='evidence',ref=dict(evidence_id=e['id'])))
            known.add(e['id'])
    for s in trace:
        for claim in (s.get('answer') or {}).get('claims',[]):
            if claim['id'] not in known:
                graph['nodes'].append(dict(id=claim['id'],type='Finding',label=claim['text'],layer='evidence',ref=dict(claim_id=claim['id'],question_id=s['question_id'],status=s['status'])))
                known.add(claim['id'])
            for eid in claim['evidence_ids']:
                if eid in known:graph['edges'].append(dict(id='claim-'+digest([claim['id'],eid])[:20],source=claim['id'],target=eid,type='BASED_ON',layer='evidence',ref=dict(evidence_id=eid)))
    for a in atomics:
        a.update(label={'target_reaction':'대상에 연결된 반응','repeated_reaction':'계정과 원글에서 반복','observed_increase':'비교 기간의 반응 비중 증가'}[a['kind']],rule_id=a['rule_version'],finding_ids=['finding-'+a['claim_id']])
    return dict(contract_version=VERSION,candidate_id=snapshot['contract']['candidate_id'],
        execution_status=state.get('status','prepared').upper(),verdict=verdict,
        review_status='deferred' if single_pass else 'enabled',claim_contract=dict(snapshot['contract'],execution_policy=snapshot['policy']),
        atomic_results=atomics,metrics=metrics,context_review=snapshot.get('context_review'),
        supporting_findings=[a for a in atomics if a['verdict']=='CONFIRM'],
        contradicting_findings=[a for a in atomics if a['verdict']=='REJECT'],unresolved_findings=[a for a in atomics if a['verdict']=='HOLD'],
        change_conditions=list(dict.fromkeys(t for a in atomics for t in a['change_conditions'])),scope_limitations=snapshot['scope_notes'],
        evidence_coverage=dict(documents_total=len(snapshot['documents']),
            total_documents=len(snapshot['documents']),read_documents=sum(d['reading']['status']=='complete' for d in snapshot['documents']),
            reading_complete=sum(d['reading']['status']=='complete' for d in snapshot['documents']),
            original_spans=len(snapshot['evidence_pool']),question_evidence_ids=sorted({e for s in trace for e in s['evidence_ids']}),
            uncertain_evidence_ids=state.get('uncertain_evidence_ids',[]),
            previous=snapshot['contract']['snapshot']['previous_coverage'],current=snapshot['contract']['snapshot']['current_coverage']),
        evidence=evidence,evidence_graph=graph,question_trace=trace)
