"""Question-specific lexical retrieval over an immutable feature evidence set."""
from collections import Counter

from common import VOCAB
from evidence_graph.interest_mentions import sentence_spans
from tag_reader import garment_terms, normalized, tagged_spans
from trend_poc.review import digest

VERSION = 'feature-question-search-v3'


def questionnaire(label, focus, details):
    """Adapt the team's November 18 context → garment → attribute instrument."""
    rows = [
        ('C1', '맥락', f'{label} 관련 글은 언제 게시됐고, 판단 시점에 확보한 자료는 어디까지인가?', [],
         '게시일, 실제 수집 시각, 분석 기준일을 구분한다. 소급 보관본을 당시 감지한 자료로 쓰지 않는다.'),
        ('C2', '맥락', '같은 계절에도 반복된 변화인가? 올해 자료와 대조할 기준이 있는가?',
         ['봄','여름','가을','겨울','계절','시즌','기온','작년'],
         '전년 동기 자료와 올해 계절 언급을 구분한다. 쇼핑 클릭 지수는 착장 반응과 다른 측정값이다.'),
        ('C3', '맥락', '누가 처음 노출했고, 이후에 다른 사람이 독립적으로 공유했다는 근거가 있는가?',
         ['협찬','광고','제품제공','제품 제공','제공받','캠페인','착용샷','공유','재게시','보고 샀'],
         '홍보 표시, 원생산자, 후속 공유를 별도로 확인한다. 함께 등장했다는 사실로 전파를 추정하지 않는다.'),
        ('C4', '맥락', '언급·클릭·구매·직접 착용 중 실제로 확인되는 행동은 무엇인가?',
         ['입어','입었','착용','매치','코디','구매','샀','내돈내산','클릭','검색'],
         '글쓴이의 직접 행동과 타인의 착장을 소개한 글을 구분한다. 관심을 구매로 해석하지 않는다.'),
        ('Q01', '품목', f'어떤 옷을 {label} 범위에 포함하며, 비슷해도 제외할 옷은 무엇인가?', [],
         '검색 별칭과 직접 연결된 품목을 확인한다. 함께 코디한 다른 옷의 특징을 옮기지 않는다.'),
        ('I2', '품목', '같은 조건의 두 기간에서 이 품목의 관심은 얼마나 달라졌는가?', [],
         '기간별 고유 문서 수와 분모를 확인한다. 수집 범위가 비교 불가능하면 표본 수만 제시한다.'),
        ('I3', '품목', '콘텐츠에 나온 옷과 사람들이 검색·클릭한 옷이 같다는 직접 근거가 있는가?',
         ['검색','클릭','찾아보','찾아봤','보고 샀','보고 구매','품번','상품번호'],
         '동일 상품이나 품목을 잇는 식별 근거를 요구한다. 유사한 이름과 시점만으로 서로 연결하지 않는다.'),
        ('I4', '품목', '한 상품·브랜드·캠페인에 집중됐나, 다른 상품에서도 독립적으로 나타났나?', [],
         '서로 다른 문서·작성자·원글·상품을 구분한다. 여러 품목을 한 글에서 소개해도 독립된 반응은 한 건이다.'),
        ('A1', '속성', f'{label}의 어떤 특징을 같은 것으로 묶고, 무엇과 구분해야 하나?', details,
         '사전의 특징 정의와 원문 표현을 비교한다. ' + ('짜임을 핏이나 섬유 조성과 구분한다.' if focus=='QT1'
                                           else '부위와 마감을 글에서 함께 언급한 다른 디자인 요소와 구분한다.')),
        (focus, '속성', f'{label}의 '+('짜임·표면 질감' if focus=='QT1' else '부위·마감')+'을 직접 설명하거나 평가한 구절이 있는가?', details,
         '상품명만 쓴 사례와 구조를 직접 묘사한 문장을 구분한다. 글쓴이가 그 특징을 평가했는지 따로 확인한다.'),
        ('A3', '속성', '다른 상품의 후속 글에서도 같은 특징과 평가 이유가 반복되는가?',
         details + ['좋','예쁘','마음','매력','밋밋','불편','아쉽'],
         '시점과 작성자가 다른 글을 대조한다. 같은 상품명·스타일명의 반복은 평가 이유의 반복을 입증하지 않는다.'),
        ('Q11', '속성', '어떤 반례나 자료 공백이 남고, 무엇이 확인되면 판단이 바뀌는가?', [],
         '앞 단계의 검증된 구절과 반대 근거를 함께 확인한다. 현재 가능한 결론과 이를 뒤집을 구체적인 관측을 구분한다.'),
    ]
    return {key:dict(title=title, stage=stage, position=n, terms=terms, purpose=purpose)
            for n,(key,stage,title,terms,purpose) in enumerate(rows, 1)}

