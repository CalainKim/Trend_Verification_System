"""Freeze the interest board's exact document and comparison scope for reviewed runs."""
from collections import Counter, defaultdict

from discovery.store import digest
from issue_analysis.stored_context import attach
from .interest import interest_scope
from .interest_detail import analyze, root_key
from .service import relation_snapshot


def prepare_interest(body, dbpath=None):
    graph, board = interest_scope(body, dbpath)
    center = body.get('center') or body.get('id')
    if body.get('version') and body['version'] != board['version']:
        raise ValueError('자료가 변경됐습니다. 관심 급상승 목록을 다시 열어 주세요.')
    detail = analyze(graph, board, center)
    spec = {'dataset': board['dataset'], 'provenance': board['provenance']}
    snapshot = relation_snapshot(graph, spec, center, interest=True)
    selection = {key: str(board[key]) for key in ('dataset', 'days', 'end', 'asOf', 'version')}
    if body.get('source'):
        selection['source'] = body['source']
    snapshot['input'].update(kind='interest', selection=selection)
    snapshot['version'] = 'interest-analysis-v1'
    snapshot['observed_cutoff'] = board['asOf']
    snapshot['issue'].update(status='interest_review', label='관심 변화 검토', reasons=[detail['summary']])
    snapshot['scope_notes'] = [
        '목록과 같은 기간·출처·자료 구분을 고정했다. 비교 기간의 문서는 별도로 표시한다.',
        '이름 언급, 같은 옷의 착용 서술, 그 옷에 대한 반응은 각각 해당 구절로 판단한다.',
        board['coverage']['note'],
    ]
    if board['dataset']=='observed-published':
        sample=board['coverage']['sample']
        snapshot['observed_cutoff']=sample['collectedAt']
        snapshot['publication_cutoff']=board['asOf']
        snapshot['source_manifest'].update(date_basis='published',published_sample=sample)
        snapshot['scope_notes'].append(f"게시일 기준 회고 표본입니다. 수집 시각은 {sample['collectedAt']}입니다. "
                                       + sample['selectionRule'])
    snapshot['interest_questions'] = {}
    snapshot['interest_evidence'] = []
    candidate_id = snapshot['candidates'][0]['id']
    for q in detail['questions']:
        snapshot['interest_questions'][q['id']] = {
            key: q[key] for key in ('title', 'summary', 'displaySummary', 'reason', 'metrics', 'status', 'totalEvidence')
        }
        snapshot['interest_evidence'].append({
            'id': 'interest-summary-' + q['id'], 'kind': 'scoped_summary', 'question_id': q['id'],
            'candidate_id': candidate_id, 'summary': q['summary'], 'metrics': q['metrics'],
            'status': q['status'], 'scope': 'fixed_interest_window',
        })
        for passage in q['evidence']:
            document = graph.docs[passage['documentId']]
            quote = passage['quote']
            if not quote or quote not in document['text']:
                continue
            ident = 'interest-span-' + digest([q['id'], document['id'], passage['start'], quote])[:24]
            snapshot['interest_evidence'].append({
                'id': ident, 'kind': 'excerpt', 'question_id': q['id'], 'candidate_id': candidate_id,
                'document_id': document['id'], 'quote': quote, 'period': document['period'],
                'day': document['day'], 'source': document['source'], 'relation_ids': [],
                'start': passage['start'], 'end': passage['end'],
                'provenance': document['provenance'], 'root_id': passage['rootId'],
            })

    for period, window in snapshot['periods'].items():
        ids = graph.select(graph.node_docs[center], period)
        counts = Counter(root_key(graph.docs[i]) for i in ids)
        reactions = defaultdict(set)
        for i in ids:
            for cid in graph.document_claims.get(i, ()):
                claim = graph.claims[cid]
                if center in (claim['target'], claim['source']) and claim['status'] == 'supported':
                    if claim['sentiment'] in ('positive', 'negative'):
                        reactions[claim['sentiment']].add(i)
        pending = sum(graph.docs[i].get('reading', {}).get('status') != 'complete' for i in ids)
        polar = reactions['positive'] | reactions['negative']
        window['target_counts'].update(
            largestOriginShare=max(counts.values(), default=0) / len(ids) if ids else 0,
            pendingDocuments=pending,
            sentiments=dict(positive=len(reactions['positive']), negative=len(reactions['negative']),
                            mention=len(ids - polar)),
        )
        if not ids and board['coverage']['comparable']:
            window['zero_state'] = 'confirmed_zero'
        window['detector'] = window['target_counts'].copy()
    snapshot['source_manifest']['interest_version'] = board['version']
    return attach(snapshot)
