"""Scoped answers and original evidence for one interest candidate. Read-only."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
import re

from issue_analysis.questions import QUESTIONS
from .interest_catalog import catalog_targets, live_catalog
from .interest_evidence import (Passage, claim_passage, mention_passage, render_passage,
                                representative_order, root_key)
from .reader import CLAUSES, lexicons, tokens


def metric(label, value):
    return dict(label=label, value=str(value))


def documents(n):
    return f'{n:,}건'


def change(previous, current):
    return f'{previous:,}건 → {current:,}건'


def fraction(n, denominator):
    return f'{n:,}/{denominator:,}건 ({100*n/denominator:.1f}%)' if denominator else '비교 문서 미확보'


def number(params, name, default, low, high):
    try:
        value = int(params.get(name, default))
    except (ValueError, TypeError):
        raise ValueError('근거 조회 범위를 확인하세요.') from None
    if not low <= value <= high:
        raise ValueError('근거 조회 범위를 확인하세요.')
    return value


def selected_documents(graph, center):
    return set().union(*(graph.select(graph.node_docs.get(center, ()), p)
                         for p in ('previous', 'current')))


@dataclass
class Finding:
    id: str
    title: str
    summary: str
    reason: str
    metrics: list
    passages: list = field(default_factory=list)
    status: str = '관측'
    display_summary: str = ''

    def serialize(self, graph, offset, limit):
        ordered = representative_order(graph, self.passages)
        end = min(offset + limit, len(ordered))
        return dict(id=self.id, title=self.title, summary=self.summary, displaySummary=self.display_summary or self.summary, reason=self.reason,
                    status=self.status, metrics=self.metrics, evidence=[
                        render_passage(graph, entry) for entry in ordered[offset:end]],
                    totalEvidence=len(ordered), nextOffset=end if end < len(ordered) else None)


def direct_claims(graph, center, ids):
    for document in sorted(ids):
        for claim_id in graph.document_claims.get(document, ()):
            claim = graph.claims[claim_id]
            if center in (claim['source'], claim['target']):
                yield claim


def mention_evidence(graph, center, ids):
    return [mention_passage(graph, center, i) for i in sorted(ids)]


def supported_edge_claims(graph, edge_id, current):
    for cid in graph.edge_claims[edge_id]:
        claim = graph.claims[cid]
        if claim['documentId'] in current and claim['state'] == 'asserted' and claim['status'] == 'supported':
            yield claim


def edge_page(graph, catalog, row, current, offset=0, limit=3):
    claims = list(supported_edge_claims(graph, row['edgeId'], current))
    by_document = {}
    for claim in sorted(claims, key=lambda c: (c['start'], c['end'], c['id'])):
        by_document.setdefault(claim['documentId'], claim)
    passages = representative_order(graph, (claim_passage(graph, c) for c in by_document.values()))
    end = min(offset + limit, len(passages))
    return dict(row, catalogTargets=catalog_targets(graph, catalog, row['id'], claims),
                evidence=[render_passage(graph, p) for p in passages[offset:end]],
                totalEvidence=len(passages), nextOffset=end if end < len(passages) else None)


def relation_list(graph, center, current):
    rows = []
    context_items = []
    for edge_id in sorted(graph.adjacent.get(center, ())):
        edge = graph.edges[edge_id]
        if edge['status'] != 'supported':
            continue
        neighbor_id = edge['target'] if edge['source'] == center else edge['source']
        count = len({c['documentId'] for c in supported_edge_claims(graph, edge_id, current)})
        if not count:
            continue
        node = graph.nodes[neighbor_id]
        row = dict(id=neighbor_id, label=node['label'], type=node['type'],
                   sourceId=edge['source'], targetId=edge['target'], relationType=edge['type'],
                   sourceLabel=graph.nodes[edge['source']]['label'], targetLabel=graph.nodes[edge['target']]['label'],
                   relation=edge['label'], context=edge['context']['itemLabel'],
                   itemId=edge['context']['itemId'], edgeId=edge_id, documents=count, status='supported')
        if node['type'] == 'item' and graph.nodes[center]['type'] != 'item':
            context_items.append(row)
        else:
            rows.append(row)
    sort_key = lambda row: (-row['documents'], row['label'], row['context'], row['edgeId'])
    return sorted(rows, key=sort_key), sorted(context_items, key=sort_key)


def particle(word, consonant, vowel):
    last = ord(word[-1]) - ord('가')
    return consonant if 0 <= last < 11172 and last % 28 else vowel


def relation_summary(edge):
    source, target, item = edge['sourceLabel'], edge['targetLabel'], edge['context']
    kind = edge['relationType']
    subject = source + particle(source, '이', '가')
    obj = '‘' + target + '’' + particle(target, '을', '를')
    if kind == 'wears':
        predicate = f'{subject} {target}{particle(target,"을","를")} 입었다는'
    elif kind in ('person_feature', 'person_brand', 'related'):
        garment = f'{subject} 입은 {item}'
        if kind == 'related':
            predicate = f'{garment}의 명칭으로 {obj} 쓴'
        else:
            role = '브랜드로' if kind == 'person_brand' else '특징으로'
            predicate = f'{garment}의 {role} {obj} 언급한'
    else:
        role = {'has_feature': '특징으로', 'has_brand': '브랜드로', 'named': '명칭으로'}[kind]
        predicate = f'{source}의 {role} {obj} 언급한'
    return f'{predicate} 문서가 {documents(edge["documents"])}입니다.'


def profile(graph, center, ids, current, previous, comparable):
    label = graph.nodes[center]['label']
    t = graph.tally(current, 'current')
    reason = '선택한 기간의 근거 문서와 비교 기간의 분모를 확인했습니다.'
    measures = [metric('고유 언급 문서', change(len(previous), len(current))),
                metric('현재 수집 문서 중 언급', fraction(len(current), t['denominatorDocuments']))]
    if not comparable:
        summary = f'{label} 언급을 {documents(len(current))} 확인했습니다. 수집 범위가 달라 증가 판단을 보류합니다.'
    elif not previous:
        summary = f'{label} 언급을 이번 기간에 {documents(len(current))} 관측했습니다. 직전 같은 기간에는 0건이었습니다.'
    else:
        summary = f'{label} 언급 문서는 {change(len(previous), len(current))}입니다.'
    concise = (f'‘{label}’ 언급은 직전 {documents(len(previous))}, 이번 {documents(len(current))}입니다.'
               if comparable else f'‘{label}’ 언급은 이번 기간 {documents(len(current))}입니다. 직전 기간과의 비교는 보류합니다.')
    return Finding('Q06', QUESTIONS['Q06']['title'], summary, reason, measures,
                   mention_evidence(graph, center, ids), '관측' if comparable else '보류', concise)


def root_finding(graph, center, current):
    counts = Counter(root_key(graph.docs[i]) for i in current)
    top, maximum = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[0]
    t = graph.tally(current, 'current')
    summary = f'언급 {documents(len(current))}이 원글 {len(counts):,}개에서 나왔습니다. 가장 많이 모인 원글에는 {documents(maximum)}이 있습니다.'
    measures = [metric('식별된 작성자', f'{t["authors"]:,}명'),
                metric('작성자 미상 문서', documents(t['unknownAuthors'])),
                metric('최대 원글 비중', fraction(maximum, len(current)))]
    result = Finding('Q05', QUESTIONS['Q05']['title'], summary,
                     '여러 문서에 같은 대상이 등장해 원글과 작성자의 반복 범위를 확인했습니다.',
                     measures, mention_evidence(graph, center, current),
                     display_summary=f'원글 {len(counts):,}개에서 언급됐고, 확인된 작성자는 {t["authors"]:,}명입니다.')
    return result, top, maximum


def residual_shares(graph, omitted, previous, current):
    """Apply the board's equal source weights without silently dropping empty panels."""
    populations = {}
    numerators = {}
    sources = set()
    for period, ids in (('previous', previous), ('current', current)):
        docs = [graph.docs[i] for i in graph.windows[period]]
        sources.update(d['source'] for d in docs)
        populations[period] = Counter(d['source'] for d in docs if root_key(d) not in omitted)
        numerators[period] = Counter(graph.docs[i]['source'] for i in ids)
    totals = [sum(populations[p].values()) for p in ('previous','current')]
    if not sources or any(not populations[p][s] for p in populations for s in sources):
        return totals, None
    return totals, [sum(numerators[p][s] / populations[p][s] for s in sources) / len(sources)
                    for p in ('previous','current')]