def profile(snapshot):
    entry = snapshot['input']
    main = snapshot['candidates'][0]
    target = main.get('raw_target') or {}
    ident = (entry.get('attributeId') or entry.get('center') or main.get('feature_id')
             or target.get('registeredConceptId') or target.get('expression'))
    if ident not in VOCAB:
        name = normalized(str(ident or main['label']).removeprefix('expression:'))
        matches = [k for k, v in VOCAB.items() if name in
                   {normalized(s) for s in (v['label'], *v.get('aliases', []))}]
        ident = matches[0] if len(matches) == 1 else None
    entry = VOCAB.get(ident, {})
    if entry.get('axis') not in ('detail', 'textile'):
        return None
    return ident, entry


def freeze(snapshot):
    if snapshot['input']['kind'] == 'candidate':
        return snapshot  # This entry has a separately registered claim and questionnaire.
    feature = profile(snapshot)
    if not feature:
        return snapshot
    ident, entry = feature
    label = '링거티' if ident == 'tops.detail.ringer' else entry['label']
    if entry['axis'] == 'textile':
        focus = 'QT1'
        detail_terms = ['짜임', '조직', '텍스처', '질감', '요철', '입체', '표면']
    else:
        focus = 'QD1'
        detail_terms = (['목', '넥', '소매', '배색', '마감', '테두리', '트리밍'] if ident == 'tops.detail.ringer'
                        else ['부분', '디테일', '마감', '장식', '포인트'])
    questions = questionnaire(label, focus, detail_terms)
    forms = sorted({normalized(s) for s in [entry['label'], *entry.get('aliases', [])]}, key=len, reverse=True)
    docs = {d['id']: d for d in snapshot['corpus']['documents']}
    # Only target-linked passages can enter a question. Never inherit a parent
    # reaction or admit all sentences from a multi-garment document.
    evidence = {}
    sentences = {}
    anchors = [*snapshot['evidence_pool'], *snapshot.get('interest_evidence', [])]
    # Issue/graph snapshots store representative quotes. Search the full frozen
    # originals as well, so a rare counterexample can reach the next question.
    kind = snapshot['input']['kind']
    if kind in ('issue','relation','interest'):
        candidates = {c['item_id']:c for c in snapshot['candidates'] if c['feature_id'] == ident}
        for doc in docs.values():
            for a,b in sentence_spans(doc['body']):
                sentence = doc['body'][a:b]
                if not any(f in normalized(sentence) for f in forms):
                    continue
                if candidates:
                    targets = {h['item_id'] for h in tagged_spans(sentence) if h['feature_id'] == ident}
                    linked = [candidates[item] for item in sorted(targets) if item in candidates]
                else:
                    _, details = garment_terms(sentence, relaxed=True)
                    linked = snapshot['candidates'][:1] if any(ids == {ident} for ids, *_ in details) else []
                for c in linked:
                    anchors.append(dict(kind='excerpt', document_id=doc['id'], candidate_id=c['id'],
                                        start=a,end=b,quote=sentence,item_id=c['item_id']))
    for e in anchors:
        doc = docs.get(e.get('document_id'))
        if not doc or e.get('kind') != 'excerpt' or not e.get('candidate_id'):
            continue
        if e.get('feature_id') and e['feature_id'] != ident:
            continue
        quote = e['quote']
        if not any(f in normalized(quote) for f in forms) or doc['body'][e['start']:e['end']] != quote:
            continue
        if doc['id'] not in sentences:
            sentences[doc['id']] = list(sentence_spans(doc['body']))
        for a,b in sentences[doc['id']]:
            if b <= e['start'] or a >= e['end']:
                continue
            a,b = max(a,e['start']-180), min(b,e['end']+180)
            passage = doc['body'][a:b]
            if not any(f in normalized(passage) for f in forms):
                continue
            key = doc['id'], a, b, e['candidate_id']
            evidence.setdefault(key, dict(id='feature-span-'+digest(key)[:24], kind='excerpt', document_id=doc['id'],
                day=doc['day'], source=doc['source'], period=doc['period'], provenance=doc['provenance'],
                candidate_id=e['candidate_id'], quote=passage, start=a, end=b, relation_ids=e.get('relation_ids', []),
                root_id=doc['root_id'], item_id=e.get('item_id')))
    # A sponsorship disclosure may be in a different sentence. Keep that
    # passage at document scope, without assigning the disclosure to a garment.
    linked_docs = {e['document_id'] for e in evidence.values()}
    for did in sorted(linked_docs):
        doc = docs[did]
        for a,b in sentences[did]:
            passage = doc['body'][a:b]
            routes = [q for q in ('C2','C3','C4','I3') if any(t in passage for t in questions[q]['terms'])]
            if not routes or any(f in normalized(passage) for f in forms):
                continue
            key = did, a, b, 'context'
            evidence[key] = dict(id='feature-span-'+digest(key)[:24], kind='excerpt', document_id=did,
                day=doc['day'], source=doc['source'], period=doc['period'], provenance=doc['provenance'],
                candidate_id=None, quote=passage, start=a, end=b, relation_ids=[], root_id=doc['root_id'],
                item_id=None, context_questions=routes)
    snapshot['feature_search'] = dict(feature_id=ident, label=label, focus=focus,
        version=VERSION,
        questions=questions,
        evidence=sorted(evidence.values(), key=lambda e:(e['day'], e['document_id'], e['start'], e['id'])))
    snapshot.pop('snapshot_sha256', None)
    snapshot['snapshot_sha256'] = digest(snapshot)
    return snapshot


