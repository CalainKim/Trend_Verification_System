"""Read the saved SKU catalog through explicit ontology IDs, independently of analysis."""
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
import json
from pathlib import Path
import sqlite3
import subprocess

from monitor_index import ROOT, DATABASE, use_team

AXES = dict(item='품목', material='섬유', textile='원단과 조직', style='스타일', fit='핏',
            length='기장', leg_shape='다리 실루엣', rise='밑위', neck='목선', shoulder='어깨',
            sleeve='소매', collar='칼라', closure='여밈', form='형태', function='기능',
            market_name='시장 명칭', tuck='앞주름', finish='가공', detail='디테일',
            pattern='패턴', fill_type='충전재', intended_layer='착용 역할', waistband='허리 구조',
            care='관리', color='색상', color_effect='배색')
GROUPS = dict(tops='상의', outerwear='아우터', trousers='바지')


def paths():
    use_team(ROOT)
    from reaction_demo.common import CATALOG, EXPORT
    from evidence_graph.service import registry_path
    return CATALOG, EXPORT, registry_path()


def stamp(path):
    try:
        s = path.stat()
        return s.st_mtime_ns, s.st_size
    except FileNotFoundError:
        return None


def registry():
    file = paths()[2]
    if not file.exists():
        return dict(schemaVersion=1, revision=0, groups=[])
    value = json.loads(file.read_text(encoding='utf8'))
    if value.get('schemaVersion') != 1 or not isinstance(value.get('groups'), list):
        raise ValueError('등록 사전 형식을 확인하세요.')
    return value


@lru_cache(maxsize=2)
def saved_catalog(file, version, vocabulary_file, vocabulary_version, export_file, export_version):
    vocab = {v['id']: v for v in json.loads(vocabulary_file.read_text(encoding='utf8'))}
    rows, members = {}, defaultdict(set)
    if version is not None:
        with closing(sqlite3.connect(file.as_uri() + '?mode=ro', uri=True)) as db:
            db.row_factory = sqlite3.Row
            for r in db.execute('SELECT sku,name,item,family,claims FROM products ORDER BY sku'):
                row = dict(r)
                row['claims'] = json.loads(row['claims'])
                rows[row['sku']] = row
                for key in [row['item'], 'group/' + row['item'].partition('.')[0], *row['claims']]:
                    members[key].add(row['sku'])
    return vocab, rows, members


def catalog():
    file, export, _ = paths()
    # Brand facts live in the immutable export; no title-based brand guesses.
    return saved_catalog(file, stamp(file), export/'vocabulary.json', stamp(export/'vocabulary.json'),
                         export/'products.jsonl.gz', stamp(export/'products.jsonl.gz'))


def definitions():
    from theme_corpus.expand_20261208 import SEEDS
    return {s['id']: s for s in SEEDS}


def local_nodes(state):
    return {('local-leaf/' + g['id']): dict(id='local-leaf/' + g['id'], label=g['name'],
            axis=next((k for k,v in AXES.items() if v == g.get('axis')), g.get('axis', 'detail')),
            groups=g.get('groups', []), requires_items=g.get('requiresItems', []),
            allowed_parts=g.get('parts', []), aliases=g.get('forms', []), scope_note=g.get('definition', ''),
            local=True) for g in state['groups'] if not g.get('conceptId') and g.get('kind') in ('속성값', '스타일')}


def resolve(center, vocab, state, nodes=None):
    """Return registered identities only. Ambiguous expressions stay unresolved."""
    if not center:
        return [], 'overview'
    if center in vocab or center in local_nodes(state) or center.startswith(('group/', 'axis/')):
        return [center], 'identity'
    seed = definitions().get(center, {})
    if seed.get('replaces') in vocab:
        return [seed['replaces']], 'explicit_replacement'
    if center == 'shared:length:crop':
        from evidence_graph.reader import CROP_MEMBERS
        return sorted(CROP_MEMBERS & vocab.keys()), 'registered_members'
    matches = []
    from monitor_products import normalized
    for group in state['groups']:
        expressions = {'expression:' + normalized(f) for f in [group['name'], *group.get('forms', [])]}
        if center in expressions or center in group.get('sourceIds', []):
            ident = group.get('conceptId') or 'local-leaf/' + group['id']
            if ident in vocab or ident in local_nodes(state):
                matches.append(ident)
    if len(set(matches)) == 1:
        return list(set(matches)), 'reviewed_expression'
    if nodes and nodes.get(center, {}).get('kind') == 'brand':
        return [center], 'stored_brand'
    return [], 'unresolved'


