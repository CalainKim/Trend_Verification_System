"""Unregistered expression discovery and frozen, citation-backed lexical review inputs."""
from bisect import bisect_left
from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
import re
import unicodedata
from urllib.parse import quote

from build_term_discovery import (PARTICLES, TOKEN, allow_form, key, mask_links,
                                  phrase_forms, seed_forms)
from discovery.store import digest
from .interest_evidence import Passage, representative_order, root_key
from .interest_mentions import literal_index
from .reader import normalized
from word_bounds import right_bound


LABELS = {'pending':'검토 대기', 'alias':'별칭 후보', 'new':'신규 표현 후보',
          'uncertain':'판단 보류', 'noise':'패션 무관'}
DECISIONS = {'alias':'alias', 'new_term':'new', 'uncertain':'uncertain', 'irrelevant':'noise'}
# General nouns and grammatical modifiers next to clothing are common in reviews.
# This applies only to unmarked words; explicit naming and hashtag evidence is independent.
GENERIC = set('기록 후기 구매 판매 제품 상품 착용 사이즈 가격 매장 일반 조합 문의 추천 선택 처음 '
              '정보 링크 품번 소재 기장 디자인 매치 실물 사진 영상 이야기 이름 느낌 정도 마음 마음에 '
              '패션 커뮤니티 스냅 설명 하나 사실 사람 매일 최근 너무 정말 조금 살짝 많이 약간 '
              '가장 아주 지금 역시 혹시 이제 여기 저기 직접 오늘 옷장 취향 별로 때문 것처럼 '
              '공항 소식 업로드 입어 착장 코디 자주 단순 오래 정도 확인 게시판 작성자 매번 완전 '
              '올해 내년 매년 하나 둘째 첫째 다른 어느 이번 정리 기록한 언급 '
              '옆에 위에 안에 겉에 속에 옆쪽 앞쪽 뒤쪽 중간 어디 누구 사이 부근 때문 동안'.split())
PREDICATE = re.compile(r'(?:요|니다|는데|네요|습니다|했다|하고|해서|하게|하는|하는데|했던|되는|같은|'
                       r'로운|스러운|적인|싶은|입은|입고|있는|없는|좋은|많은|짧은|긴|보다|보니|봤다|'
                       r'한다|하다|했다|다던|해서|처럼|했던|한|된|할|될|해도)$')
KOREAN_WORD = re.compile(r'[가-힣][가-힣A-Za-z0-9]{1,17}\Z')


@lru_cache(maxsize=8192)
def _oov_form(word):
    if not KOREAN_WORD.fullmatch(word) or PREDICATE.search(word):
        return None
    form = next((word[:-len(p)] for p in PARTICLES if len(word) - len(p) >= 2 and
                 word.endswith(p) and right_bound(word, len(word)-len(p))), word)
    if len(form) < 2 or form in GENERIC or PREDICATE.search(form) or not allow_form(form):
        return None
    return form


