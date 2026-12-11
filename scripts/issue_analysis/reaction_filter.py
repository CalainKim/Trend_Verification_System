"""Freeze a target's stored reaction selection before one-pass inference.

The counting rule matches tag_study.reaction_profile: once per document and
reaction; mention only when there is no stronger class in the same document.
Review and incomplete readings stay visible but never enter the three-way ratio.
The original panel and its readings are retained, without relabelling.
"""
from collections import Counter, defaultdict

from . import stored_context

KINDS = ('positive', 'negative', 'mention')
VERSION = 'stored-reaction-filter-v1'
NOTE = '원문별 같은 반응은 1건으로 셉니다. 한 원문에 긍정과 부정이 함께 있으면 각각 1건이며, 평가가 있으면 언급으로 중복 집계하지 않습니다. 검토 필요는 비율에서 제외합니다.'


def attach(snapshot, selection='all'):
    if selection not in ('all', *KINDS):
        raise ValueError('긍정, 부정, 언급 또는 전체 반응을 선택하세요.')
    target = snapshot['candidates'][0]
    docs = {d['id']: d for d in snapshot['documents']}
    grouped = defaultdict(list)
    for e in snapshot['evidence_pool']:
        if (e['item_id'], e['feature_id']) == (target['item_id'], target['feature_id']):
            grouped[e['document_id']].append(e)
    eligible, pending = [], []
    for did, hits in grouped.items():
        if docs[did]['reading']['status'] != 'complete':
            pending.extend(hits)
            continue
        kinds = {e['sentiment'] if e['reading_status'] == 'clear' else 'review' for e in hits} - {'mention'} or {'mention'}
        pending.extend(e for e in hits if e['reading_status'] != 'clear' or e['sentiment'] == 'review')
        eligible.extend(e for e in hits if e['reading_status'] == 'clear' and e['sentiment'] in KINDS and e['sentiment'] in kinds)
    selected = [e for e in eligible if selection == 'all' or e['sentiment'] == selection]

    def profile(rows):
        counts = Counter(dict.fromkeys(KINDS, 0))
        counts.update(kind for did, kind in {(e['document_id'], e['sentiment']) for e in rows})
        total = sum(counts.values())
        return dict(counts=dict(counts), total=total, documents=len({e['document_id'] for e in rows}),
                    ratios={k: counts[k] / total if total else None for k in KINDS})

    selected_docs = {e['document_id'] for e in selected}
    scope = dict(snapshot, documents=[d for d in docs.values() if d['id'] in selected_docs])
    # Context cues must come from the same filtered originals, not other clothes.
    review = dict(snapshot['context_review'], issues=stored_context.issues(scope))
    snapshot['reaction_filter'] = dict(version=VERSION, selection=selection, kinds=list(KINDS),
        target=dict(item_id=target['item_id'], feature_id=target['feature_id']),
        evidence_ids=[e['id'] for e in selected], document_ids=sorted(selected_docs),
        profile=profile(eligible), selected_profile=profile(selected),
        periods=[dict(period=p, **snapshot['periods'][p], **profile([e for e in eligible if e['period'] == p])) for p in ('previous', 'current')],
        counts=dict(panel_documents=len(docs), target_documents=len(grouped), target_excerpts=sum(map(len, grouped.values())),
                    selected_documents=len(selected_docs), selected_excerpts=len(selected),
                    pending_documents=len({e['document_id'] for e in pending}), pending_excerpts=len(pending),
                    suppressed_mentions=sum(map(len, grouped.values()))-len(eligible)-len(pending),
                    other_target_documents=len(docs)-len(grouped),
                    unprocessed_documents=sum(d['reading']['status'] != 'complete' for d in docs.values())),
        reading_versions=sorted({d['reading']['version'] for d in docs.values() if d['id'] in selected_docs}),
        context_review=review, note=NOTE)
    return snapshot


def entries(snapshot):
    ids = set(snapshot['reaction_filter']['evidence_ids'])
    return [dict(e) for e in snapshot['evidence_pool'] if e['id'] in ids]


def scope(snapshot):
    from .snapshot import graph
    return dict(snapshot, context_review=snapshot['reaction_filter']['context_review'],
                ontology=graph([dict(c) for c in snapshot['candidates']]))