def search(snapshot, question, expanded=False):
    index = snapshot['feature_search']
    query = index['questions'][question]
    terms = query['terms']
    scored = []
    for e in index['evidence']:
        if e.get('context_questions') and question not in e['context_questions']:
            continue
        score = sum(term in e['quote'] for term in terms)
        if question == 'Q11':
            score = sum(term in e['quote'] for term in ('다만','반면','불편','아쉽','아니','하지만','부담'))
        if score or not terms:
            scored.append((score, e))
    scored.sort(key=lambda pair:(pair[1]['period'] != 'current', -pair[0], pair[1]['id']))
    hits = []
    seen = set()
    for _, e in scored:
        if e['document_id'] not in seen:
            seen.add(e['document_id'])
            hits.append(e)
    limit = 8 if expanded else 3
    selected = hits[:limit]
    if question in ('I4','A3'):
        items = set()
        diverse = []
        for e in hits:
            if e['period']=='current' and e.get('item_id') not in items:
                diverse.append(e)
                items.add(e.get('item_id'))
        selected = (diverse + [e for e in hits if e not in diverse])[:limit]
    # A document-level clue travels with the target passage that led us to
    # this original. It remains unassigned even when both passages are shown.
    attached = []
    for e in selected:
        if e.get('context_questions'):
            anchor = next((a for a in index['evidence'] if a['document_id']==e['document_id']
                           and not a.get('context_questions')), None)
            if anchor:
                attached.append(anchor)
        attached.append(e)
    selected = attached
    return dict(question_id=question, title=query['title'], target=index['label'], terms=terms,
                **{k:query[k] for k in ('stage','position','purpose') if k in query},
                documents=len(hits), periods=dict(Counter(e['period'] for e in hits)),
                evidence_ids=[e['id'] for e in selected]), selected


def recorded_answer(snapshot, question):
    """Use the frozen ledger for dates and counts. Excerpts cannot prove coverage."""
    from .snapshot import target_counts
    if question not in ('C1','I2'):
        return None
    windows = snapshot['periods']
    w = windows['current']
    refs, metrics = ['ledger'], []
    if question == 'C1':
        message = f"선택 기간은 {w['start']}부터 {w['end']}까지입니다."
        last = snapshot.get('source_manifest', {}).get('last_collected_at')
        if last:
            message += ' 저장 원장의 마지막 수집 시각은 ' + last + '입니다.'
        note = '게시일 기준 회고 표본이므로 당시 확보한 자료의 범위를 확정할 수 없습니다.' if last else '게시일과 수집 시각은 개별 원장 범위에서만 해석합니다.'
    else:
        pieces = []
        for period, name in [('previous','직전 기간'),('current','선택 기간')]:
            count = target_counts(windows[period])['documents']
            fid = 'f-'+period+'-target-documents'
            refs.append(fid)
            metrics.append(dict(fact_id=fid, value=count))
            pieces.append(f'{name}에 해당한 고유 문서 {count}건')
        message = ', '.join(pieces)+'입니다.'
        note = ('같은 수집 범위에서 대상 언급을 비교합니다.' if snapshot['issue']['change']['comparable']
                else '수집 범위의 비교 가능성이 확인되지 않아 관심 증가·감소 판정은 보류합니다.')
    claim = dict(id=question+'-ledger', kind='fact', text=message, period='all', evidence_ids=refs,
        candidate_ids=[c['id'] for c in snapshot['candidates']], relation_ids=[], citations=[], metrics=metrics)
    return dict(question_id=question,status='bounded',claims=[claim],counterevidence=[],limitations=[note],unresolved=[])
