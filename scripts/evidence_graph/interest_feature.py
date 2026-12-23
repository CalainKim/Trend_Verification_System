"""Evidence for one item and feature within a literal co-mention edge."""
import re

from .interest_evidence import claim_passage, render_passage, representative_order
from .reader import direction


def attachment(body, item, feature, axis):
    """Require a noun phrase or explicit item topic, independent of proximity."""
    ia, ib = item
    fa, fb = feature
    name = re.escape(axis)
    if fb <= ia:
        return re.fullmatch(rf'\s*(?:(?:{name})?\s*(?:인|의)?\s*)', body[fb:ia]) is not None
    if ib <= fa:
        return re.fullmatch(rf'\s*(?:의|은|는|이|가|도)?\s*(?:{name}(?:은|는|이|가)?\s*)?', body[ib:fa]) is not None
    return False


def feature_evidence(graph, index, center, neighbor):
    nodes = [index.nodes[center], index.nodes[neighbor]]
    if not all(n.get('dictionary') for n in nodes) or sum(n['type']=='item' for n in nodes) != 1:
        return None
    item, feature = sorted(nodes, key=lambda n: n['type'] != 'item')
    axis = index.catalog[feature['dictionaryIds'][0]]['axis']
    buckets = {name: {} for name in ('confirmed', 'positive', 'negative')}
    keys = index.by_node[item['id']] & index.by_node[feature['id']]
    for key in sorted(keys):
        doc, _ = key
        if graph.docs[doc]['period'] != 'current':
            continue
        sentence = index.sentences[key]
        body = graph.docs[doc]['text']
        for cid in graph.document_claims.get(doc, ()):
            claim = graph.claims[cid]
            if (claim['type'] != 'has_feature' or claim['status'] != 'supported' or claim['state'] != 'asserted'
                    or index.resolve(claim['source']) != item['id'] or index.resolve(claim['target']) != feature['id']):
                continue
            i, f = claim['itemSpan'], claim['featureSpan']
            # Match the two actual occurrences in this clause, including longer dictionary aliases.
            def surface(node, span):
                return next((s for s in sentence['mentions'][node['id']]
                             if s[0] < span[1] and span[0] < s[1]), None)
            i_hit, f_hit = surface(item, i), surface(feature, f)
            if not i_hit or not f_hit or min(i_hit[1], f_hit[1]) > max(i_hit[0], f_hit[0]):
                continue
            if not attachment(body, i, f, axis):
                continue
            opinion = claim['sentiment']
            if f[1] <= i[0]:
                # "크롭 재킷이 좋다" evaluates the garment. "크롭 재킷의 기장이 좋다" names the feature.
                tail = body[i[1]:claim['end']]
                explicit = re.match(rf'\s*(?:의|은|는|이|가)?\s*{re.escape(axis)}', tail)
                opinion = direction(tail[explicit.end():]) if explicit else 'mention'
            category = {'positive':'호평', 'negative':'불만'}.get(opinion, '특징 확인')
            passage = claim_passage(graph, claim, category)
            spans = {item['id']:i_hit, feature['id']:f_hit}
            evidence = (passage, spans)
            buckets['confirmed'].setdefault(doc, evidence)
            if opinion in ('positive', 'negative'):
                buckets[opinion].setdefault(doc, evidence)
    summary = dict(item=item['label'], feature=feature['label'], axis=axis)
    for name, records in buckets.items():
        tally = graph.tally(records, 'current')
        summary[name] = {k:tally[k] for k in ('documents', 'authors', 'unknownAuthors')}
    return summary, buckets


def feature_page(graph, bucket, center, offset, limit):
    ordered = representative_order(graph, (p for p, _ in bucket.values()))
    evidence = []
    for p in ordered[offset:offset+limit]:
        data = render_passage(graph, p)
        data['highlights'] = [dict(role='center' if ident == center else 'target', id=ident,
                                   start=a, end=b, text=data['text'][a:b])
                              for ident, (a,b) in sorted(bucket[p.document][1].items(), key=lambda v: v[1])]
        evidence.append(data)
    end = offset + len(evidence)
    return dict(evidence=evidence, totalEvidence=len(ordered), nextOffset=end if end<len(ordered) else None)
