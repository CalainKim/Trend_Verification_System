"""Server-owned questionnaire, applicability, prerequisites and bounded remedies."""
from .snapshot import target_counts
VERSION='issue-questions-v4-observed-relations'
DEFINITIONS=[
 ('Q01','이 이슈가 가리키는 대상은 무엇인가?','품목, 특징, 표현을 구분하고 미확정 연결을 남긴다.',[],['target','excerpts','ontology']),
 ('Q02','누가 무엇을 어떻게 평가했는가?','구절마다 평가 대상을 확인하고 다른 품목으로 감정을 전이하지 않는다.',['Q01'],['excerpts','context']),
 ('Q03','같은 표현인가, 구별할 개념인가?','등록된 별칭과 이름이 비슷한 별개 개념을 구분한다. 새 표현을 자동 등록하지 않는다.',['Q01'],['aliases','context']),
 ('Q04','관계가 실제 사전에 있고 이 품목에 적용되는가?','품목군, 필수 품목, 상하위와 속성 적용 범위를 검사한다. 관계 존재를 관측으로 바꾸지 않는다.',['Q01'],['ontology','excerpts']),
 ('Q05','여러 작성자와 원글에서 반복되는가?','미상 작성자, 원글 집중과 재게시를 고려한다. 원문 수와 사람 수를 구분한다.',['Q02'],['facts','ledger']),
 ('Q06','전후 기간을 비교할 수 있고 무엇이 달라졌는가?','수집 현황의 비교 가능 여부와 코드 수치를 사용한다. 0건과 미수집, 실패, 미처리를 구분한다.',['Q02'],['facts','ledger']),
 ('Q07','홍보와 재공유, 이용자 반응은 어떻게 구성되는가?','광고를 관심에서 일괄 배제하지 않는다. 기존 탐지 제외 정책, 전체 원장 구성, 개별 반응을 구분한다.',['Q02'],['ledger','context']),
 ('Q08','상충하는 반응이나 다른 설명이 있는가?','반대 구절을 보존하고 부정, 질문, 조건부 평가와 맥락의 다른 설명을 점검한다.',['Q02','Q12','Q13'],['excerpts','context']),
 ('Q09','다른 품목에서도 같은 특징에 대한 반응이 있는가?','실제 공통 관계와 각 품목의 현재 구절로만 시즌 해석 가설을 만든다. 장기 지속 예측이 아니다.',['Q02','Q04'],['related_items','ontology']),
 ('Q10','현재 근거로 MD가 무엇을 검토할 수 있는가?','확인한 품목과 특징을 보유 상품 검토에 연결한다. 자동 발주, 노출 변경, 매출 효과를 확정하지 않는다.',['Q02','Q08'],['excerpts','ontology','prior_verified']),
 ('Q12','저장된 쇼핑 관심은 계절 수준과 비교해 어떤가?','같은 조회 조건의 지수와 과거 같은 시기 증감을 비교한다. 계절 상승을 자동 반증으로 삼지 않고 기준 위·범위 안·아래와 미확인을 구분한다.',['Q06'],['stored_market','facts']),
 ('Q13','계절·행사·홍보와 함께 나타난 반응인가?','원문의 이슈 단서와 적용 범위를 확인한다. 함께 등장했다는 사실을 원인으로 단정하거나 실제 반응을 지우지 않는다.',['Q02'],['stored_issue_cues','context']),
 ('Q11','마지막 주장과 빠진 검토를 원문으로 다시 확인했는가?','앞 단계의 검증된 주장과 원문을 재대조한다. 미해결 범위를 결론에 남긴다.',['Q10'],['prior_verified','excerpts','facts'])]
DEFINITIONS.insert(-1, ('Q14','어떤 인물과 옷, 특징에서 관심이 관측됐는가?',
    '관계별 원문과 양방향 비중을 비교한다. 같은 옷의 근거만 연결하고 다른 인물, 상품, 출처와 반대·정정 근거도 확인한다. 관계 비중을 인과적 기여로 표현하지 않는다.',
    ['Q02'],['observed_relations','excerpts','facts']))
