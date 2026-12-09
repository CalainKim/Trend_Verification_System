"""Same-sentence literal co-mentions over the two windows of a frozen interest board."""
from bisect import bisect_left
from collections import defaultdict
from urllib.parse import quote

from discovery.store import digest
from issue_analysis.questions import QUESTIONS
from .interest_detail import change, documents, metric, number
from .interest_evidence import Passage, render_passage, representative_order
from .interest_mentions import literal_index
from .interest_feature import feature_evidence, feature_page


def catalog_links(index, node):
    entries = []
    for ident in node.get('dictionaryIds', ()):
        entry = index.catalog.get(ident)
        if entry:
            entries.append(dict(id=ident, label=entry['label'], groupLabel='·'.join(entry.get('groups', ())),
                                url='/app/signals/#catalog/' + quote(ident, safe='')))
    return entries


def separate_pair(center_spans, target_spans):
    """Choose two nonoverlapping literal occurrences, including a later repeat if needed."""
    targets = sorted(target_spans)
    earliest_end = min(targets, key=lambda span: (span[1], span[0]))
    for center in sorted(center_spans):
        if earliest_end[1] <= center[0]:
            return center, earliest_end
        right = bisect_left(targets, (center[1], -1))
        if right < len(targets):
            return center, targets[right]
    return None


def find_hits(graph, index, center):
    mentions = {'current': {}, 'previous': {}}
    neighbors = defaultdict(dict)
    for key in sorted(index.by_node.get(center, ())):
        sentence = index.sentences[key]
        document = sentence['documentId']
        period = graph.docs[document]['period']
        if period not in mentions:
            continue
        terms = sentence['mentions']
        center_spans = terms[center]
        mentions[period].setdefault(document, (key, min(center_spans), None))
        if period == 'previous':
            continue
        for neighbor, target_spans in terms.items():
            if neighbor == center or not index.nodes[neighbor].get('dictionary'):
                continue
            if document in neighbors.get(neighbor, {}):
                continue
            spans = separate_pair(center_spans, target_spans)
            if spans:
                neighbors[neighbor][document] = (key, *spans)
    return mentions, neighbors


def evidence_page(graph, index, hits, center, neighbor, offset, limit):
    context = index.nodes[center]['label']
    if neighbor:
        context += ' · ' + index.nodes[neighbor]['label']
    passages = []
    for document, (key, _, _) in hits.items():
        sentence = index.sentences[key]
        passages.append(Passage(document, sentence['start'], sentence['end'], context,
                                '같은 문장에 등장' if neighbor else '언급'))
    ordered = representative_order(graph, passages)
    end = min(offset + limit, len(ordered))
    evidence = []
    for p in ordered[offset:end]:
        data = render_passage(graph, p)
        _, center_span, neighbor_span = hits[p.document]
        highlights = []
        for role, node_id, span in (('center', center, center_span), ('target', neighbor, neighbor_span)):
            if span:
                start, stop = span
                highlights.append(dict(role=role, id=node_id, label=index.nodes[node_id]['label'],
                                       start=start, end=stop, text=data['text'][start:stop]))
        data['highlights'] = sorted(highlights, key=lambda h: h['start'])
        evidence.append(data)
    return dict(evidence=evidence, totalEvidence=len(ordered), nextOffset=end if end < len(ordered) else None)


def questions(graph, index, center, mentions, comparable, params):
    current, previous = mentions['current'], mentions['previous']
    label = index.nodes[center]['label']
    before, now = len(previous), len(current)
    comparison = (f'‘{label}’ 언급은 직전 {documents(before)}, 이번 {documents(now)}입니다.'
                  if comparable else f'‘{label}’ 언급은 이번 기간 {documents(now)}입니다. 직전 기간과의 비교는 보류합니다.')
    source_counts = graph.tally(current, 'current')
    repeat = f'원글 {source_counts["roots"]:,}개에서 언급됐고, 확인된 작성자는 {source_counts["authors"]:,}명입니다.'
    findings = [('Q06', comparison, [metric('고유 언급 문서', change(before, now))],
                 previous | current, '관측' if comparable else '보류')]
    if now >= 2:
        findings.append(('Q05', repeat, [metric('원글', f'{source_counts["roots"]:,}개'),
                                        metric('식별된 작성자', f'{source_counts["authors"]:,}명')],
                         current, '관측'))
    requested = params.get('question')
    if requested and not any(f[0] == requested for f in findings):
        raise ValueError('이 대상과 기간에서 검토한 질문이 아닙니다.')
    offset = number(params, 'offset', 0, 0, 10**8) if requested else 0
    limit = number(params, 'limit', 10, 1, 30) if requested else 3
    return [dict(id=qid, title=QUESTIONS[qid]['title'], displaySummary=summary, summary=summary,
                 status=status, metrics=metrics, reason='선택한 표현이 직접 등장한 문서를 한 번씩 집계했습니다.',
                 **evidence_page(graph, index, hits, center, None, offset, limit))
            for qid, summary, metrics, hits, status in findings if requested in (None, '', qid)]


