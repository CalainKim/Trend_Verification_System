"""Evidence-led questions, one synthesis and one independent review.

The map is a public evidence/decision record, not hidden model reasoning.
Partial objects are drafts until both the complete response and review pass.
"""
import json
import re

from issue_analysis.calls import invoke
from issue_analysis.gemini_transport import example_schema

VERSION = 'evidence-led-review-v2'
FAMILIES = ['identity', 'reaction', 'independence', 'comparison', 'counterevidence', 'application']
QUESTION = dict(id='q1', title='이 이슈에서 확인할 질문', family='reaction',
                parentIds=['q0'], selectionReason='선행 답의 어떤 사실 때문에 이 질문이 필요한가',
                summary='짧은 사실 중심 답변', finding='supported', basis='documents',
                citations=[dict(id='E1', quote='원문 그대로의 구절')], gap='부족한 근거, 없으면 빈 문자열')


def partial_questions(text):
    """Read complete objects only; tolerate truncation anywhere in the next one."""
    match = re.search(r'^\s*\{\s*"questions"\s*:\s*\[', text)
    if not match:
        return []
    cursor, rows, decoder = match.end(), [], json.JSONDecoder()
    while True:
        cursor += len(text[cursor:]) - len(text[cursor:].lstrip())
        if cursor >= len(text) or text[cursor] == ']':
            return rows
        try:
            value, end = decoder.raw_decode(text, cursor)
        except ValueError:
            return rows
        if not isinstance(value, dict):
            return rows
        rows.append(value)
        cursor = end
        cursor += len(text[cursor:]) - len(text[cursor:].lstrip())
        if cursor >= len(text) or text[cursor] != ',':
            return rows
        cursor += 1


def validate_questions(rows, snap, complete=True):
    if not isinstance(rows, list) or (complete and not rows):
        raise ValueError('검토 질문과 근거가 없습니다.')
    lookup = {p['id']: p for p in snap['proofs']}
    seen, result = set(), []
    for q in rows:
        if not isinstance(q, dict) or any(not isinstance(q.get(k), str) for k in ('id','title','family','selectionReason','summary','finding','basis','gap')):
            raise ValueError('질문의 형식을 확인할 수 없습니다.')
        if not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]{0,39}', q['id']) or q['id'] in seen:
            raise ValueError('질문 식별자가 중복되거나 유효하지 않습니다.')
        parents = q.get('parentIds')
        if not isinstance(parents, list) or any(not isinstance(p,str) or p not in seen for p in parents) or len(set(parents))!=len(parents):
            raise ValueError('선행 답변이 없는 질문 연결입니다.')
        if q['family'] not in FAMILIES or q['finding'] not in ('supported','contradicted','insufficient') or q['basis'] not in ('documents','aggregate','dictionary','missing'):
            raise ValueError('질문의 검토 유형을 확인할 수 없습니다.')
        if any(not q[k].strip() for k in ('title','selectionReason','summary')):
            raise ValueError('질문의 답변과 연결 이유가 필요합니다.')
        citations=q.get('citations')
        if not isinstance(citations,list):
            raise ValueError('질문의 원문 인용이 없습니다.')
        evidence=[]
        for c in citations:
            if not isinstance(c,dict) or c.get('id') not in lookup or not isinstance(c.get('quote'),str) or not c['quote'].strip() or c['quote'] not in lookup[c['id']]['text']:
                raise ValueError('질문 인용이 저장 원문과 일치하지 않습니다.')
            evidence.append({**lookup[c['id']], 'quote':c['quote']})
        if q['basis']=='documents' and not citations:
            raise ValueError('문서에 근거한 답변에는 정확한 인용이 필요합니다.')
        if q['finding']=='insufficient' and not q['gap'].strip():
            raise ValueError('미확인 질문에는 필요한 근거를 남겨야 합니다.')
        seen.add(q['id'])
        result.append({**q,'position':len(result),'evidence':evidence,'status':'draft'})
    if complete and set(q['family'] for q in result)!=set(FAMILIES):
        raise ValueError('대상, 반응, 독립성, 비교, 반증, 상품 적용 중 검토하지 않은 관점이 있습니다.')
    return result