def issue_nodes():
    if not DATABASE.exists():
        return {}
    with closing(sqlite3.connect(DATABASE.as_uri() + '?mode=ro', uri=True)) as db:
        return {r[0]: dict(id=r[0], label=r[1], kind=r[2]) for r in db.execute('SELECT id,label,kind FROM monitor_nodes')}


def view(params):
    vocab, rows, members = catalog()
    state = registry()
    known = issue_nodes()
    entries = {**vocab, **local_nodes(state)}
    file, export, _ = paths()
    available = stamp(file) is not None
    brands_available = stamp(export/'products.jsonl.gz') is not None
    sets = {k: set(v) for k,v in members.items()}
    if brands_available and available:
        from monitor_products import brand_index, normalized
        brands = brand_index(export/'products.jsonl.gz', stamp(export/'products.jsonl.gz'))
        for ident, node in known.items():
            if node['kind'] == 'brand':
                sets[ident] = set(brands.get(normalized(node['label']), {})) & rows.keys()
    nodes, edges = [], []
    def count(ident, local=False):
        return None if local or not available else len(sets.get(ident, set()))
    for ident, entry in entries.items():
        axis = entry['axis']
        for parent in ['axis/' + axis]:
            sets.setdefault(parent, set()).update(sets.get(ident, ()))
            edges.append(dict(source=parent, target=ident, kind='classification'))
        node = dict(id=ident, label=entry['label'], kind='item' if axis == 'item' else 'attribute',
                    axis=axis, groups=entry.get('groups', []), requires=entry.get('requires_items', []),
                    parts=entry.get('allowed_parts', []), aliases=entry.get('aliases', []),
                    definition=entry.get('scope_note', ''), local=bool(entry.get('local')),
                    count=count(ident, entry.get('local')))
        nodes.append(node)
        parents = node['requires'] or ['group/' + g for g in node['groups']]
        for parent in parents:
            edges.append(dict(source=parent, target=ident, kind='contains' if axis == 'item' else 'applies'))
    for node in nodes:
        reviewed = [g for g in state['groups'] if g.get('conceptId') == node['id']]
        node['aliases'] = sorted(set(node['aliases']) | {f for g in reviewed for f in [g['name'], *g.get('forms', [])]})
    nodes += [dict(id='group/'+g, label=label, kind='group', count=count('group/'+g)) for g,label in GROUPS.items()]
    nodes += [dict(id='axis/'+axis, label=AXES.get(axis,axis), kind='axis', count=count('axis/'+axis))
              for axis in sorted({v['axis'] for v in entries.values()})]
    nodes += [dict(**n, count=count(i) if brands_available else None) for i,n in known.items() if n['kind']=='brand']
    center = params.get('center', '')
    targets, basis = resolve(center, vocab, state, known)
    if len(targets) > 1:
        sets[center] = set().union(*(sets.get(i, set()) for i in targets))
        nodes.append(dict(id=center, label=known.get(center, {}).get('label', '크롭 기장'),
                          kind='attribute', aggregate=True, axis='length', count=count(center),
                          groups=sorted({g for i in targets for g in vocab[i].get('groups', [])}),
                          definition='같은 특징으로 등록된 품목별 분류를 함께 봅니다. 상품은 중복 없이 셉니다.'))
        edges += [dict(source=center, target=i, kind='member') for i in targets]
    # Person/product links are navigation paths, never direct SKU membership.
    related = []
    if not targets and center in known and known[center]['kind'] in ('person', 'product'):
        from monitor_api import request_data
        data = request_data({k:v for k,v in params.items() if k in ('center','start','end','dataset')})
        related = sorted({t for e in data['relations'] if e['now'] for t in resolve(e['other'], vocab, state, known)[0]})
        basis = 'related_only'
    selected = params.get('node', '')
    ids = [selected] if selected else targets
    valid = {n['id']: n for n in nodes}
    if selected and selected not in valid:
        raise ValueError('등록된 지도 항목을 선택하세요.')
    ids = [i for i in ids if i in valid]
    uncounted = not available or any(valid[i]['count'] is None for i in ids) or (bool(center) and not ids)
    matched = set().union(*(sets.get(i, set()) for i in ids)) if ids else (set() if center else set(rows))
    item = params.get('item', '')
    if item:
        if item not in vocab or vocab[item]['axis'] != 'item':
            raise ValueError('등록된 품목을 선택하세요.')
        matched &= sets.get(item, set())
    distribution = defaultdict(int)
    for sku in matched:
        distribution[rows[sku]['item']] += 1
    offset = max(0, int(params.get('offset', 0)))
    limit = max(1, min(50, int(params.get('limit', 12))))
    products = []
    for sku in sorted(matched)[offset:offset+limit]:
        row = rows[sku]
        products.append(dict(sku=sku, name=row['name'], item=row['item'], itemLabel=vocab.get(row['item'], {}).get('label',row['item']),
            evidence=[dict(id=k, label=vocab.get(k, {}).get('label',k), quote=q) for k,q in row['claims'].items()]))
    return dict(available=available, total=len(rows) if available else None,
                tagged=sum(bool(r['claims']) for r in rows.values()) if available else None,
                nodes=nodes, edges=edges, groups=GROUPS, axes=AXES, revision=state['revision'],
                registry=[{k:g.get(k) for k in ('id','name','conceptId','forms','axis','groups','requiresItems','definition','history')} for g in state['groups']],
                mapping=dict(source=center, targets=targets, related=related, basis=basis),
                selection=dict(ids=ids, count=None if uncounted else len(matched),
                               status='uncomputed' if uncounted else 'counted', item=item),
                distribution=[dict(id=k,label=vocab.get(k,{}).get('label',k),count=v) for k,v in sorted(distribution.items())],
                products=products, offset=offset, limit=limit)