def discover(graph, registered=()):
    """Deduplicated documents in scope only; keep sources of candidate nomination."""
    base = literal_index(graph)
    methods = defaultdict(set)
    spellings = defaultdict(set)
    # People, brands and product identities already tracked as issues retain
    # their own interest signal regardless of lexical novelty.
    known = set(registered) | {node['id'] for node in graph.nodes.values()
                              if node['type'] in ('person','brand','product')}
    noun_forms = {key(f) for n in base.nodes.values() if n['dictionary'] for f in n['forms']}
    named = defaultdict(set)
    for doc in graph.docs.values():
        text = mask_links(doc['text'])
        for (a, b), method in seed_forms(text):
            if allow_form(text[a:b]):
                named[text[a:b]].add(method)
    nouns = noun_forms | {key(label) for label in named}
    for doc in graph.docs.values():
        text = mask_links(doc['text'])
        for (a, b), method in phrase_forms(text, nouns):
            if allow_form(text[a:b]):
                named[text[a:b]].add(method)

    def nominate(form, method):
        ident = base.resolve(form) or 'expression:' + normalized(form)
        if ident in known or base.nodes.get(ident, {}).get('dictionary') or not ident.startswith('expression:'):
            return
        label = base.nodes.get(ident, {}).get('label', form)
        spellings[ident].update((label, form))
        methods[ident].add(method)

    for form, reasons in named.items():
        for reason in reasons:
            nominate(form, reason)
    for ident in base.by_node:
        node = base.nodes[ident]
        if not node['dictionary'] and allow_form(node['label']) and ident not in methods:
            nominate(node['label'], '본문 표현')

    # A plain untagged word needs independent roots and a nearby, separately
    # attested dictionary word in the same sentence. Do not generate phrases
    # from arbitrary substrings or inherit a parent post's fashion terms.
    roots = defaultdict(set)
    for sentence in base.sentences.values():
        doc = graph.docs[sentence['documentId']]
        context = sorted((a-sentence['start'], b-sentence['start'])
                         for ident, spans in sentence['mentions'].items() if base.nodes[ident]['dictionary']
                         for a, b in spans)
        if not context:
            continue
        body = mask_links(sentence['text'])
        for token in TOKEN.finditer(body):
            form = _oov_form(token[0])
            if not form or base.resolve(form) or (token.start() and body[token.start()-1] == '#'):
                continue
            a, b = token.start(), token.start() + len(form)
            pos = bisect_left(context, (a,))
            neighbors = context[max(pos-1,0):pos+1]
            if any(a < stop and start < b for start, stop in neighbors):
                continue
            # At most one intervening word. Punctuation and particles are
            # allowed, so both "문레이스 재킷" and "재킷은 문레이스가…" qualify.
            if any(len(TOKEN.findall(body, min(b,stop), max(a,start))) <= 1 for start, stop in neighbors):
                roots[form].add(root_key(doc))
    for form, sources in roots.items():
        if len(sources) >= 2:
            nominate(form, '여러 원글의 패션 문장')
    forms = tuple(sorted((ident,s) for ident, spellings_for_id in spellings.items() for s in spellings_for_id))
    return forms, {ident:sorted(items) for ident, items in methods.items()}


def review_scope(board):
    return {field:board[field] for field in ('dataset','source','days','end','asOf','version')} | {
        'windows':board['periods']}


def overlay(board, index, reviews):
    """Review decisions annotate observations; never rewrite stored vocabulary or totals."""
    metadata = {}
    for row in board['termCandidates']:
        ident = row['id']
        review = reviews.get(ident)
        result = (review or {}).get('result') or {}
        state = DECISIONS.get(result.get('decision'), 'pending')
        target = result.get('targetId') if state == 'alias' else None
        entry = index.catalog.get(target)
        link = dict(id=target, label=entry['label'], url='/app/signals/#catalog/'+quote(target,safe='')) if entry else None
        metadata[ident] = dict(state=state, label=LABELS[state], methods=row['nominationMethods'],
                               targetId=target if entry else None, catalogTarget=link, review=review)

    def annotate(row):
        return dict(row, termReview=metadata[row['id']]) if row['id'] in metadata else row
    return dict(board, candidates=[annotate(r) for r in board['candidates'] if
                metadata.get(r['id'], {}).get('state') != 'noise'],
                termCandidates=[annotate(r) for r in board['termCandidates']])


