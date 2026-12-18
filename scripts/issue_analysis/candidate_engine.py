"""Candidate question DAG with persisted, bounded evidence rechecks.

Independent questions are explicitly grouped but run sequentially in v1. This
keeps one SQLite owner and one state writer; it never advertises fake parallelism.
"""
from .candidate import VERSION
from .candidate_metrics import aggregate, decisions, result
from .questions import QUESTIONS
from . import validation as check
from . import stored_context
from .calls import CallFailure, CallLimit
from trend_poc.review import now, digest


def execution_signature():
    from pathlib import Path
    root=Path(__file__).parent
    return digest({name:(root/name).read_text(encoding='utf8') for name in
        ('candidate.py','candidate_metrics.py','candidate_engine.py','validation.py','questions.py','stored_context.py')})


def entries(snapshot):
    """Every stored reading and uncovered document is represented; no top-N cap."""
    from .corpus import split
    out=list(snapshot['evidence_pool'])
    for d in snapshot['documents']:
        if d['reading']['hits'] and d['reading']['status']=='complete':continue
        for start,end,text in split(d['text'],3600,180):
            out.append(dict(id='chunk-'+digest([d['id'],start,end])[:20],kind='excerpt',candidate_id=snapshot['contract']['candidate_id'],
                document_id=d['id'],quote=text,context=text,start=start,end=end,period=d['period'],
                item_id=snapshot['contract']['claim']['garment_id'],feature_id=snapshot['contract']['claim']['feature_id'],
                reading_status='unprocessed',sentiment='review',relation_ids=[],source=d['source_id'],provenance=d['provenance']))
    return out


def plan(snapshot, selected_evidence=None):
    readings = entries(snapshot) if selected_evidence is None else selected_evidence
    steps=[]
    def add(qid,base,deps,mode='code',evidence=(),group=None):
        steps.append(dict(id=qid,title=QUESTIONS[base]['title'],purpose=QUESTIONS[base]['purpose'],
            prerequisites=list(deps),required=True,applicable=True,mode=mode,evidence_ids=list(evidence),parallel_group=group))
    add('Q01','Q01',[])
    add('Q04','Q04',['Q01'])
    def batches_of(rows):
        batches=[];batch=[];size=0
        for e in rows:
            n=len(e.get('context',e['quote']).encode())
            if batch and (size+n>14000 or len(batch)>=4):batches.append(batch);batch=[];size=0
            batch.append(e['id']);size+=n
        if batch:batches.append(batch)
        return batches
    batches=batches_of(readings)
    for i,batch in enumerate(batches):
        add('Q02' if len(batches)==1 else f'Q02-{i+1:03d}','Q02',['Q04'],'llm',batch,'reading-independent')
        if len(batches)>1:steps[-1]['title']+=f' ({i+1}/{len(batches)})'
    reading=[s['id'] for s in steps if s['mode']=='llm']
    deps=reading or ['Q04']
    add('Q05','Q05',deps,group='independent-aggregates')
    add('Q06','Q06',deps,group='independent-aggregates')
    add('Q12','Q12',['Q06'],group='stored-context')
    add('Q13','Q13',deps,group='stored-context')
    m=aggregate(snapshot)[1]
    if m['promotion_documents'] or m['duplicate_author_posts'] or m['largest_origin_author_share']>.5:
        add('Q07','Q07',deps,group='independent-aggregates')
    opposing=batches_of([e for e in readings if e['sentiment'] in ('negative','review')]) or [[]]
    for i,batch in enumerate(opposing):
        add('Q08' if len(opposing)==1 else f'Q08-{i+1:03d}','Q08',['Q05','Q06','Q12','Q13'],'llm',batch,'counterevidence')
    add('Q11','Q11',[s['id'] for s in steps])
    return steps