class RegistrationError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def register(params):
    vocab, _, _ = catalog()
    name = params.get('name', '').strip()
    definition = params.get('definition', '').strip()
    target = params.get('conceptId') or None
    axis = params.get('axis', 'detail')
    groups = params.get('groups', [])
    required = params.get('requiresItems', [])
    source = params.get('sourceId', '')
    if not isinstance(source,str) or len(source)>200:
        raise ValueError('원래 표현의 식별자를 확인하세요.')
    if source:
        node=issue_nodes().get(source,{})
        if (node.get('kind') in ('person','item','brand','product') or source in vocab
                or definitions().get(source,{}).get('replaces') in vocab
                or not source.startswith('expression:') and not node):
            raise ValueError('인물이나 기존 개념을 새 속성으로 바꿀 수 없습니다. 새 표현을 입력하세요.')
    if not name or len(name)>100 or not definition or len(definition)>2000:
        raise ValueError('표현 이름과 의미를 입력하세요.')
    if target and (target not in vocab or vocab[target]['axis']=='item'):
        raise ValueError('기존 속성 개념을 선택하세요.')
    if target:
        axis = vocab[target]['axis']
        groups = vocab[target].get('groups', [])
        required = vocab[target].get('requires_items', [])
    if not target and (axis not in AXES or axis=='item' or not isinstance(groups,list) or not groups or any(g not in GROUPS for g in groups)):
        raise ValueError('새 속성의 분류와 적용 품목군을 선택하세요.')
    if not isinstance(groups,list) or not isinstance(required,list) or any(i not in vocab or vocab[i]['axis']!='item' or not set(vocab[i]['groups']) & set(groups) for i in required):
        raise ValueError('적용 품목을 확인하세요.')
    if not isinstance(params.get('revision'),int):
        raise ValueError('등록 사전을 다시 불러오세요.')
    request = dict(params, name=name, definition=definition, conceptId=target,
                   axis=axis, groups=groups, requiresItems=required)
    try:
        result = subprocess.run(['node', str(ROOT/'scripts/monitor_catalog_registry.mjs'), str(paths()[2])],
                                input=json.dumps(request,ensure_ascii=False),encoding='utf8',capture_output=True,timeout=12)
    except subprocess.TimeoutExpired:
        raise RegistrationError('저장 확인 시간이 초과됐습니다. 사전을 다시 불러와 저장 여부를 확인하세요.',503)
    if result.returncode:
        try:
            error=json.loads(result.stdout)
        except ValueError:
            raise RegistrationError('등록 사전을 저장하지 못했습니다.',503)
        raise RegistrationError(error['error'],error.get('status',400))
    return json.loads(result.stdout)
