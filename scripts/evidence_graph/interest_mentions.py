"""Literal, sentence-local mentions of the active base dictionary and issue labels.

All spans are Unicode code point offsets in the original stored document. The
matcher only reads document text and names. It never traverses semantic edges.
"""
from collections import defaultdict
from functools import lru_cache
import json
import re
import unicodedata
from weakref import WeakKeyDictionary

from . import interest_catalog
from .reader import CROP, CROP_MEMBERS, ROOT, normalized
from .service import registry_path
from tag_reader import garment_part
from word_bounds import right_bound, word_char


VOCAB_FILE = ROOT / 'fashion_mvp/collection_export/vocabulary.json'
ENDS = re.compile(r'(?:\r\n|[\n\r]|[!?。！？]+|(?<!\d)\.+|\.+(?!\d))')
URL = re.compile(r'https?://[^\s<>"“”]+', re.IGNORECASE)
AXIS_TYPE = {'품목':'item', '기장':'length', '시장 명칭':'market_name', '패턴':'pattern',
             '형태':'form', '핏·통':'fit', '디테일':'detail', '색':'color', '색상':'color',
             '원단·조직':'textile', '섬유':'material', '명명 스타일':'style', '가공':'finish'}
TYPE_LABEL = {'item':'품목', 'length':'기장', 'market_name':'시장 명칭', 'pattern':'패턴',
              'expression':'표현', 'color':'색상'}
_GRAPH_INDEX = WeakKeyDictionary()