def _catalog_candidates(index, current, label):
    context = defaultdict(set)
    for doc, sentence_index in current:
        sentence = index.sentences[doc, sentence_index]
        for ident in sentence['mentions']:
            for member in index.nodes[ident]['dictionaryIds']:
                context[member].add(doc)
    def spelling(s):
        return unicodedata.normalize('NFD', normalized(s))
    query = spelling(label)
    rows = []
    for ident, entry in index.catalog.items():
        forms = [entry['label'], *entry['aliases']]
        similar = max((SequenceMatcher(None, query, spelling(f)).ratio() for f in forms), default=0)
        count = len(context[ident])
        if count or similar >= .64:
            rows.append((count, similar, dict(id=ident, label=entry['label'], axis=entry['axis'],
                                               aliases=entry['aliases'], sameSentenceDocuments=count)))
    rows.sort(key=lambda v:(-v[0], -v[1], v[2]['id']))
    return [entry for _, _, entry in rows[:16]]


def review_input(params, dbpath=None):
    from .interest import _base_scope
    graph, board = _base_scope(dict(params, view='cooccurrence'), dbpath)
    ident = params.get('id') or params.get('termId')
    row = next((r for r in board['termCandidates'] if r['id'] == ident), None)
    if row is None:
        raise ValueError('선택 범위에서 검토할 미등록 표현을 확인할 수 없습니다.')
    index = literal_index(graph)
    current = sorted(k for k in index.by_node[ident] if graph.docs[k[0]]['period']=='current')
    passages = {}
    for did, i in current:
        sentence = index.sentences[did, i]
        a, b = sentence['mentions'][ident][0]
        # Prefer a sentence containing a dictionary word when the same original
        # mentions the candidate repeatedly. Every citation keeps absolute offsets.
        has_context = any(index.nodes[n]['dictionary'] for n in sentence['mentions'])
        if did not in passages or (has_context and not passages[did][0]):
            passage = Passage(did, max(sentence['start'],a-150), min(sentence['end'],b+150), row['label'])
            passages[did] = has_context, passage, i, a, b
    evidence = []
    for p in representative_order(graph, [v[1] for v in passages.values()])[:12]:
        _, _, i, a, b = passages[p.document]
        doc = graph.docs[p.document]
        excerpt = doc['text'][p.start:p.end]
        evidence.append(dict(evidenceId='term-evidence-'+digest([p.document,p.start,p.end,a,b,excerpt])[:22],
                             documentId=p.document,sentenceIndex=i,quote=excerpt,start=p.start,end=p.end,
                             termStart=a,termEnd=b,termText=doc['text'][a:b],source=doc['source'],rootId=root_key(doc)[1],
                             period='current',provenance=doc.get('provenance',board['provenance']),date=doc['day'],
                             offsetUnit='unicode_codepoint'))
        if board['dataset']=='observed-published':
            evidence[-1].update(publishedAt=doc['published_at'],firstObservedAt=doc['first_observed_at'],
                                recordType=doc['record_type'])
    data = dict(id=ident, label=row['label'], scope=review_scope(board),
                counts={p:row[p] for p in ('current','previous')}, methods=row['nominationMethods'],
                evidence=evidence, catalogCandidates=_catalog_candidates(index, current, row['label']))
    stable_scope = {k:v for k,v in data['scope'].items() if k not in ('asOf','version')}
    payload = dict(data, scope=stable_scope, corpus=graph.review_corpus_version)
    return dict(data, fingerprint=digest(payload))


def corpus_version(graph):
    # Include originals beyond representative excerpts, even with the same
    # spelling count. Pure clock ticks leave this identity unchanged.
    index = literal_index(graph)
    fields = ('id','source','record_id','source_key','period','day','provenance','record_type',
              'root_id','parent_id','author_key','published_at','first_observed_at','text')
    originals = [digest([doc.get(k) for k in fields]) for _, doc in sorted(graph.docs.items())]
    # Registry exclusions can move the same alias from one immutable document
    # to another even when totals do not change. Include actual matched spans.
    mentions = [digest([key, sentence['mentions']]) for key,sentence in sorted(index.sentences.items())]
    forms = [(n['id'],n['forms']) for n in index.nodes.values() if n['dictionary']]
    return digest([originals, mentions, index.catalog, sorted(forms), graph.scope.get('comparable')])
