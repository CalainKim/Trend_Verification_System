"""Dictionary links for concepts actually present in the local catalog view."""
from collections import defaultdict
from functools import lru_cache
import json
from urllib.parse import quote

from .reader import ROOT, normalized
from .service import registry_path


CATALOG_PAGE = ROOT / 'build/web/app/signals/index.html'
SNAPSHOT_TAG = '<script type="application/json" id="snapshot">'


def file_version(path):
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size
    except FileNotFoundError:
        return None


@lru_cache(maxsize=4)
def catalog_entries(page, page_version, registry, registry_version):
    if page_version is None:
        return {}, {}
    # Read the same packaged snapshot and local registry as /app/signals/#catalog.
    try:
        html = page.read_text(encoding='utf8')
        _, tag, script = html.partition(SNAPSHOT_TAG)
        if not tag:
            return {}, {}
        entries = json.loads(script.partition('</script>')[0])['catalog']['concepts']
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        # During a site rebuild the packaged page can be incomplete.
        return {}, {}
    labels = {row['id']: row['label'] for row in entries}
    axes = {row['axis'] for row in entries} - {'품목', '색', '색상', '배색·색 효과'}
    local = defaultdict(list)
    if registry_version is not None:
        groups = json.loads(registry.read_text(encoding='utf8')).get('groups', [])
        for g in groups:
            # These are precisely the local leaves admitted by catalogConcepts().
            if (g.get('kind') in ('속성값', '스타일') and not g.get('conceptId')
                    and g.get('axis') in axes
                    and isinstance(g.get('id'), str) and isinstance(g.get('name'), str)
                    and isinstance(g.get('forms'), list)):
                leaf = 'local-leaf/' + g['id']
                labels[leaf] = g['name']
                local[('expression:' + normalized(g['name']), g['axis'])].append(leaf)
    return labels, local


def live_catalog():
    registry = registry_path()
    return catalog_entries(CATALOG_PAGE, file_version(CATALOG_PAGE), registry, file_version(registry))


def catalog_targets(graph, catalog, node_id, claims):
    labels, local = catalog
    node = graph.nodes[node_id]
    def target(ident):
        return dict(id=ident, label=labels[ident], url='/app/signals/#catalog/' + quote(ident, safe=''))

    if node_id in labels:
        return [target(node_id)]
    members = set(node.get('memberIds', ()))
    if not members:
        ids = local.get((node_id, node['type']), [])
        return [target(ids[0])] if len(ids) == 1 else []
    # The cross-category feature is a graph concept. Resolve each item-specific
    # catalog ID from a recorded feature assignment on that exact garment.
    contexts = defaultdict(set)
    garments = {(c['documentId'], c['garmentId']) for c in claims
                if c['status'] == 'supported' and c['target'] == node_id}
    for doc, garment in garments:
        for cid in graph.document_claims[doc]:
            c = graph.claims[cid]
            if (c['garmentId'] == garment and c['type'] == 'has_feature'
                    and c['status'] == 'supported' and c['target'] == node_id):
                for ident in members.intersection(c.get('dictionaryFeatureIds', ())):
                    if ident in labels:
                        contexts[ident].add((c['context']['itemId'], c['context']['itemLabel']))
    result = []
    for ident in sorted(contexts):
        items = sorted(contexts[ident], key=lambda i: (i[1], i[0]))
        entry = dict(target(ident), itemIds=[i[0] for i in items], itemLabel='·'.join(i[1] for i in items))
        if len(items) == 1:
            entry['itemId'] = items[0][0]
        result.append(entry)
    return result
