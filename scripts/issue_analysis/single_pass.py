"""One answer per question, bounded parallel DAG waves, no semantic recheck.

Only the coordinator writes run state. Each worker owns its SQLite connection
and writes call records/events only. Siblings see the same completed-wave state.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from pathlib import Path

from . import corpus, stored_context, validation, reaction_filter
from .calls import CallFailure, CallLimit
from .questions import applicability
from .store import Store
from trend_poc.review import digest, now

VERSION = 'parallel-single-pass-v1'
NOTE = '질문별 추론을 한 번 실행했습니다. 답변의 의미 재검토와 최종 확정 판정은 수행하지 않았습니다.'


def signature():
    return digest([Path(__file__).read_text(encoding='utf8'), Path(reaction_filter.__file__).read_text(encoding='utf8')])


def is_candidate(snapshot):
    return snapshot.get('input', {}).get('kind') == 'candidate'


def plan(snapshot):
    if is_candidate(snapshot):
        from .candidate_engine import plan as candidate_plan
        questions = candidate_plan(snapshot, reaction_filter.entries(snapshot) if 'reaction_filter' in snapshot else None)
    else:
        questions = [dict(q, mode=q['execution_mode']) for q in applicability(snapshot).values() if q['applicable']]
        ids = {q['id'] for q in questions}
        for q in questions:
            q['prerequisites'] = [dep for dep in q['prerequisites'] if dep in ids]
            q['parallel_group'] = 'independent-questions'
    for q in questions:
        q['validation'] = ['question_id', 'candidate_and_relation_ids', 'exact_quotes', 'code_metrics']
        q['remedy'] = '자동 재호출 없음'
        if 'reaction_filter' in snapshot:
            titles = {'Q01': '분석할 특징과 반응 범위', 'Q05': '긍정, 부정, 언급은 각각 얼마나 있나요?',
                      'Q06': '기간별 반응 비율은 어떻게 다른가요?'}
            if q['id'] in titles:
                q.update(title=titles[q['id']], purpose=titles[q['id']])
        if q['id'] == 'Q11':
            q.update(mode='code', execution_mode='code', title='질문별 추론 결과 모으기',
                     purpose='저장된 답변과 한계를 모은다. 답변을 재판정하지 않는다.',
                     prerequisites=[row['id'] for row in questions if row['id'] != 'Q11'])
    return questions


def context(snapshot, state, question):
    if is_candidate(snapshot):
        from .candidate_engine import context as candidate_context
        filtered = 'reaction_filter' in snapshot
        ctx = candidate_context(reaction_filter.scope(snapshot) if filtered else snapshot, state, question,
                                reaction_filter.entries(snapshot) if filtered else None)
        if filtered:
            f = snapshot['reaction_filter']
            ctx['reaction_filter'] = {k: f[k] for k in ('selection', 'profile', 'selected_profile', 'periods', 'counts', 'note', 'reading_versions')}
            ctx['claim_contract'] = dict(target=f['target'], task='선택한 저장 반응의 이유와 문맥을 설명한다. 계정 비중 증가나 유행을 판정하지 않는다.')
            # Quotes retain full context; identity and navigation metadata stay local.
            ctx['evidence'] = [{k: v for k, v in e.items() if k not in ('author_id', 'root_id', 'url')}
                               for e in ctx['evidence']]
    else:
        from .engine import context as issue_context
        ctx = issue_context(snapshot, state, question['id'])
    ctx['prior_inferences'] = [dict(question_id=s['question_id'], claims=s.get('inferred_claims', []))
                               for s in state['steps'] if s.get('finished')]
    ctx['review_status'] = 'not_performed'
    return ctx


def code_answer(snapshot, state, question):
    qid = question['id']
    if qid in stored_context.QUESTION_IDS:
        return stored_context.answer(reaction_filter.scope(snapshot) if 'reaction_filter' in snapshot else snapshot, qid)
    if qid == 'Q11':
        return dict(question_id=qid, status='answered', computed_by='code', summary=NOTE,
                    claims=[], limitations=[NOTE])
    if 'reaction_filter' in snapshot and qid in ('Q01', 'Q05', 'Q06'):
        f = snapshot['reaction_filter']; p = f['profile']; n = p['counts']
        summary = (f"선택 특징의 저장 반응 {p['total']}건: 긍정 {n['positive']}건, 부정 {n['negative']}건, 언급 {n['mention']}건. "
                   f"추론 입력은 원문 {f['counts']['selected_documents']}건의 구절 {f['counts']['selected_excerpts']}개입니다. " + f['note'])
        return dict(question_id=qid, status='answered', computed_by='code', summary=summary, claims=[], reaction_profile=f)
    from .candidate_metrics import aggregate
    summaries = {
        'Q01': '입력의 품목, 특징, 기간과 수집 범위를 고정했습니다.',
        'Q04': '저장된 사전의 적용 관계를 연결했습니다.',
        'Q05': '고유 계정과 원글의 반복 수치를 집계했습니다.',
        'Q06': '저장된 이전 기간과 현재 기간의 수치를 비교했습니다.',
        'Q07': '홍보 표시와 재게시 구성을 집계했습니다.',
    }
    return dict(question_id=qid, status='answered', computed_by='code', summary=summaries[qid],
                claims=[], metrics=aggregate(snapshot), claim_contract=snapshot['contract'])


def infer(dbpath, frozen, snapshot, question, ctx, client):
    from .engine import call, ANSWER_SCHEMA
    instruction = question['purpose'] + ' 이번 질문만 한 번 답한다. 다른 답변을 검증하거나 재시도하지 않는다.'
    instruction += ' prior_inferences는 미검토 추론이다. 확인된 사실로 승격하지 않는다.'
    if 'reaction_filter' in snapshot:
        instruction += (' 기존 저장 분류를 입력 필터로 사용했다. 분류를 새로 생성하거나 정확도를 재검증하지 않는다.'
                        ' 각 구절이 말하는 착장 조건, 선호 이유, 질문 문맥을 한국어로 설명한다.'
                        ' 저장 긍정 분류여도 원문에 구체적인 호평 이유가 없으면 없다고 표시한다.'
                        ' 선택된 반응만 읽었으므로 미선택 반응의 부재나 시장 전체 유행을 주장하지 않는다.')
    if is_candidate(snapshot) and question.get('evidence_ids'):
        instruction += (' question.evidence_ids마다 독립된 claim을 만든다. 각 claim의 evidence_ids에는 해당 ID 하나만 넣고'
                        ' period와 citations의 quote는 그 근거를 그대로 사용한다. 실제 relation_ids를 연결한다.'
                        ' metrics는 빈 배열로 두고 부정 반응과 단순 언급도 포함한다.')
    with Store(dbpath) as worker:
        worker.event(frozen['id'], 'question_started', question_id=question['id'], execution_mode=VERSION)
        raw = call(worker, frozen, 'answer', dict(question=question, context=ctx, execution_mode=VERSION),
                   ANSWER_SCHEMA, instruction, client)
    attempt = dict(number=0, raw_answer=raw, evidence_ids=[e['id'] for e in ctx['evidence']],
                   reading_scope=ctx.get('reading_scope'), structural_status='passed')
    try:
        if is_candidate(snapshot):
            from .candidate_engine import check_answer
            answer = check_answer(raw, ctx, question)
        else:
            answer = validation.answer(raw, ctx, question['id'])
        attempt['answer'] = answer
    except (ValueError, TypeError, KeyError) as exc:
        attempt.update(structural_status='failed', error=str(exc))
        answer = dict(question_id=question['id'], status='insufficient', claims=[],
                      limitations=['응답의 형식 또는 근거 참조 오류로 결과를 연결하지 못했습니다.'], unresolved=[])
    return answer, attempt


def apply_answer(state, step, answer, attempt=None):
    claims = [dict(c, question_id=step['question_id']) for c in answer.get('claims', [])]
    limited = answer.get('status') == 'insufficient' or bool(attempt and attempt['structural_status'] == 'failed')
    step.update(finished=True, status='limited' if limited else 'inferred', answer=answer,
                review_status='not_performed', semantic=None, inferred_claims=claims,
                verified_claims=[], claim_ids=[c['id'] for c in claims], finished_at=now())
    if attempt is not None:
        step['attempts'] = [attempt]
    state['unresolved'].extend(answer.get('unresolved', []))


def final_result(state):
    claims = [c for s in state['steps'] for c in s.get('inferred_claims', [])]
    return dict(summary=NOTE, review_status='not_performed',
                findings=[dict(text=c['text'], claim_ids=[c['id']]) for c in claims if c['kind'] == 'fact'],
                interpretations=[dict(text=c['text'], claim_ids=[c['id']]) for c in claims if c['kind'] != 'fact'],
                limitations=list(dict.fromkeys([NOTE, *[v for s in state['steps'] for v in s.get('answer', {}).get('limitations', [])]])),
                next_actions=[])


def execute(store, ident, client=None):
    state = store.get(ident)
    if state['status'] in ('complete', 'failed', 'cancelled', 'interrupted'):
        return state
    token = store.claim(ident)
    if not token:
        return store.get(ident)
    snapshot = store.get_snapshot(state['snapshot_id'])
    state.update(status='running', error=None, execution_mode=VERSION, review_status='not_performed',
                 result_kind='injected_test_client' if client is not None else 'external_api')
    store.save(state)
    store.event(ident, 'execution_started', execution_mode=VERSION, result_kind=state['result_kind'])
    try:
        if state['versions'].get('single_pass') not in (None, signature()):
            raise ValueError('execution_code_changed_prepare_again')
        if is_candidate(snapshot):
            from .candidate_engine import execution_signature
            if state['versions'].get('verification') != execution_signature():
                raise ValueError('verification_code_changed_prepare_new_run')
        else:
            from .engine import PROMPT_VERSION, QUESTIONS
            if state['versions'].get('prompt', PROMPT_VERSION) != PROMPT_VERSION or state['versions'].get('questions', digest(QUESTIONS)) != digest(QUESTIONS):
                raise ValueError('execution_version_changed_prepare_again')
            corpus.initialize(snapshot, state)
        if not any(d['body'] for d in snapshot['corpus']['documents']):
            raise ValueError('no_originals_no_external_execution')
        if 'reaction_filter' in snapshot and not reaction_filter.entries(snapshot):
            raise ValueError('no_filtered_reactions_no_external_execution')
        questions = plan(snapshot)
        workers = state['options']['max_parallel']
        if client is None:
            from .llm_provider import configuration
            config = state['versions'].get('llm') or configuration()
            workers = min(workers, config['limits']['concurrency'])
        state['parallelism'] = dict(requested=state['options']['max_parallel'], effective=workers)
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix='issue-inference') as pool:
            while True:
                if store.get(ident)['cancel_requested']:
                    state['status'] = 'cancelled'
                    break
                done = {s['question_id'] for s in state['steps'] if s.get('finished')}
                if len(done) == len(questions):
                    state['status'] = 'complete'
                    break
                allowed = [q for q in questions if q['id'] not in done and set(q['prerequisites']) <= done]
                if not allowed:
                    raise ValueError('missing_question_prerequisite')
                # Cheap code steps are coordinator-owned. Model siblings are sent
                # together only after a common, completed dependency boundary.
                ready_code = next((q for q in allowed if q['mode'] == 'code'), None)
                wave = [ready_code] if ready_code else allowed[:workers]
                existing = {s['question_id'] for s in state['steps']}
                question_cap = state['options']['max_questions']
                if question_cap is not None:
                    remaining = max(0, question_cap - len(existing))
                    selected = []
                    for q in wave:
                        if q['id'] in existing:
                            selected.append(q)
                        elif remaining:
                            selected.append(q)
                            remaining -= 1
                    wave = selected
                if not wave:
                    raise CallLimit('질문 상한에 도달했습니다. 저장된 추론은 보존합니다.')
                if not ready_code and state['options']['max_calls'] is not None:
                    remaining = state['options']['max_calls'] - len(store.calls(ident))
                    wave = wave[:max(0, remaining)]
                    if not wave:
                        raise CallLimit('호출 상한에 도달했습니다. 저장된 추론은 보존합니다.')
                frozen = deepcopy(state)
                tasks = []
                for q in wave:
                    ctx = context(snapshot, deepcopy(frozen), q)
                    step = next((s for s in state['steps'] if s['question_id'] == q['id']), None)
                    if step is None:
                        step = dict(question_id=q['id'], title=q['title'], depends_on=q['prerequisites'],
                                    parallel_group=q.get('parallel_group'), execution_mode=VERSION,
                                    selection=dict(source='code', next_question_id=q['id'], selection_reason='선행 질문이 끝난 독립 질문을 고정 입력에서 한 번 실행합니다.'),
                                    concept_ids=[n['id'] for n in ctx['ontology']['concepts']],
                                    relation_ids=[r['id'] for r in ctx['ontology']['relations']],
                                    evidence_ids=[e['id'] for e in ctx['evidence']], claim_ids=[], attempts=[], disputes=[])
                        state['steps'].append(step)
                    step.update(finished=False, status='running', started_at=now())
                    tasks.append((q, ctx, step))
                    store.event(ident, 'question_selected', question_id=q['id'], **step['selection'])
                store.save(state)
                if ready_code:
                    q, ctx, step = tasks[0]
                    apply_answer(state, step, code_answer(snapshot, state, q))
                    store.save(state)
                    store.event(ident, 'question_finished', question_id=q['id'], status=step['status'], computed_by='code')
                    continue
                store.event(ident, 'parallel_wave_started', question_ids=[q['id'] for q, _, _ in tasks], workers=len(tasks))
                futures = {pool.submit(infer, store.path, deepcopy(frozen), snapshot, q, ctx, client): step for q, ctx, step in tasks}
                errors = []
                for future in as_completed(futures):
                    step = futures[future]
                    try:
                        answer, attempt = future.result()
                        apply_answer(state, step, answer, attempt)
                    except Exception as exc:
                        errors.append(exc)
                        step.update(status='cancelled' if getattr(exc, 'code', None) == 'cancelled' else 'failed',
                                    error_code=getattr(exc, 'code', type(exc).__name__))
                    store.save(state)
                    store.event(ident, 'question_finished', question_id=step['question_id'], status=step['status'], review_status='not_performed')
                if store.get(ident)['cancel_requested']:
                    state['status'] = 'cancelled'
                    break
                if errors:
                    raise errors[0]
        state['final'] = final_result(state)
    except CallLimit as exc:
        state.update(status='partial', error=str(exc))
        store.event(ident, 'execution_limited', reason=str(exc))
    except CallFailure as exc:
        state.update(status='cancelled' if exc.code == 'cancelled' else 'failed', error=str(exc),
                     error_code=exc.code, retry_at=exc.retry_at, billing_status=exc.billing_status)
        store.event(ident, 'execution_failed', error_code=exc.code)
    except Exception as exc:
        state.update(status='failed', error='추론 실행 오류: ' + type(exc).__name__)
        store.event(ident, 'execution_failed', reason=state['error'])
    finally:
        if is_candidate(snapshot):
            from .candidate_metrics import result
            state['verification'] = result(snapshot, state)
        else:
            from .engine import local_result
            state['local_result'] = local_result(snapshot, state)
        state['updated_at'] = now()
        store.save(state)
        store.event(ident, 'execution_finished', status=state['status'])
        store.release(ident, token)
    return state