def focus_finding(graph, center, current, previous, claims, top, maximum, comparable):
    # A person and the same garment category across posts may denote different looks.
    # Name the exact exclusion and drop each matching thread as a unit, in both periods.
    actors = defaultdict(set)
    for c in claims:
        if (c['status'] == 'supported' and c['state'] == 'asserted'
                and c['target'] == center and graph.nodes[c['source']]['type'] == 'person'):
            actors[(c['source'], c['context']['itemLabel'])].add(c['documentId'])
    active = [key for key, values in actors.items() if values & current]
    if active:
        actor, item = best = min(active, key=lambda key: (-len(current & actors[key]), key))
        omit = {root_key(graph.docs[i]) for i in actors[best]}
        focus = f'{graph.nodes[actor]["label"]}의 {item} 착용 서술이 있는 원글'
    elif maximum > 1:
        omit = {top}
        focus = '언급이 가장 많이 모인 원글'
    else:
        return None, set()
    kept_previous = {i for i in previous if root_key(graph.docs[i]) not in omit}
    kept_current = {i for i in current if root_key(graph.docs[i]) not in omit}
    pops, shares = residual_shares(graph, omit, kept_previous, kept_current)
    valid = comparable and shares is not None
    counts = change(len(kept_previous), len(kept_current))
    if valid:
        summary = f'{focus} 및 그 답글을 빼면 대상 언급은 {counts}입니다.'
    else:
        summary = f'{focus} 및 그 답글을 제외하고 현재 {documents(len(kept_current))}을 확인했습니다. 제외 후 기간 비교 근거가 부족합니다.'
    measures = [metric('제외 전', change(len(previous), len(current))), metric('제외 후', counts),
                metric('제외 후 직전 문서 비중', fraction(len(kept_previous), pops[0])),
                metric('제외 후 현재 문서 비중', fraction(len(kept_current), pops[1]))]
    if valid:
        measures.append(metric('같은 출처 비중으로 비교', f'{shares[0]:.1%} → {shares[1]:.1%}'))
    passages = []
    for document in sorted(previous | current):
        passage = mention_passage(graph, center, document)
        if passage:
            excluded = root_key(graph.docs[document]) in omit
            label = '제외한 원글과 답글' if excluded else '제외 후 남은 문서'
            passages.append(replace(passage, category=label, context=label + ' / ' + passage.context))
    reason = (f'{focus} 밖에서도 같은 대상이 언급되는지 확인했습니다.' if active else
              f'원글별 반복을 확인하니 한 원글에 {documents(maximum)}이 모였습니다. 그 대화 밖에서도 언급되는지 확인했습니다.')
    finding = Finding('Q07', '주요 원글과 그 답글을 제외하면 어떻게 되나요?', summary, reason,
                      measures, passages,
                      '관측' if valid else '보류',
                      f'{focus}과 답글을 빼면 직전 {documents(len(kept_previous))}, 이번 {documents(len(kept_current))}입니다.'
                      if valid else f'{focus}과 답글을 빼면 이번 기간에 {documents(len(kept_current))}이 남습니다. 직전 기간과의 비교는 보류합니다.')
    return finding, omit


