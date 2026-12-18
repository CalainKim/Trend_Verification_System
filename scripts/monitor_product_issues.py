"""Resolve a ranked product to defined issues using its stored brand/type fields."""
from contextlib import closing
import json
import sqlite3
from monitor_index import DATABASE, ROOT
from monitor_exploration import definitions, eligible
from anonymize_web import anonymize


def normalized(value):
    return ''.join(str(value or '').casefold().split())


def resolve(params, snapshot, nodes, vocab, seeds):
    name, brand, attribute = (params.get(k, '') for k in ('name', 'brand', 'attribute'))
    groups, actual_brand = set(), ''
    if attribute:
        groups = {g for g in snapshot if anonymize(g) == attribute}
    else:
        for group, rows in snapshot.items():
            for row in rows:
                if anonymize(row[2]) == brand and anonymize(row[3]) == name:
                    groups.add(group)
                    actual_brand = row[2]
    if not groups:
        raise ValueError('현재 상품 순위 자료에서 선택한 상품이나 유형을 확인하지 못했습니다.')
    seed_map = {v['id']: v for v in seeds}
    issues = []
    for node in nodes:
        if not node.get('analysisEligible'):
            continue
        meta = vocab.get(node['id'], seed_map.get(node['id'], {}))
        names = {normalized(v) for v in [node['label'], meta.get('label', ''), meta.get('name', ''), *meta.get('aliases', [])] if v}
        if node['kind'] == 'brand':
            if actual_brand and normalized(actual_brand) in names:
                issues.append({**node, 'evidence': '상품에 등록된 브랜드: ' + actual_brand})
        else:
            matched = sorted(g for g in groups if normalized(g) in names)
            if matched:
                issues.append({**node, 'evidence': '상품에 등록된 유형: ' + ', '.join(matched)})
    issues.sort(key=lambda n: (n['kind'] != 'brand', n['label'], n['id']))
    return {'issues': issues}


def product_issues(params):
    definitions()  # Initializes the shared ontology module using the team source.
    from common import VOCAB
    from theme_corpus.expand_20261208 import SEEDS
    snapshot = json.loads((ROOT/'build/frontend_data.json').read_text(encoding='utf-8'))['P']
    with closing(sqlite3.connect(DATABASE)) as db:
        db.row_factory = sqlite3.Row
        nodes = []
        for row in db.execute('SELECT id,label,kind FROM monitor_nodes'):
            node = dict(row)
            nodes.append({**node, **eligible(node)})
    return resolve(params, snapshot, nodes, VOCAB, SEEDS)