def integrated_payload(engine, store, state, snap):
    payload=engine.ask(store,state,snap,'decision',None,payload_only=True)
    wrapper=json.loads(payload['messages'][0]['content'])
    wrapper.pop('previousAnswers',None)
    wrapper.pop('unresolvedQuestions',None)
    wrapper['facts']['definition']=snap.get('definition',{})
    wrapper['instruction']=(
        '질문 개수나 순서를 고정하지 않는다. identity, reaction, independence, comparison, counterevidence, application 여섯 관점은 확인하되 '
        '그 안에서 현재 자료의 쟁점에 맞는 질문을 만든다. 단순한 이슈는 짧게 끝내고, 품질 불만, 특정 착장 집중, 다른 상품 확산 등 '
        '서로 다른 판단이 필요하면 각각 분기한다. 각 질문은 선행 답에서 확인한 구체 사실을 selectionReason에 써서 연결한다. '
        '앞에 나온 질문 ID만 parentIds로 참조하며 여러 선행 답을 함께 대조할 수 있다. 선행 사실이 불충분하면 그것을 확정된 사실로 '
        '상속하지 않는다. 자료 없는 후속 질문을 무한 생성하지 말고 finding=insufficient와 gap으로 남긴다. '
        'questions를 JSON의 첫 필드로 출력한다. title은 자연스러운 한국어 질문 한 문장, summary는 공개 가능한 사실 중심의 짧은 답변이다. '
        '내부 사고과정이나 장황한 추론을 쓰지 않는다. 문서 주장은 citations로 원문 부분 문자열을 인용한다. '
        '집계/사전만 대조한 질문은 basis=aggregate/dictionary로 하고 문서 인용을 지어내지 않는다. '
        'summary(최종 이유)는 핵심 두세 문장, limitations는 확인하지 못한 범위만 간결히 쓴다. '
        '시어쉘 분류의 동일성을 인정하고 부정 반응은 그 대상과 이유로 한정한다. 상품 적용 조건은 같은 옷에서 확인된 G 그룹만 사용한다.')
    schema=payload['response_json_schema']
    qs=example_schema([QUESTION])
    props=qs['items']['properties']
    props['family']['enum']=FAMILIES
    props['finding']['enum']=['supported','contradicted','insufficient']
    props['basis']['enum']=['documents','aggregate','dictionary','missing']
    props['citations']['items']['properties']['id']['enum']=[p['id'] for p in snap['proofs']]
    schema['properties']={'questions':qs,**schema['properties']}
    schema['required']=['questions',*schema['required']]
    wrapper['output_schema']={'questions':[QUESTION],**wrapper['output_schema']}
    payload.update(messages=[dict(role='user',content=json.dumps(wrapper,ensure_ascii=False))],stream=True,max_tokens=16000)
    return payload