def context(snapshot,state,question=None,selected_evidence=None):
    metrics=aggregate(snapshot,state.get('uncertain_evidence_ids',[])) if selected_evidence is None else []
    evidence=entries(snapshot) if selected_evidence is None else list(selected_evidence)
    if question and question['evidence_ids']:
        evidence=[e for e in evidence if e['id'] in question['evidence_ids']]
    elif question and question['mode']=='code':
        evidence=[e for e in evidence if e['period']=='current'] if question['id'] in ('Q05','Q07') else []
    elif question and question['id']=='Q08':
        # Counterevidence was read in Q02 batches. Audit its IDs and metrics here,
        # rather than pretending a small representative quote set is the corpus.
        evidence=[dict(id=e['id'],kind='reading_reference',document_id=e['document_id'],period=e['period'],
            reaction=e['sentiment'],reading_status=e['reading_status']) for e in evidence]
    for m in metrics:
        if question and question['id'] in ('Q01','Q04'):continue
        if question and question['id'] in ('Q05','Q07') and m['period']!='current':continue
        evidence.append(dict(id=m['id'],kind='computed_metric',period=m['period'],metric=m['metric']))
        for k,v in m.items():
            if type(v) in (int,float) or v is None:
                evidence.append(dict(id=m['id']+'/'+k,kind='fact',period=m['period'],metric=k,value=v))
    evidence.append(dict(id='ledger',kind='manifest',periods=snapshot['ledger']['periods']))
    if not question or question['id'] in ('Q12','Q13','Q11') or question['id'].startswith('Q08'):
        evidence.extend(stored_context.evidence(snapshot))
    return dict(snapshot_sha256=snapshot['snapshot_sha256'],candidates=snapshot['candidates'],ontology=snapshot['ontology'],
        claim_contract=snapshot['contract'],policy=snapshot['policy'],provenance=snapshot['provenance'],evidence=evidence,
        metrics=metrics,prior_findings=[dict(question_id=s['question_id'],
            claims=[c for c in s.get('verified_claims',[]) if set(c['evidence_ids'])&set(question['evidence_ids'])],disputes=s.get('disputes',[]))
            for s in state['steps'] if question and question['id'].startswith('Q08') and s.get('finished') and
            any(set(c['evidence_ids'])&set(question['evidence_ids']) for c in s.get('verified_claims',[]))],
        collection_scope=snapshot['scope_notes'],unresolved=[])


def check_answer(raw,ctx,question):
    answer=check.answer(raw,ctx,question['id'])
    if question['evidence_ids']:
        covered={eid for claim in answer['claims'] for eid in claim['evidence_ids']}
        if not set(question['evidence_ids'])<=covered:
            raise ValueError('missing_required_reading_evidence')
        # A clear reading needs a direct quotation and the actual applicability edge.
        for eid in question['evidence_ids']:
            claim=next(c for c in answer['claims'] if eid in c['evidence_ids'])
            if not any(x['evidence_id']==eid for x in claim['citations']) or not claim['relation_ids']:
                raise ValueError('missing_reading_quote_or_relation')
    if not answer['claims']:
        raise ValueError('missing_question_claims')
    return answer


