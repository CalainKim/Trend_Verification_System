"""Paginated, question-specific excerpts from a frozen interest graph."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Passage:
    document: str
    start: int
    end: int
    context: str
    category: str = ''
    garment: str = ''


def root_key(doc):
    return (doc['source'], str(doc.get('root_id') or doc.get('record_id') or doc['id']))


def mention_passage(graph, center, document):
    node = graph.nodes[center]
    doc = graph.docs[document]
    span = graph.mention_spans.get((center, document))
    if span is None:
        # A relation-derived concept can lack its own literal surface. Use its recorded
        # clause only when that particular relation supports the target.
        for claim_id in graph.document_claims[document]:
            claim = graph.claims[claim_id]
            if center in (claim['source'], claim['target']):
                return claim_passage(graph, claim)
        at = doc['text'].find(node['label'])
        if at < 0:
            return None
        span = (at, at + len(node['label']))
    return Passage(document, *span, node['label'])


def claim_passage(graph, claim, category=None):
    left = graph.nodes[claim['source']]['label']
    right = graph.nodes[claim['target']]['label']
    item = claim['context']['itemLabel']
    path = ' → '.join(dict.fromkeys((left, item, right)))
    return Passage(claim['documentId'], claim['start'], claim['end'], path,
                   category or claim['state'], claim['garmentId'])


def render_passage(graph, passage):
    doc = graph.docs[passage.document]
    body = doc['text']
    return dict(documentId=doc['id'], date=doc['day'], publishedAt=doc.get('published_at'),
                firstObservedAt=doc.get('first_observed_at'),recordType=doc.get('record_type'),
                source=doc['source'], provenance=doc.get('provenance', 'observed'),
                rootId=root_key(doc)[1], text=body, start=passage.start, end=passage.end,
                quote=body[passage.start:passage.end], context=passage.context,
                garmentId=passage.garment, category=passage.category,
                period=doc['period'], offsetUnit='unicode_codepoint')


def representative_order(graph, passages):
    """Put up to three different sources, roots, positions and periods first."""
    unique = {}
    for passage in passages:
        if passage:
            key = passage.document, passage.start, passage.end, passage.category
            unique.setdefault(key, passage)
    ordered = sorted(unique.values(), key=lambda p: (
        graph.docs[p.document]['period'] != 'current', graph.docs[p.document]['day'],
        p.document, p.start, p.end, p.category))
    head = []
    used = [set() for _ in range(5)]
    def traits(p):
        d = graph.docs[p.document]
        return (d['period'], p.category, p.context, d['source'], root_key(d))
    for _ in range(min(3, len(ordered))):
        if not head:
            first = 0
        else:
            first = max(range(len(ordered)), key=lambda i: sum(
                weight for weight, value, past in zip((3, 6, 3, 2, 2), traits(ordered[i]), used)
                if value not in past))
        entry = ordered.pop(first)
        head.append(entry)
        for seen, value in zip(used, traits(entry)):
            seen.add(value)
    return head + ordered