def cooccurrence_detail(graph, board, center, params):
    index = literal_index(graph)
    ident = index.resolve(center) if center else None
    if not ident and isinstance(center, str) and center.startswith('expression:') and center[11:]:
        # A free expression is a permitted center; it never becomes a dictionary neighbor.
        index = literal_index(graph, extra_centers=((center, center[11:]),))
        ident = index.resolve(center)
    if not ident:
        raise ValueError('선택 기간에 이 표현을 언급한 문서가 없습니다.')
    node = index.nodes[ident]
    mentions, neighbors = find_hits(graph, index, ident)
    current = mentions['current']
    if not current:
        raise ValueError('선택 기간에 이 표현을 언급한 문서가 없습니다.')
    envelope = dict(id=ident, label=node['label'], type=node['type'], typeLabel=node['typeLabel'],
                    view='cooccurrence', catalogTargets=catalog_links(index, node),
                    scope=board.get('coverage', {}), asOf=board.get('asOf'),
                    windows=board.get('windows', graph.periods), dataset=board.get('dataset'),
                    version=board.get('version', graph.version), current=graph.tally(current, 'current'),
                    previous=graph.tally(mentions['previous'], 'previous'),
                    semanticAnalysisAvailable=bool(graph.select(graph.node_docs.get(ident, ()), 'current')))
    lexical = next((row.get('termReview') for row in board.get('termCandidates', ()) if row['id'] == ident), None)
    if lexical:
        envelope['termReview'] = lexical
    if not node['dictionary']:
        envelope['mentionOnly'] = not any(
            c['status'] == 'supported' and c['state'] == 'asserted' and ident in (c['source'], c['target'])
            and c['start'] <= span[0] and span[1] <= c['end']
            for key in index.by_node.get(ident, ()) if key[0] in current
            for span in index.sentences[key]['mentions'][ident]
            for cid in graph.document_claims.get(key[0], ()) for c in (graph.claims[cid],))
    rows = []
    for other, hits in neighbors.items():
        target = index.nodes[other]
        links = catalog_links(index, target)
        if not links:
            continue
        edge = 'co-' + digest(['same_sentence', *sorted((ident, other))])[:24]
        rows.append(dict(id=other, label=target['label'], type=target['type'], typeLabel=target['typeLabel'],
                         edgeId=edge, relationType='co_mention', relation='같은 문장에 등장',
                         sourceId=ident, sourceLabel=node['label'], targetId=other, targetLabel=target['label'],
                         documents=len(hits), catalogTargets=links))
    rows.sort(key=lambda r: (-r['documents'], r['label'], r['id']))
    envelope.update(relationCount=len(rows), relationTotal=len(rows))
    def paged(row, offset=0, limit=3):
        analysis = feature_evidence(graph, index, ident, row['id'])
        subset = params.get('evidenceGroup', 'all')
        if subset == 'all':
            page = evidence_page(graph, index, neighbors[row['id']], ident, row['id'], offset, limit)
        elif analysis and subset in analysis[1] and params.get('edgeId'):
            page = feature_page(graph, analysis[1][subset], ident, offset, limit)
        else:
            raise ValueError('이 연결에서 조회할 수 없는 근거 유형입니다.')
        return dict(row, featureAnalysis=analysis[0] if analysis else None, **page)

    if params.get('edgeId'):
        if params.get('question'):
            raise ValueError('동시 언급과 질문의 근거는 각각 선택하세요.')
        row = next((r for r in rows if r['edgeId'] == params['edgeId']), None)
        if not row:
            raise ValueError('선택한 대상과 기간에 이 동시 언급을 확인할 근거가 없습니다.')
        offset = number(params, 'offset', 0, 0, 10**8)
        limit = number(params, 'limit', 10, 1, 30)
        return dict(envelope, selectedEdge=paged(row, offset, limit))
    start = number(params, 'relationOffset', 0, 0, 10**8)
    limit = number(params, 'relationLimit', 3, 1, 100)
    comparable = bool(envelope['scope'].get('comparable', graph.scope.get('comparable')))
    findings = questions(graph, index, ident, mentions, comparable, params)
    return dict(envelope, relations=[paged(r) for r in rows[start:start+limit]],
                contextItems=[], questions=findings, summary=f'같은 문장에 등장한 사전 항목 {len(rows):,}개',
                method='같은 문장에 각 표현이 따로 등장한 고유 문서 수')