def form_key(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


@lru_cache(maxsize=4)
def _catalog(page, page_version, vocab, vocab_version, registry, registry_version):
    if page_version:
        html = page.read_text(encoding='utf8')
        _, tag, tail = html.partition(interest_catalog.SNAPSHOT_TAG)
        rows = json.loads(tail.partition('</script>')[0])['catalog']['concepts'] if tag else []
    else:
        rows = json.loads(vocab.read_text(encoding='utf8')) if vocab_version else []
    catalog = {row['id']:dict(id=row['id'], label=row['label'], axis=row['axis'],
                              groups=row.get('groups', []), aliases=row.get('aliases', [])) for row in rows}
    reviewed = json.loads(registry.read_text(encoding='utf8')).get('groups', []) if registry_version else []
    return catalog, reviewed


def sentence_spans(text):
    """Keep commas in a sentence. Skip URL interiors and decimal points."""
    urls = [(m.start(), m.start() + len(m.group().rstrip('.,!?。！？'))) for m in URL.finditer(text)]
    start = 0
    for stop in ENDS.finditer(text):
        if any(a <= stop.start() < b for a, b in urls):
            continue
        end = stop.end()
        if text[start:end].strip():
            yield start + len(text[start:end]) - len(text[start:end].lstrip()), end
        start = end
    if text[start:].strip():
        yield start + len(text[start:]) - len(text[start:].lstrip()), len(text.rstrip())


def _key_offsets(text):
    chars, offsets = [], []
    for i, char in enumerate(text):
        value = unicodedata.normalize('NFKC', char).casefold()
        if value.isspace():
            if chars and chars[-1] != ' ':
                chars.append(' ')
                offsets.append(i)
        else:
            for c in value:
                chars.append(c)
                offsets.append(i)
    return ''.join(chars), offsets


class LiteralIndex:
    def __init__(self, graph, catalog, reviewed, extras):
        self.catalog = catalog
        self.nodes = {}
        self.by_node = defaultdict(set)
        self.sentences = {}
        self._ids = {}
        self._forms = defaultdict(dict)
        self._trie = {}
        families = defaultdict(list)
        for entry in catalog.values():
            families[(entry['axis'], entry['label'])].append(entry['id'])
        for (axis, label), identifiers in families.items():
            members = sorted(identifiers)
            if set(members) <= CROP_MEMBERS:
                ident, label = CROP, '크롭'
            elif len(members) > 1:
                ident = 'shared:' + members[0].partition('.')[2].replace('.', ':')
            else:
                ident = members[0]
            kind = AXIS_TYPE.get(axis, axis)
            self.nodes[ident] = dict(id=ident, label=label, type=kind, typeLabel=TYPE_LABEL.get(kind, axis),
                                     dictionary=True, dictionaryIds=members, forms=[])
            self._add_form(ident, label, 0)
            for member in members:
                self._ids[member] = ident
                entry = catalog[member]
                self._add_form(ident, entry['label'], 0)
                for alias in entry['aliases']:
                    # Plain garment names are also registered as aliases of forms.
                    # The plain noun resolves to the item. Its shape needs a distinct spelling.
                    self._add_form(ident, alias, 1 if kind == 'item' else 2)
        local = {}
        for group in reviewed:
            name = group.get('name')
            if not name:
                continue
            base_id = self._ids.get(group.get('conceptId'))
            blocked = group.get('excludedDocs') or ()
            forms = [name, *(group.get('forms') or ())]
            if base_id:
                for form in forms:
                    self._add_form(base_id, form, 2, blocked)
            else:
                ident = group.get('conceptId') or 'expression:' + normalized(name)
                local[ident] = (name, forms, blocked)
        for entry in getattr(graph, 'expressions', ()):
            ident = entry['id']
            forms = [entry['label'], *(entry.get('forms') or ())]
            blocked = entry.get('excludedDocs') or ()
            if ident in self._ids:
                for form in forms:
                    self._add_form(self._ids[ident], form, 2, blocked)
            else:
                local.setdefault(ident, (entry['label'], forms, blocked))
        for node in graph.nodes.values():
            ident = node['id']
            if ident not in self._ids and ident not in self.nodes and ident not in local:
                local[ident] = (node['label'], [node['label']], ())
        for ident, label in extras:
            if ident in local:
                if label not in local[ident][1]:
                    local[ident][1].append(label)
            else:
                local[ident] = (label, [label], ())
        for ident, (name, forms, blocked) in local.items():
            if ident in self._ids or ident in self.nodes:
                continue
            canonical = self._choose(form_key(name), None)
            if canonical and self.nodes[canonical]['dictionary']:
                self._ids[ident] = canonical
                continue
            # Unmapped names are literal issue centers, not dictionary neighbors.
            ident = self._ids.setdefault(ident, ident)
            self.nodes[ident] = dict(id=ident, label=name, type='expression', typeLabel='표현',
                                     dictionary=False, dictionaryIds=[], forms=[])
            for form in forms:
                self._add_form(ident, form, 3, blocked)
        for form in self._forms:
            branch = self._trie
            for c in form:
                branch = branch.setdefault(c, {})
            branch[None] = form
        for node in self.nodes.values():
            node['forms'] = sorted(set(node['forms']))
        for did, doc in graph.docs.items():
            text = doc['text']
            for index, (a, b) in enumerate(sentence_spans(text)):
                mentions = self._matches(text[a:b], a, did)
                if mentions:
                    key = did, index
                    self.sentences[key] = dict(documentId=did, sentenceIndex=index, start=a, end=b,
                                               text=text[a:b], mentions=mentions)
                    for ident in mentions:
                        self.by_node[ident].add(key)

    def _add_form(self, ident, value, priority, excluded=()):
        if not isinstance(value, str) or not (key := form_key(value)):
            return
        self.nodes[ident]['forms'].append(value)
        choices = self._forms[key].setdefault(ident, {})
        excluded = frozenset(excluded)
        choices[priority] = choices[priority] & excluded if priority in choices else excluded

    def _choose(self, key, did):
        ranked = [(priority, ident) for ident, choices in self._forms.get(key, {}).items()
                  for priority, excluded in choices.items() if did not in excluded]
        if not ranked:
            return None
        best = min(p for p, _ in ranked)
        winners = {ident for p, ident in ranked if p == best}
        if len(winners) == 1:
            return next(iter(winners))
        # An unresolved dictionary alias can still be inspected as a free
        # expression; it cannot establish an edge to an ambiguous base entry.
        free = {ident for _, ident in ranked if not self.nodes[ident]['dictionary']}
        return next(iter(free)) if len(free) == 1 else None

    def resolve(self, value):
        if not isinstance(value, str):
            return None
        if value in self._ids:
            return self._ids[value]
        if value in self.nodes:
            return value
        return self._choose(form_key(value.removeprefix('expression:')), None)

    def _matches(self, sentence, base, did):
        key, offsets = _key_offsets(sentence)
        urls = [m.span() for m in URL.finditer(sentence)]
        matches = []
        for start, c in enumerate(key):
            if c not in self._trie or (start and word_char(key[start-1]) and word_char(c)):
                continue
            a = offsets[start]
            if any(u <= a < v for u, v in urls):
                continue
            branch = self._trie
            for j in range(start, len(key)):
                branch = branch.get(key[j])
                if branch is None:
                    break
                if None not in branch:
                    continue
                b = offsets[j] + 1
                if right_bound(sentence, b):
                    ident = self._choose(branch[None], did)
                    if ident:
                        parts = garment_part(sentence[a:b])
                        if parts and self._ids.get(parts[0]) == ident and parts[1] in self._ids:
                            _, item, end, start_item = parts
                            matches.extend(((a, a+end, ident), (a+start_item, b, self._ids[item])))
                        else:
                            matches.append((a, b, ident))
        # Prefer individual explicit words in e.g. 데님 재킷 when 재킷 also
        # matches the entire phrase. Keep indivisible aliases such as 티 셔츠.
        minimum_end = {}
        choices = []
        for a, b, ident in sorted(set(matches), key=lambda m: (-m[0], m[1], m[2])):
            if b < minimum_end.get(ident, len(sentence)+1):
                choices.append((a, b, ident))
                minimum_end[ident] = b
        mentions = defaultdict(list)
        previous_end = -1
        for a, b, ident in sorted(choices, key=lambda m: (m[0], -m[1], m[2])):
            if not self.nodes[ident]['dictionary']:
                # An issue label may itself be a phrase. Its overlapping
                # spans are kept; a pair still needs two separate mentions.
                mentions[ident].append((base+a, base+b))
            elif a >= previous_end:
                mentions[ident].append((base+a, base+b))
                previous_end = b
        return dict(mentions)


def literal_index(graph, extra_centers=()):
    """Build one read-only projection per frozen graph and active dictionary version."""
    page = interest_catalog.CATALOG_PAGE
    registry = registry_path()
    files = (page, interest_catalog.file_version(page), VOCAB_FILE, interest_catalog.file_version(VOCAB_FILE),
             registry, interest_catalog.file_version(registry))
    extras = tuple(getattr(graph, 'term_forms', ())) + tuple(extra_centers)
    cache = _GRAPH_INDEX.setdefault(graph, {})
    key = files, extras
    if key not in cache:
        catalog, groups = _catalog(*files)
        # A graph may receive many free-text pivots. Bound their cache while
        # preserving the shared default index used by normal navigation.
        if len(cache) >= 4:
            cache.pop(next((k for k in cache if k[1]), next(iter(cache))))
        cache[key] = LiteralIndex(graph, catalog, groups, extras)
    return cache[key]