def common_finding(graph, center, claims, omitted, comparable):
    # Only the specific garment's supported feature assignment establishes a context.
    garment_claims = [c for c in claims if c['target'] == center and
                      c['type'] in ('has_feature', 'has_brand', 'named') and
                      c['status'] == 'supported' and c['state'] == 'asserted']
    by_item = defaultdict(lambda: defaultdict(set))
    by_product = defaultdict(lambda: defaultdict(set))
    for c in garment_claims:
        doc = graph.docs[c['documentId']]
        if root_key(doc) not in omitted:
            by_item[c['context']['itemLabel']][doc['period']].add(c['documentId'])
            if doc.get('product_id') and doc.get('record_type') == 'review':
                ident = str(doc['product_id'])
                product = next((p for p in doc.get('identified_products', ()) if
                                str(p.get('id')) == ident and p.get('basis') == 'review_api_goodsNo'), None)
                if product:
                    _, _, forms, pattern = lexicons()
                    garments = list(tokens(doc['text'], forms, pattern, True))
                    if len(garments) == 1 and c['context']['itemId'] in garments[0][0]:
                        key = doc['source'], ident
                        by_product[key][doc['period']].add(c['documentId'])
    active = sorted(k for k, windows in by_item.items() if windows['current'])
    product_keys = sorted(k for k, windows in by_product.items() if windows['current'])
    if len(active) < 2 and len(product_keys) < 2:
        return None
    active.sort(key=lambda k: (-len(by_item[k]['current']), k))
    current = set().union(*(by_item[k]['current'] for k in active))
    previous = set().union(*(v['previous'] for v in by_item.values()))
    _, shares = residual_shares(graph, omitted, previous, current)
    valid = comparable and shares is not None
    scope = '해당 원글 제외 후' if omitted else '선택한 기간'
    if len(active) >= 2:
        names = ', '.join(active[:3])
        summary = f'{scope} {len(active)}개 품목({names})에서 같은 대상을 직접 확인했습니다.'
    else:
        summary = f'{scope} 서로 다른 상품 {len(product_keys)}개의 구매 후기에서 같은 대상을 직접 확인했습니다.'
    label = graph.nodes[center]['label']
    if len(active) >= 2:
        listed = '·'.join(active[:3])
        if len(active) > 3:
            listed += ' 등'
        concise = f'{scope} {listed} {len(active)}개 품목에서 ‘{label}’ 표현을 확인했습니다.'
    else:
        concise = f'{scope} {active[0]} 상품 {len(product_keys)}개의 구매 후기에서 ‘{label}’ 표현을 확인했습니다.'
    if valid:
        summary += f' 같은 출처 비중을 적용한 직접 언급 비중은 {shares[0]:.1%}에서 {shares[1]:.1%}로 바뀌었습니다.'
    else:
        summary += ' 비교 가능한 자료가 부족해 증가 판단은 보류합니다.'
    metrics = [metric('직접 연결된 고유 문서', change(len(previous), len(current)))]
    metrics.extend(metric(item, change(len(by_item[item]['previous']), len(by_item[item]['current'])))
                   for item in active)
    if len(product_keys) >= 2:
        metrics.append(metric('후기 상품이 확인된 수', f'{len(product_keys)}개'))
    evidence = [claim_passage(graph, c, c['context']['itemLabel']) for c in garment_claims
                if root_key(graph.docs[c['documentId']]) not in omitted]
    return Finding('Q09', '다른 품목에서도 같은 대상이 확인되나요?', summary,
                   '각 옷의 명칭 또는 특징에 직접 연결된 문서가 여러 품목에서 확인됐습니다.',
                   metrics, evidence, '근거 확인', concise)