def run_semantic(store,state,snapshot,step,question,client):
    from .engine import call, ANSWER_SCHEMA, SEMANTIC_SCHEMA
    ctx=context(snapshot,state,question)
    reading_instruction = '이번 질문에 배정된 근거로 답한다. 수치와 최종 판정은 집계 질문에서 다룬다.'
    if question['evidence_ids']:
        reading_instruction += (
            ' question.evidence_ids의 각 ID에 대해 claims에 독립된 항목을 하나씩 만든다. '
            '각 항목의 evidence_ids에는 그 ID 하나만, period에는 해당 구절의 period를 그대로 넣는다. '
            'citations에는 같은 ID와 원문 그대로의 인용을, relation_ids에는 해당 품목에 등록된 실제 관계 ID를 넣는다. '
            '각 text는 인용에서 무엇을 두고 왜 좋아하거나 불편해하는지, 또는 평가 없이 언급하는지 한국어로 설명한다. '
            '원문에 없는 의도는 추론하지 않는다. 모호하면 limitations와 status에 표시한다. '
            'metrics는 항상 빈 배열 []로 반환하고 집계값을 인용하거나 기간을 비교하지 않는다. '
            '반대 후기나 단순 언급도 해당 ID의 claims 항목에 포함한다.')
    while not step.get('finished'):
        if store.get(state['id'])['cancel_requested']:return
        attempt=step.setdefault('active_attempt',dict(number=len(step['attempts'])))
        if 'answer' not in attempt and 'structural_error' not in attempt:
            raw=call(store,state,'answer',dict(question=question,context=ctx,feedback=step.get('feedback')),
                ANSWER_SCHEMA,reading_instruction,client)
            attempt['raw_answer']=raw
            try:attempt['answer']=check_answer(raw,ctx,question)
            except (ValueError,TypeError,KeyError) as exc:attempt['structural_error']=str(exc)
            store.save(state);store.event(state['id'],'answer_checked',question_id=question['id'],status='failed' if 'structural_error' in attempt else 'passed')
        if 'answer' in attempt and 'semantic' not in attempt and 'semantic_error' not in attempt:
            draft=attempt['answer'];claims=[*draft['claims'],*[dict(id=question['id']+'::counter:'+str(i),text=x['text'],evidence_ids=x['evidence_ids']) for i,x in enumerate(draft['counterevidence'])]]
            raw=call(store,state,'verification',dict(question=question,context=ctx,claims=claims),SEMANTIC_SCHEMA,
                '주장별로 원문·관계·코드 수치를 재대조한다. 반박에는 제공된 근거 ID와 구체적 이유가 필요하다. 동의는 정답 보증이 아니다. 원문의 반대 반응은 해당 반응만 설명하며 수치나 후보 판정을 덮지 않는다.',client)
            try:attempt['semantic']=check.semantic(raw,claims,ctx)
            except (ValueError,TypeError,KeyError) as exc:attempt['semantic_error']=str(exc)
            store.save(state);store.event(state['id'],'semantic_checked',question_id=question['id'],checks=attempt.get('semantic',{}).get('checks',[]))
        unsupported=[x for x in attempt.get('semantic',{}).get('checks',[]) if x['verdict']!='supported']
        bad=bool(attempt.get('structural_error') or attempt.get('semantic_error') or unsupported or attempt.get('answer',{}).get('status')=='insufficient')
        disputes=[dict(claim_id=x['claim_id'],reason=x['reason'],evidence_ids=x['evidence_ids'],
            reviewer_verdict=x['verdict'],status='unresolved',recheck_result='pending',attempt=attempt['number']) for x in unsupported]
        if bad and not disputes:
            disputes=[dict(claim_id=question['id']+'-unresolved',reason=attempt.get('structural_error') or attempt.get('semantic_error') or '판독자가 의미를 확정하지 못했습니다.',
                evidence_ids=question['evidence_ids'] or ['ledger'],status='unresolved',recheck_result='pending',attempt=attempt['number'])]
        step['disputes'].extend(disputes);step['attempts'].append(attempt);step.pop('active_attempt',None)
        if bad and len(step['attempts'])<=state['options']['max_revisions']:
            step['feedback']=dict(disputes=disputes,previous_answer=attempt.get('answer'),
                instruction='검토자의 결론을 따르지 말고 고정 원문·관계·수치를 다시 확인합니다. 원문이 없는 주장은 미확정으로 남깁니다.')
            store.save(state);store.event(state['id'],'question_rechecking',question_id=question['id'],disputes=disputes);continue
        # Agreement after a conflict is not new evidence. Preserve unresolved
        # claims unless the original disputed assertion was explicitly withdrawn.
        unresolved=[];draft=attempt.get('answer',{});claims=draft.get('claims',[])
        for dispute in step['disputes']:
            original=next((c for a in step['attempts'] for c in a.get('answer',{}).get('claims',[]) if c['id']==dispute['claim_id']),None)
            replacement=next((c for c in claims if c['id']==dispute['claim_id']),None)
            withdrawn=bool(original and replacement and original['text']!=replacement['text'] and not bad)
            dispute.update(status='withdrawn' if withdrawn else 'unresolved',
                recheck_result='original_claim_withdrawn' if withdrawn else 'same_evidence_cannot_resolve_by_vote')
            if not withdrawn:unresolved.append(dispute)
        limited=bad or bool(unresolved)
        # A withdrawn statement does not repair the underlying stored reading.
        # Its old evidence remains ambiguous until a new, explicit reading exists.
        if step['disputes'] and question['evidence_ids']:
            affected=set(question['evidence_ids'])
            affected.update(e['document_id'] for e in ctx['evidence'] if e['id'] in affected and e['id'].startswith('chunk-'))
            state['uncertain_evidence_ids']=sorted(set(state.get('uncertain_evidence_ids',[]))|affected)
        if limited:
            affected=set(e for d in unresolved for e in d['evidence_ids'])
            if question['evidence_ids']:affected.update(question['evidence_ids'])
            affected.update(e['document_id'] for e in ctx['evidence'] if e['id'] in affected and e['id'].startswith('chunk-'))
            state['uncertain_evidence_ids']=sorted(set(state.get('uncertain_evidence_ids',[]))|affected)
            if not question['evidence_ids']:
                state['unresolved_atomic_claims']=sorted(set(state.get('unresolved_atomic_claims',[]))|{'observed_increase'})
        accepted={x['claim_id'] for x in attempt.get('semantic',{}).get('checks',[]) if x['verdict']=='supported'}-{d['claim_id'] for d in unresolved}
        step.update(finished=True,status='limited' if limited else 'verified',answer=draft,semantic=attempt.get('semantic'),
            verified_claims=[dict(c,question_id=question['id']) for c in claims if c['id'] in accepted],claim_ids=[c['id'] for c in claims])
        store.save(state);store.event(state['id'],'question_finished',question_id=question['id'],status=step['status'])