def perform(engine,store,state,snap,client):
    if state.get('reviewedFinal'):
        return state['reviewedFinal']
    if not state.get('decisionDraft'):
        state.update(phase='analysis',trace=[])
        store.save(state)
        def arrived(text):
            try:
                rows=validate_questions(partial_questions(text),snap,complete=False)
            except (ValueError,TypeError):
                return
            if len(rows)>len(state['trace']):
                state['trace']=rows
                store.save(state)
                store.event(state['id'],'questions_received',count=len(rows),status='draft')
        raw=invoke(store,state,'monitor_adaptive_analysis',integrated_payload(engine,store,state,snap),client,on_partial=arrived)
        rows=validate_questions(raw.get('questions'),snap)
        raw=engine.normalize_decision(raw,snap)
        engine.adjudicate(raw,snap,engine.answer(raw,snap))
        state.update(trace=rows,decisionDraft=raw)
        store.save(state)
    raw=state['decisionDraft']
    state.update(phase='verification')
    for q in state['trace']: q['status']='checking'
    store.save(state)
    payload=engine.ask(store,state,snap,'verification',None,payload_only=True)
    wrapper=json.loads(payload['messages'][0]['content'])
    wrapper.pop('previousAnswers',None)
    wrapper['claims']={k:raw[k] for k in ('claim','claimScope','claimKind','signalEvidence','opposingEvidence','application')}
    wrapper['questions']=[{k:q[k] for k in ('id','title','family','parentIds','summary','citations','basis','gap','selectionReason')} for q in state['trace']]
    wrapper['instruction']=(
        '첫 검토자의 최종 판정과 장문의 이유는 제공하지 않는다. 고정된 원문, 예비 원문, 집계와 사전에서 먼저 독립적으로 답을 확인한다. '
        '그 결과로 짧은 사실 주장과 질문 답을 대조한다. checks는 claim/evidence/counterevidence/scope/application 다섯 항목을 모두 포함한다. '
        'questionChecks는 받은 모든 질문 ID를 정확히 한 번씩 포함한다. status=supported는 그 답의 정확성과 적용 범위가 확인됨이며 '
        '소비자 반응이 긍정이라는 뜻이 아니다. 미확인 결론을 미확인으로 남긴 답은 정확할 수 있다. 과장된 답은 conflict, 대조 불가는 insufficient. '
        '원문 근거는 제공한 ID만 사용하고 이유는 한 문장으로 쓴다. 부족한 기간 비교 때문에 확인된 상품 분류/품목까지 부정하지 않는다.')
    check=dict(id='q1',status='supported',reason='독립 대조 결과',evidence=['E1'])
    wrapper['output_schema']['questionChecks']=[check]
    qs=example_schema([check])
    qs['items']['properties']['id']['enum']=[q['id'] for q in state['trace']]
    qs['items']['properties']['status']['enum']=['supported','conflict','insufficient']
    qs['items']['properties']['evidence']['items']['enum']=[p['id'] for p in snap['proofs']+snap['reserves']]
    payload['response_json_schema']['properties']['questionChecks']=qs
    payload['response_json_schema']['required'].append('questionChecks')
    payload.update(messages=[dict(role='user',content=json.dumps(wrapper,ensure_ascii=False))],stream=True,max_tokens=12000)
    reviewed=invoke(store,state,'monitor_adaptive_review',payload,client)
    validated=engine.answer(reviewed,snap,reserves=True)
    checks=reviewed.get('checks',[])
    qchecks=reviewed.get('questionChecks',[])
    subjects={'claim','evidence','counterevidence','scope','application'}
    ids={q['id'] for q in state['trace']}
    if not isinstance(checks,list) or len(checks)!=5 or {c.get('subject') for c in checks}!=subjects:
        raise ValueError('독립 검토의 필수 근거 대조가 끝나지 않았습니다.')
    if not isinstance(qchecks,list) or len(qchecks)!=len(ids) or {c.get('id') for c in qchecks}!=ids:
        raise ValueError('질문별 독립 검토가 누락됐습니다.')
    lookup={p['id']:p for p in snap['proofs']+snap['reserves']}
    for c in checks+qchecks:
        if c.get('status') not in ('supported','conflict','insufficient') or not isinstance(c.get('reason'),str) or not c['reason'].strip():
            raise ValueError('독립 검토 상태와 근거가 필요합니다.')
        engine.references(c.get('evidence'),lookup)
    by_id={c['id']:c for c in qchecks}
    blocked=set()
    for q in state['trace']:
        c=by_id[q['id']]
        inherited=any(p in blocked for p in q['parentIds'])
        q.update(status='completed' if c['status']=='supported' and not inherited else 'unresolved',
                 reviewStatus=c['status'],reviewReason=c['reason'],reviewEvidence=engine.references(c['evidence'],lookup))
        if inherited:
            q['reviewReason']='선행 답변이 확인되지 않아 이 연결의 판단을 보류합니다. '+q['reviewReason']
        if q['status']=='unresolved': blocked.add(q['id'])
    final=engine.adjudicate(raw,snap,engine.answer(raw,snap))
    unresolved=[c for c in checks if c['status']!='supported']
    if unresolved or blocked:
        final['verdict']='HOLD'
        reasons=[c['reason'] for c in unresolved]
        if blocked: reasons.append('분기 지도에 미확인 질문이 남아 있습니다.')
        final['reason']=' '.join(reasons[:2])
        final['limitations']+=' '+' '.join(reasons)
    if any(c['subject'] in ('application','evidence') for c in unresolved):
        final['conditions']=[]
    if any(q['id'] in blocked and q['family']=='application' for q in state['trace']):
        final['conditions']=[]
    state['steps']=[dict(role='verification',question=engine.QUESTIONS['verification'],checks=checks,**validated)]
    state['reviewedFinal']=final
    store.save(state)
    store.event(state['id'],'questions_reviewed',count=len(state['trace']),unresolved=len(blocked))
    return final