INQUIRY = re.compile(r'어디\s*(?:거|꺼|제품|브랜드|서)|어느\s*브랜드|품번|구매처|상품명|정보\s*(?:좀|알|부탁)')


def direct_inquiries(graph, center, current):
    """Only a named, unambiguous garment in this clause is an inquiry target."""
    if graph.nodes[center]['type'] != 'item':
        return
    for did in current:
        doc = graph.docs[did]
        span = graph.mention_spans.get((center, did))
        if not span:
            continue
        clause = next((m for m in CLAUSES.finditer(doc['text']) if m.start() <= span[0] < m.end()), None)
        if not clause or not INQUIRY.search(clause.group()):
            continue
        # Reuse the item lexicon checked by the graph reader, including comparison clauses.
        _, _, item_forms, item_pattern = lexicons()
        items = list(tokens(clause.group(), item_forms, item_pattern, True))
        if len(items) == 1 and '보다' not in clause.group():
            yield Passage(did, clause.start(), clause.end(), graph.nodes[center]['label'], '문의')


def reaction_finding(graph, center, current, current_claims):
    values = defaultdict(set)
    evidence = []
    for c in current_claims:
        if c['state'] == 'question':
            category = '문의'
        elif c['status'] == 'supported' and c['sentiment'] in ('positive', 'negative'):
            category = {'positive': '호평', 'negative': '불만'}[c['sentiment']]
        else:
            continue
        values[category].add(c['documentId'])
        evidence.append(claim_passage(graph, c, category))
    for passage in direct_inquiries(graph, center, current):
        values['문의'].add(passage.document)
        evidence.append(passage)
    if not values:
        return None
    terms = ('호평', '불만', '문의')
    summary = ', '.join(f'{k} {documents(len(values[k]))}' for k in terms if values[k])
    other = current - set.union(*(values[k] for k in terms))
    metrics = [metric(k, documents(len(values[k]))) for k in terms]
    metrics.append(metric('평가나 문의 연결이 미확인인 문서', documents(len(other))))
    return Finding('Q02', QUESTIONS['Q02']['title'], f'대상과 연결된 구절의 반응은 {summary}입니다.',
                   '구절마다 대상을 확인해 문서 단위로 집계했습니다. 한 문서에 서로 다른 반응이 함께 있을 수 있습니다.',
                   metrics, evidence, '근거 확인', summary)


