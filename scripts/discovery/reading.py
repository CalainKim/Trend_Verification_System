"""Reuse literal ontology spans and attested new expressions; no embeddings or LLM."""
from functools import lru_cache
import json
import os
import re
from pathlib import Path
import sys

from .store import ROOT, digest, stamp

sys.path.insert(0, str(ROOT / "scripts/reaction_demo"))
sys.path.insert(0, str(ROOT / "scripts"))
from common import VOCAB, ITEMS
from tag_reader import tagged_spans, lexicons, matches, direction
from quality_gate import disclosure
from build_term_discovery import read_catalog, seed_forms, mentions, key, allow_form


def version():
    paths = [ROOT / "scripts/reaction_demo/tag_reader.py", ROOT / "scripts/reaction_demo/word_bounds.py",
             ROOT / "scripts/build_term_discovery.py",
             ROOT / "fashion_mvp/collection_export/vocabulary.json", ROOT / 'scripts/evidence_graph/reader.py', Path(__file__)]
    registry = Path(os.environ.get('RELATION_REGISTRY',ROOT / "private/term_discovery_review/registry.json"))
    if registry.is_file():
        paths.append(registry)
    return _version(tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in paths))


@lru_cache(maxsize=4)
def _version(files):
    return "literal-discovery-v1-" + digest([Path(p).read_text(encoding="utf-8") for p, _, _ in files])[:16]


@lru_cache(maxsize=1)
def catalog():
    names = dict(read_catalog())
    # Review registry contributes spellings only when explicitly registered.
    # Dynamic registry integration stays in a separate review action, not a
    # silent mutation of the ontology or model output.
    return names


@lru_cache(maxsize=4)
def registered_forms(reader_version):
    path = Path(os.environ.get('RELATION_REGISTRY',ROOT / "private/term_discovery_review/registry.json"))
    if not path.is_file():
        return {}
    registry = json.loads(path.read_text(encoding="utf-8"))
    return {key(form): group["conceptId"] for group in registry.get("groups", [])
            if group.get("conceptId") for form in group.get("forms", [])}


def read(record):
    body = record["text"]
    def local_direction(end):
        # Unresolved targets still use only their own clause's explicit tail.
        return direction(re.match(r"[^.!?。！？\n,，;；]*[?？]?", body[end:])[0])
    hits = []
    for span in tagged_spans(body):
        if not span["quote"] or span["quote"] not in body:
            continue
        item, feature = span["item_id"], span["feature_id"]
        target = dict(kind="item" if feature in ITEMS else "feature", itemId=item,
                      featureId=None if feature in ITEMS else feature, expression=None, productId=None,
                      label=VOCAB.get(feature, {}).get("label", feature), itemLabel=ITEMS.get(item))
        hits.append(dict(target=target, quote=span["quote"], term=span["term"],
                         sentiment=span["sentiment"], basis="literal_ontology_rule"))
    if not any(h["target"]["itemId"] not in {None, "unscoped"} for h in hits):
        attrs, pattern, _, _ = lexicons()
        known = {h["target"]["featureId"] for h in hits}
        for choices, term, i, j in matches(body, attrs, pattern):
            if len(choices) != 1:
                continue
            feature = next(iter(choices))
            if feature in known:
                continue
            known.add(feature)
            hits.append(dict(target=dict(kind="feature", itemId="unscoped", featureId=feature,
                expression=None, productId=None, label=VOCAB[feature]["label"]),
                quote=body[max(0, i-55):min(len(body), j+95)], term=term,
                sentiment=local_direction(j), basis="literal_feature_item_unresolved"))
    seeds = {key(body[i:j]) for (i, j), _ in seed_forms(body) if allow_form(body[i:j])}
    for form, (i, j, kind) in mentions(body, seeds, set(catalog()) | seeds).items():
        if key(form) in catalog():
            continue
        hits.append(dict(target=dict(kind="expression", itemId=None, featureId=None,
                                    expression=key(form), productId=None, label=form,
                                    registeredConceptId=registered_forms(version()).get(key(form))),
                         quote=body[max(0, i-55):min(len(body), j+95)], term=body[i:j],
                         sentiment=local_direction(j), basis=kind, start=i, end=j))
    # Exact product IDs are accepted only with a source-supplied identity and
    # a literal original quote. Merchandise mentioned in context is not enough.
    for product in record.get("identified_products", []):
        if not all(product.get(k) for k in ("id", "url", "quote", "basis")) or product["quote"] not in body:
            continue
        hits.append(dict(target=dict(kind="product", itemId=product.get("itemId"), featureId=None,
                                    expression=None, productId=str(product["id"]), label=product.get("label") or str(product["id"])),
                         quote=product["quote"], term=product.get("label") or str(product["id"]),
                         sentiment="mention", basis=product["basis"], productUrl=product["url"]))
    from evidence_graph.reader import read as read_relations
    from evidence_graph.service import expressions
    relation = read_relations(dict(record,id=record.get('id') or 'document-'+digest(body)[:24]), expressions())
    for node in relation['nodes']:
        if node['dictionary'] or node['type'] not in ('person','brand','expression'):continue
        mention=next((m for m in relation['mentions'] if m['nodeId']==node['id']),None)
        if not mention:continue
        a,b=mention['start'],mention['end']
        if any(h['target'].get('expression')==key(node['label']) for h in hits):continue
        hits.append(dict(target=dict(kind='expression',itemId=None,featureId=None,expression=key(node['label']),productId=None,
            label=node['label'],entityType=node['type'],registeredConceptId=node['id'] if node['id'].startswith('local:') else None),
            quote=body[max(0,a-55):min(len(body),b+95)],term=body[a:b],sentiment='mention',basis='literal_relation_entity',start=a,end=b))
    approved=registered_forms(version())
    for h in hits:
        t=h['target'];resolved=approved.get(key(h['term']))
        if t['kind']!='expression' or not resolved:continue
        if resolved in VOCAB:
            v=VOCAB[resolved];t.update(kind='item' if resolved in ITEMS else 'feature',expression=None,
                itemId=resolved if resolved in ITEMS else 'unscoped',featureId=None if resolved in ITEMS else resolved,label=v['label'],registeredConceptId=resolved)
        else:t.update(expression=resolved,registeredConceptId=resolved)
    return dict(status="complete" if hits else "no_candidate", version=version(), readAt=stamp(),relations=relation,
                hits=hits, disclosed=disclosure(body), method="literal_ontology_and_naming_rules",
                humanReviewed=False, note="규칙 판독이며 사람 정답이나 모델 정확도 검증을 대체하지 않습니다.")


def ensure_reading(store, record):
    result = store.reading(record["id"], version())
    if result is None:
        try:
            result = read(record)
        except Exception as exc:
            # Failure remains a missing reading, never a negative observation.
            result = dict(status="failed", hits=[], version=version(), error=type(exc).__name__ + ": " + str(exc))
        store.save_reading(record["id"], version(), result)
    return result