QUESTIONS={qid:dict(id=qid,version=VERSION,title=title,purpose=purpose,prerequisites=deps,data_requirements=requirements,
    output_contract='validation.answer: question_id/status/claims/counterevidence/limitations/unresolved',
    validation_examples={'accept':'입력에 있는 대상·관계 ID와 정확한 원문 구절, 같은 범위의 코드 수치',
                         'reject':['다른 품목의 평가 전이','없는 관계 ID','원문에 없는 인용','미수집을 0건으로 변경','해석을 관측 사실로 표시']},
    allowed_tools=['expand_context','more_examples','related_items','earlier_archive'],
    validation=['question_id','candidate_and_relation_ids','exact_quotes','code_metrics','separate_semantic_review'],
    remedy='자료 확장은 각 도구 1회, 구조/의미 오류 보완 답변은 질문당 최대 1회',
    completion='검증된 주장 또는 해당 질문의 명시적인 한계가 저장되어야 다음 단계로 이동')
    for qid,title,purpose,deps,requirements in DEFINITIONS}
CONDITIONS={'Q03':'별칭 또는 미확정 대상','Q04':'적용 가능한 실제 관계','Q05':'현재 대상 원문 2건 이상',
            'Q07':'광고 표시·재공유·원글 집중 중 하나','Q09':'같은 특징의 다른 품목 현재 근거'}
for q,d in QUESTIONS.items():
    d['applies_when']=CONDITIONS.get(q,'이슈 존재')
    d['required']=q in {'Q01','Q02','Q06','Q08','Q10','Q11','Q12','Q13'}
    d['required_when_applicable']=q in {'Q04','Q05','Q07','Q14'}
    d['final_gate']=q=='Q11'
    d['execution_mode']='code' if q in ('Q12','Q13') else 'llm'


def verified_shared_features(snapshot, steps):
    """A verified answer can lead from a person or garment to a common feature."""
    referenced = {rid for step in steps for claim in step.get('verified_claims', [])
                  for rid in claim.get('relation_ids', [])}
    if not referenced:
        return False
    bundle = snapshot['relation_context']
    center = bundle['center']['id']
    relevant = {center}
    for edge in bundle['edges']:
        if (edge['status'] == 'supported' and edge['metrics']['current']['documents']
                and center in (edge['target'], edge['source'])):
            relevant.update((edge['target'], edge['source']))
    items = {}
    for edge in bundle['edges']:
        if (edge['id'] in referenced and edge['type'] == 'has_feature' and edge['target'] in relevant
                and edge['status'] == 'supported' and edge['metrics']['current']['documents']):
            items.setdefault(edge['target'], set()).add(edge['context']['itemId'])
    return any(len(group) > 1 for group in items.values())