def execute(store,ident,client=None):
    state=store.get(ident)
    if state['status'] in ('complete','failed','cancelled','interrupted'):return state
    token=store.claim(ident)
    if not token:return store.get(ident)
    snapshot=store.get_snapshot(state['snapshot_id']);questions=plan(snapshot)
    state.update(status='running',error=None,result_kind='injected_test_client' if client else 'external_api')
    store.save(state);store.event(ident,'execution_started',result_kind=state['result_kind'],execution_mode='sequential',contract_version=VERSION)
    try:
        if state['versions'].get('verification') != execution_signature():
            raise ValueError('verification_code_changed_prepare_new_run')
        while True:
            if store.get(ident)['cancel_requested']:state['status']='cancelled';break
            done={s['question_id'] for s in state['steps'] if s.get('finished')}
            if all(q['id'] in done for q in questions):break
            step=next((s for s in state['steps'] if not s.get('finished')),None)
            if step:
                question=next(q for q in questions if q['id']==step['question_id'])
            else:
                if state['options']['max_questions'] is not None and len(state['steps'])>=state['options']['max_questions']:
                    raise CallLimit('필수 질문이 남아 있어 판정을 생성하지 않습니다.')
                allowed=[q for q in questions if q['id'] not in done and set(q['prerequisites'])<=done]
                if not allowed:raise ValueError('missing_question_prerequisite')
                question=allowed[0]
                ctx=context(snapshot,state,question)
                step=dict(question_id=question['id'],title=question['title'],depends_on=question['prerequisites'],
                    parallel_group=question['parallel_group'],execution_mode='sequential',
                    selection=dict(source='code',next_question_id=question['id'],selection_reason='고정 주장에 필요한 선행 조건을 충족한 질문입니다. 독립 질문은 같은 사본의 등록 순서로 실행합니다.'),
                    concept_ids=[n['id'] for n in snapshot['ontology']['concepts']],relation_ids=[r['id'] for r in snapshot['ontology']['relations']],
                    evidence_ids=[e['id'] for e in ctx['evidence']],claim_ids=[],attempts=[],disputes=[],finished=False,status='running')
                state['steps'].append(step);store.save(state);store.event(ident,'question_selected',question_id=question['id'],**step['selection'])
            if question['mode']=='llm':
                run_semantic(store,state,snapshot,step,question,client)
            else:
                if question['id'] in stored_context.QUESTION_IDS:
                    answer=stored_context.answer(snapshot,question['id'])
                    step.update(finished=True,status='verified',answer=answer,verified_claims=[dict(c,question_id=question['id']) for c in answer['claims']],
                        semantic=dict(kind='deterministic_validation',checks=[]),claim_ids=[c['id'] for c in answer['claims']])
                    store.save(state);store.event(ident,'question_finished',question_id=question['id'],status='verified',computed_by='code')
                    continue
                metrics=aggregate(snapshot,state.get('uncertain_evidence_ids',[]));atomics,_=decisions(snapshot,metrics,state.get('unresolved_atomic_claims',[]))
                summaries={
                    'Q01':'품목·특징·반응·기간·수집 패널과 판정 기준을 입력 계약으로 고정했습니다.',
                    'Q04':'사전의 실제 적용 관계와 원문 판독에 기록된 관계 ID를 대조했습니다. 관계 자체를 관측 반응으로 세지 않습니다.',
                    'Q05':f"현재 기간 고유 반응 계정은 {metrics[1]['numerator_lower']}~{metrics[1]['numerator_upper']}개, 확인된 원글은 {metrics[1]['origins_lower']}개입니다.",
                    'Q06':'두 기간의 기본 표본·분모·판독 버전과 자료 완결성을 검사하고 비중 차이의 가능 범위를 계산했습니다.',
                    'Q07':f"현재 기간 같은 계정의 추가 게시 {metrics[1]['duplicate_author_posts']}건과 홍보 표시 {metrics[1]['promotion_documents']}건을 별도로 확인했습니다.",
                    'Q11':'필수 질문 누락 여부와 주장별 근거를 검사했습니다. 최종 판정은 코드의 원자 주장 결합 규칙으로 생성합니다.'}
                answer=dict(question_id=question['id'],status='answered',computed_by='code',summary=summaries[question['id']],metrics=metrics,
                    claim_contract=snapshot['contract'],policy=snapshot['policy'])
                step.update(finished=True,status='verified',answer=answer,semantic=dict(kind='deterministic_validation',checks=[]),
                    claim_ids=[a['claim_id'] for a in atomics],verified_claims=[])
                store.save(state);store.event(ident,'question_finished',question_id=question['id'],status=step['status'])
        if state['status']=='running':
            state['status']='complete'
            verification=result(snapshot,state)
            state['final']=dict(summary='고정 수집 패널의 후보 검증: '+verification['verdict'],
                findings=verification['supporting_findings'],limitations=verification['scope_limitations'],next_actions=verification['change_conditions'])
    except CallLimit as exc:
        state.update(status='partial',error=str(exc));store.event(ident,'execution_limited',reason=str(exc))
    except CallFailure as exc:
        cancelled=store.get(ident)['cancel_requested']
        state.update(status='cancelled' if cancelled or getattr(exc,'code',None)=='cancelled' else 'failed',error=str(exc),
            error_code=getattr(exc,'code',None),retry_at=getattr(exc,'retry_at',None),billing_status=getattr(exc,'billing_status',None))
        store.event(ident,'execution_failed',reason=str(exc),error_code=state['error_code'])
    except Exception as exc:
        state.update(status='failed',error='후보 검증 단계 오류: '+type(exc).__name__);store.event(ident,'execution_failed',reason=state['error'])
    finally:
        state['verification']=result(snapshot,state);state['updated_at']=now();store.save(state)
        store.event(ident,'execution_finished',status=state['status']);store.release(ident,token)
    return state