def caveat(graph, current_claims):
    changed = [c for c in current_claims if c['state'] in ('denied', 'retracted')]
    if not changed:
        return None
    n = len({c['documentId'] for c in changed})
    return Finding('Q08', QUESTIONS['Q08']['title'],
                   f'관계를 부인하거나 정정한 문서가 {documents(n)} 있습니다. 해당 서술은 확정 관계 집계에서 제외했습니다.',
                   '원래 착용 서술과 충돌하는 구절이 있습니다.',
                   [metric('관계 부인 또는 정정 문서', documents(n))],
                   [claim_passage(graph, c, '정정') for c in changed], '정정 확인',
                   f'문서 {documents(n)}에서 부인하거나 정정한 구절을 확정 관계 집계에서 제외했습니다.')


def analyze(graph, board, center, options=None):
    params = options or {}
    ids = selected_documents(graph, center)
    current = graph.select(ids, 'current')
    previous = graph.select(ids, 'previous')
    if center not in graph.nodes or not current:
        raise ValueError('선택 기간에 이 대상을 언급한 문서가 없습니다.')
    node = graph.nodes[center]
    envelope = dict(id=center, label=node['label'], type=node['type'], scope=board.get('coverage', {}),
                    asOf=board.get('asOf'), windows=board.get('windows', graph.periods),
                    dataset=board.get('dataset'), version=board.get('version', graph.version))
    catalog = live_catalog()
    relations, context_items = relation_list(graph, center, current)
    if params.get('edgeId'):
        if params.get('question'):
            raise ValueError('관계와 질문의 근거는 각각 선택하세요.')
        edge = next((r for r in relations + context_items if r['edgeId'] == params['edgeId']), None)
        if edge is None:
            raise ValueError('선택한 대상과 기간에 이 관계를 확인할 근거가 없습니다.')
        offset = number(params, 'offset', 0, 0, 10**8)
        limit = number(params, 'limit', 10, 1, 30)
        return dict(envelope, selectedEdge=edge_page(graph, catalog, edge, current, offset, limit))
    comparable = bool(board.get('coverage', {}).get('comparable', graph.scope.get('comparable')))
    claims = list(direct_claims(graph, center, ids))
    now_claims = [c for c in claims if c['documentId'] in current]
    comparison = profile(graph, center, ids, current, previous, comparable)
    questions = [comparison]
    supported = [c for c in now_claims if c['status'] == 'supported']
    if supported:
        links = (relations or context_items)[:3]
        main_link = links[0]
        summary = relation_summary(main_link)
        metrics = [metric('모든 확정 관계의 고유 문서',
                          documents(len({c['documentId'] for c in supported})))]
        metrics.extend(metric(f'{r["label"]} ({r["context"]})', documents(r['documents'])) for r in links)
        info = Finding('Q14', QUESTIONS['Q14']['title'],
                       summary,
                       '문장 속 같은 옷을 특정할 수 있는 연결을 확인했습니다.',
                       metrics, [claim_passage(graph, c) for c in supported], '근거 확인')
        questions.append(info)
    reaction = reaction_finding(graph, center, current, now_claims)
    if reaction:
        questions.append(reaction)
    repetition, top, maximum = root_finding(graph, center, current)
    if len(current) >= 2:
        questions.append(repetition)
    focus, omitted = focus_finding(graph, center, current, previous, claims, top, maximum, comparable)
    if focus:
        questions.append(focus)
    common = common_finding(graph, center, claims, omitted, comparable)
    correction = caveat(graph, now_claims)
    questions.extend(q for q in (common, correction) if q)
    summary = comparison.summary
    if common:
        summary += ' ' + common.summary
    elif focus:
        summary += ' ' + focus.summary
    elif not supported:
        summary += ' 이 대상과 옷을 직접 연결하는 확정 근거는 아직 없습니다.'
    if correction:
        summary += ' 관계를 정정한 문서가 있습니다.'
    question_id = params.get('question')
    if question_id:
        questions = [q for q in questions if q.id == question_id]
        if not questions:
            raise ValueError('이 대상과 기간에서 검토한 질문이 아닙니다.')
    offset = number(params, 'offset', 0, 0, 10**8) if question_id else 0
    limit = number(params, 'limit', 10, 1, 30) if question_id else 3
    relation_limit = number(params, 'relationLimit', 3, 1, 100)
    relation_offset = number(params, 'relationOffset', 0, 0, 10**8)
    return dict(envelope, summary=summary, catalogTargets=catalog_targets(graph, catalog, center, now_claims),
                questions=[q.serialize(graph, offset, limit) for q in questions],
                relations=[edge_page(graph, catalog, r, current) for r in relations[relation_offset:relation_offset+relation_limit]],
                relationCount=len(relations), contextItems=[edge_page(graph, catalog, r, current) for r in context_items],
                method='저장 문장과 집계에 따른 조건부 질문 분석')


def detail(params, dbpath=None):
    from .interest import interest_scope
    graph, board = interest_scope(params, dbpath)
    center = params.get('id') or params.get('center')
    if params.get('view') == 'cooccurrence':
        from .interest_cooccurrence import cooccurrence_detail
        return cooccurrence_detail(graph, board, center, params)
    result = analyze(graph, board, center, params)
    if isinstance(center,str) and center.startswith('expression:') and graph.nodes[center]['type']=='expression':
        # The optional semantic drilldown may open the same free expression.
        # Keep its lexical review tied to the identical collection cutoff.
        _, literal = interest_scope(dict(params,view='cooccurrence',asOf=board['asOf'],
                                        end=board['end'],version=board['version']),dbpath)
        metadata = next((r.get('termReview') for r in literal['termCandidates'] if r['id']==center),None)
        if metadata:
            result['termReview'] = metadata
    return result