def applicability(snapshot, steps=()):
    issue=snapshot['issue'];main=snapshot['candidates'][0];current=snapshot['periods']['current']
    promotional=any(w['promotions'].get('disclosed',0) or w['exact_repost_suspects'] for w in snapshot['periods'].values())
    concentrated=target_counts(current).get('largestOriginShare',0)>.5 and target_counts(current)['documents']>1
    aliases=any(c.get('aliases') for c in snapshot['ontology']['concepts'])
    applicable={q:True for q in QUESTIONS}
    applicable.update(Q03=aliases or not main['resolved'],Q04=bool(snapshot['ontology']['relations']),
                      Q05=target_counts(current)['documents']>=2,Q07=bool(promotional or concentrated),
                      Q09=len(snapshot['candidates'])>1 and bool(main['feature_id']) and main['resolved'])
    applicable['Q14']=bool(snapshot.get('relation_context',{}).get('edges'))
    interest = snapshot.get('interest_questions')
    if interest is not None:
        # The selected window can have a person with no garment or a feature
        # across several garments. Branch on observations in this frozen scope.
        shared = 'Q09' in interest or verified_shared_features(snapshot, steps)
        applicable.update(
            Q03=bool(aliases), Q04=shared, Q05='Q05' in interest,
            Q07='Q07' in interest, Q09=shared, Q14='Q14' in interest,
            Q12=bool(snapshot['context_review']['market']['series']),
            Q13=bool(snapshot['context_review']['issues']['total_cues']),
        )
    required={q for q,d in QUESTIONS.items() if d.get('required') or d.get('required_when_applicable') and applicable[q]}
    if interest is None and not main['resolved']:required.add('Q03')
    if interest is not None:
        required={q for q in required if applicable[q]}
        if applicable['Q09']:required.add('Q09')
    result={}
    for q,d in QUESTIONS.items():
        deps=d['prerequisites']
        if interest is not None:
            deps=[p for p in deps if applicable[p]]
            if q=='Q07' and applicable['Q05']:
                deps=deps+['Q05']
            if q=='Q09':
                deps += [p for p in ('Q07','Q14') if applicable[p]]
            if q=='Q10':
                deps += [p for p in ('Q05','Q06','Q07','Q14','Q09') if applicable[p]]
        reason='자료와 주장별 검토 조건 충족' if applicable[q] else '이 이슈의 사본에 해당 대상 또는 관계 근거 없음'
        if interest and q in interest:reason=interest[q]['reason']
        elif interest is not None and q=='Q09' and applicable[q]:
            reason='앞선 답에서 같은 특징을 두 품목에 직접 연결한 현재 근거가 검증됐습니다.'
        result[q]=dict(d,prerequisites=deps,applicable=applicable[q],required=q in required,applicability_reason=reason)
    search = snapshot.get('feature_search')
    if search:
        if any('position' in query for query in search['questions'].values()):
            # Serialized snapshots sort object keys; the historical instrument
            # has its own order, independent of the storage representation.
            ordered = sorted(search['questions'].items(), key=lambda pair: pair[1]['position'])
            catalog = {}
            prior = []
            for q, query in ordered:
                if q == 'Q11' and interest is not None:
                    for extra in ('Q05','Q07','Q14','Q09'):
                        if result[extra]['applicable']:
                            catalog[extra] = dict(result[extra], required=True, prerequisites=prior)
                            prior = [extra]
                catalog[q] = dict(result.get(q,result['Q02']), id=q, title=query['title'],
                    purpose=query['purpose'], prerequisites=prior, applicable=True, required=True,
                    final_gate=q=='Q11', stage=query['stage'], position=query['position'],
                    applicability_reason=query['stage']+' 단계에서 '+query['title'])
                prior = [q]
            return catalog
        focus = search['focus']
        for ident, query in search['questions'].items():
            row = dict(result.get(ident, result['Q02']), id=ident, title=query['title'],
                       purpose=query['title'] + ' 검색된 구절의 평가 대상과 품목을 확인한다. 관련 구절이 없으면 미확인으로 남긴다.')
            if ident == focus:
                row.update(required=True, applicable=True, prerequisites=['Q01'],
                           applicability_reason=search['label'] + '의 사전 분류에 맞는 상세 질문입니다.')
            if ident == 'Q02':
                row['prerequisites'] = [*row['prerequisites'], focus]
            result[ident] = row
        if snapshot.get('source_manifest', {}).get('date_basis') == 'published_retrospective':
            # A search-selected archive supports garment/feature interpretation and
            # a check across original posts, but has no comparable collection panel.
            in_scope = {*search['questions'], 'Q05', 'Q09', 'Q11'}
            current_items = {e['item_id'] for e in search['evidence'] if e['period'] == 'current' and e.get('item_id')}
            if len(current_items) < 2:
                in_scope.discard('Q09')
            for q, row in result.items():
                if q not in in_scope:
                    row.update(applicable=False, required=False, applicability_reason='착장 검색 표본의 특징 검토 범위 밖입니다.')
            active={q for q,row in result.items() if row['applicable']}
            for row in result.values():
                row['prerequisites']=[dep for dep in row['prerequisites'] if dep in active]
            result['Q11']['prerequisites']=[q for q in ('Q05','Q08','Q09') if q in active]
    return result


def eligible(snapshot,steps):
    catalog=applicability(snapshot,steps);done={s['question_id'] for s in steps if s.get('finished')}
    allowed=[]
    for q,d in catalog.items():
        if q in done or not d['applicable'] or not set(d['prerequisites'])<=done:continue
        if d.get('final_gate') and any(x['required'] and x['id'] not in done for x in catalog.values() if not x.get('final_gate')):continue
        allowed.append(q)
    can_finish=all(not x['required'] or x['id'] in done for x in catalog.values())
    return allowed,can_finish
