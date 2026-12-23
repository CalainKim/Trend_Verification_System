"""Locate literal Korean clothing mentions. Offsets refer to one unmodified source."""
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


SYSTEM = Path(__file__).resolve().parents[2]
if str(SYSTEM) not in sys.path:
    sys.path.insert(0, str(SYSTEM))
from fashion_mvp.run import vocabulary


# Spoken variants refer to an existing concept. Missing concepts stay as raw text.
SPOKEN = {
    "tops.neck.turtle": ("목 폴라", "목티"),
    "textile.corduroy": ("코르덴",),
    "tops.neck.mock": ("반폴라",),
    "trousers.sweatpants": ("추리닝 바지", "츄리닝 바지"),
    "color.pink": ("핑크색",),
}
OUTSIDE_ITEMS = (
    "내복 바지", "내복 상의", "내복", "내의", "브라탑", "브라톱", "양말", "니삭스",
    "스타킹", "레깅스", "목도리", "머플러", "스카프", "장갑", "비니모자", "비니", "모자",
    "안경", "운동화", "신발", "워커", "부츠", "가방", "치마", "스커트", "원피스", "히트텍",
    "긴팔", "겉옷", "롱패", "뽀그리", "후드", "목 워머", "넥 워머", "페이크 목폴라",
    "백팩", "숄더백", "크로스백", "토트백", "쇼퍼백", "메신저백", "에코백", "클러치백",
    "미니백", "버킷백", "더플백", "힙색", "파우치", "로퍼", "구두", "샌들", "슬리퍼",
    "스니커즈", "등산화", "러닝화", "축구화", "실내화", "발토시", "귀마개", "벨트",
    "상의", "하의", "아우터", "외투", "속옷", "이너웨어", "신발류",
)
BROAD_CATEGORIES = {"아우터": "outerwear", "외투": "outerwear", "겉옷": "outerwear", "상의": "tops",
                    "하의": "", "속옷": "", "이너웨어": "", "신발류": ""}
# These full apparel heads are sufficiently specific for compound formation.
# Ambiguous short endings such as 백 and 화 only use established full names above.
ACCESSORY_COMPOUND = re.compile(
    r"(?<![가-힣A-Za-z])(?:이런|저런|그런|요런)?[가-힣A-Za-z]{1,8}?"
    r"(?:가방|백팩|스니커즈|운동화|샌들|구두|슬리퍼|부츠|양말|장갑|스카프|목도리|모자)"
)
DEMONSTRATIVE = re.compile(r"(?:^|[^가-힣A-Za-z])(?:이런|저런|그런|요런|이|저|그)$")
REFERENCES = ("이런 제품", "그런 제품", "이런 옷", "그런 옷", "이 제품", "그 제품", "저 제품")
# These words can modify a garment without implying an ontology value.
RAW_MODIFIERS = {
    "스키니": {"바지", "팬츠", "진", "청바지"},
    "패딩": {"바지", "팬츠"},
    "토끼털": {"조끼", "코트", "재킷", "자켓", "모자", "장갑"},
    "장목": {"양말"},
    "방한": {"바지", "장갑", "모자"},
    "털달린": {"후드집업", "후드 집업", "조끼", "모자"},
    "스키": {"장갑"},
    "집업": {"후드집업"},
}
RAW_PATTERNS = ("다이아 무늬", "다이아몬드 무늬", "마름모 무늬")
STANDALONE_AXES = {"textile", "finish", "pattern", "neck"}
WORD = re.compile(r"[가-힣A-Za-z]")
TAIL = re.compile(
    r"^(?:은|는|이|가|을|를|에|도|만|의|와|과|로|랑|나|들|까지|말고|처럼|같|보다|하고|입|사고|사려|살까|찾|추천|어때|인데|임|일듯|였|부터|뿐|밖에|라는|라고|란)"
)
LINK = re.compile(r"\s*(?:무늬|패턴|혼방|원단|소재)?\s*")
URL = re.compile(r"(?:https?://|www\.)\S+|(?<![\w.])(?:[a-z0-9-]+\.)+[a-z]{2,}(?:[/?#]\S*)?"
                 r"|(?<!\w)@[\w.]+", re.I)
QUANTITY = re.compile(r"[ \t]*(?P<number>\d+|하나|한|두|둘|세|셋|네|넷|다섯)"
                      r"(?:[ \t]*(?P<unit>벌|켤레|개|장|쌍))?(?=$|[^\d가-힣A-Za-z]|[을를은는씩])")
NUMBERS = {"하나": 1, "한": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4, "다섯": 5}
MODEL_CHOICES = {"의류·착용 소품": "이 명사구가 입거나 몸에 걸치는 옷이나 패션 소품을 가리킨다",
                 "다른 대상": "전자기기, 음식, 장소, 사람 또는 다른 사물을 가리킨다",
                 "확인 어려움": "주어진 구절에서 무엇을 뜻하는지 확인할 근거가 부족하다"}
MAX_MODEL_CANDIDATES = 4
LIST_NOUN = re.compile(r"(?:^|[,，·\n])[ \t]*([가-힣A-Za-z][가-힣A-Za-z-]{1,18})"
                       r"(?=[ \t]*(?:\d+|한\s*벌|두\s*벌|[,，·]|$))")
WEAR_NOUN = re.compile(r"(?<![가-힣A-Za-z])([가-힣A-Za-z][가-힣A-Za-z-]{1,18}?)"
                       r"(?:을|를)\s*(?:입|걸치|쓰고|신었|신고|착용|뭐라(?:고)?\s*(?:불|하))")
NAMED_CLOTHING = re.compile(r"(?<![가-힣A-Za-z])[‘“'\"]?([가-힣A-Za-z][가-힣A-Za-z-]{1,18}?)"
                            r"[’”'\"]?(?:이?라는|이?라고\s*하는|이?란)\s*(?:옷|의류|패션\s*소품|착용\s*소품)")
APPAREL_CONTEXT = re.compile(r"입[을고었어으기]|착용|코디|착장|옷차림|걸치|챙겨\s*입|신었")


@dataclass(frozen=True)
class Term:
    kind: str
    concept: str = ""
    axis: str = ""


def compact(value):
    return "".join(value.casefold().split())


@lru_cache(maxsize=1)
def _lexicon():
    _, categories = vocabulary(SYSTEM / "fashion_mvp")
    words = defaultdict(set)
    allowed = {}

    def add(name, term):
        if name:
            words[name.casefold()].add(term)

    for module, (items, axes) in categories.items():
        allowed[module] = {key for values in axes.values() for key in values}
        for item_id, entry in items.items():
            for alias in (entry["label"], *entry["aliases"], *SPOKEN.get(item_id, ())):
                add(alias, Term("garment", item_id))
        for axis, entries in axes.items():
            for key, entry in entries.items():
                for alias in (entry["label"], *entry["aliases"], *SPOKEN.get(key, ())):
                    add(alias, Term("attribute", key, axis))
    for alias in OUTSIDE_ITEMS:
        add(alias, Term("garment"))
    for alias in REFERENCES:
        add(alias, Term("reference"))
    for alias in RAW_MODIFIERS:
        add(alias, Term("modifier"))
    for alias in RAW_PATTERNS:
        add(alias, Term("raw_attribute"))
    # Whitespace in multiword catalogue names is optional in a social post.
    # A long item alias (e.g. 데님 재킷) and its attribute at the same start
    # must both survive. Search item heads and modifiers independently.
    matchers = []
    for kinds in ({"garment", "reference"}, {"attribute"}, {"modifier", "raw_attribute"}):
        names = (name for name, terms in words.items() if any(t.kind in kinds for t in terms))
        alternatives = [r"[^\S\r\n]*".join(re.escape(w) for w in name.split())
                        for name in sorted(names, key=lambda s: (-len(compact(s)), -len(s), s))]
        matchers.append(re.compile("(?=(" + "|".join(alternatives) + "))", re.I))
    normalized = defaultdict(set)
    for name, terms in words.items():
        normalized[compact(name)].update(terms)
    return matchers, normalized, allowed


def segment_sources(case):
    """A reply's parent is a distinct text with its own URL and offset space."""
    return [{"source": field, "text": case[field], "url": case.get(url, "")}
            for field, url in (("text", "url"), ("context", "context_url"))
            if isinstance(case.get(field), str) and case[field].strip()]


def _matches(text):
    matchers, meanings, _ = _lexicon()
    ignored = [m.span() for m in URL.finditer(text)]
    hits = {m.span(1) for matcher in matchers for m in matcher.finditer(text)
            if not any(a <= m.start(1) < b for a, b in ignored)}
    accessory_hits = {m.span() for m in ACCESSORY_COMPOUND.finditer(text)
                      if not any(a <= m.start() < b for a,b in ignored)}
    hits.update(accessory_hits)
    # Validate both ends of compound words. A short alias nested in an unrelated
    # Korean word (겨울, 반목하다) cannot produce an independent grounded entity.
    starts = {s for s, _ in hits}
    ends = {e for _, e in hits}
    for s, e in hits:
        word = compact(text[s:e])
        if s and WORD.match(text[s-1]) and s not in ends and not DEMONSTRATIVE.search(text[:s]):
            continue
        if e < len(text) and WORD.match(text[e]) and e not in starts and not TAIL.match(text[e:]):
            continue
        if word in {"반목", "상의"} and re.match(r"(?:하|해|했|한|할|\s+후\s)", text[e:]):
            continue
        for term in meanings.get(word, ()):
            yield s, e, term
        if (s,e) in accessory_hits:
            yield s,e,Term("garment")


def _piece(text, s, e):
    return {"surface": text[s:e], "start": s, "end": e}


def _before(text, left, right):
    return left <= right and LINK.fullmatch(text[left:right]) is not None


def _specific(spans):
    """Keep the longest non-overlapping alias; break identical ties deterministically."""
    ordered = sorted(spans, key=lambda h: (h[0], -(h[1]-h[0]), not h[2].concept, h[2].concept))
    end = -1
    for hit in ordered:
        if hit[0] >= end:
            yield hit
            end = hit[1]


def _open_candidates(text, mentions, model):
    positions = {m.span(1) for pattern in (WEAR_NOUN, NAMED_CLOTHING) for m in pattern.finditer(text)}
    if APPAREL_CONTEXT.search(text) and any(m["kind"] == "garment" for m in mentions):
        positions.update(m.span(1) for m in LIST_NOUN.finditer(text))
    ignored = [m.span() for m in URL.finditer(text)]
    asked = {}
    for s, e in sorted(positions):
        if any(s < m["end"] and m["start"] < e for m in mentions) or any(a <= s < b for a,b in ignored):
            continue
        name = text[s:e]
        answer = asked.get(name, "확인 어려움")
        if model is not None and name not in asked and len(asked) < MAX_MODEL_CANDIDATES:
            state = f"원문 구절: {text[max(0,s-75):e+75]}\n판정할 명사구: {name}"
            answer = _model_label(model, state, "이 명사구가 이 문맥에서 지칭하는 대상은?")
            if answer == "의류·착용 소품":
                # A sentence that ends in '입고' can make a model treat every
                # object in a list as clothing. Require independent lexical support.
                lexical = _model_label(model, f"단어: {name}", "이 단어가 평소 어떤 대상을 가리키는가?")
                if lexical != answer:
                    answer = "확인 어려움"
            asked[name] = answer
        if answer != "다른 대상":
            mentions.append({**_piece(text,s,e), "kind": "garment" if answer == "의류·착용 소품" else "candidate",
                             "item_id": "", "attributes": [], "unmapped_features": [],
                             "mapping_status": "unresolved", "candidate_basis": "context_model" if
                             answer == "의류·착용 소품" else "unverified"})


def _model_label(model, state, question):
    scores = model.choose(state, question, MODEL_CHOICES)
    ordered = sorted(scores.items(), key=lambda p: p[1], reverse=True)
    if len(ordered) > 1 and ordered[0][1] - ordered[1][1] >= 0.20:
        return ordered[0][0]
    return "확인 어려움"


def _quantity(text, end, next_start):
    match = QUANTITY.match(text, end)
    if not match:
        return None
    number, unit = match.group("number", "unit")
    if unit is None:
        after = text[match.end("number"):next_start]
        if not number.isdigit() or after.strip() and not re.match(r"\s*[,，·.!?]", after):
            return None
    s = match.start("number")
    e = match.end("unit") if unit else match.end("number")
    return {**_piece(text,s,e), "value": int(number) if number.isdigit() else NUMBERS[number], "unit": unit or ""}


def extract_mentions(text, *, model=None):
    """Return garment, standalone attribute and unresolved reference spans in order."""
    if not isinstance(text, str) or not text.strip():
        return []
    _, _, allowed = _lexicon()
    hits = list(_matches(text))
    heads = list(_specific(h for h in hits if h[2].kind in {"garment", "reference"}))
    modifiers = [h for h in hits if h[2].kind in {"attribute", "modifier", "raw_attribute"}]
    # 패딩 as a standalone noun is outerwear. As a modifier immediately before 바지
    # it describes those trousers. Neither application proves a filling material.
    heads = [h for i, h in enumerate(heads) if not (
        i+1 < len(heads) and _before(text, h[1], heads[i+1][0])
        and (compact(text[heads[i+1][0]:heads[i+1][1]]) in RAW_MODIFIERS.get(text[h[0]:h[1]], ())
             or text[h[0]:h[1]] in BROAD_CATEGORIES)
    )]
    mentions = []
    consumed = set()
    previous_end = 0
    for start, end, head in heads:
        module = head.concept.partition(".")[0]
        head_name = compact(text[start:end])
        permitted = allowed.get(module)
        candidates = []
        for s, e, term in modifiers:
            if s < previous_end or e > end or term.kind == "modifier" and not (
                    head_name in RAW_MODIFIERS[text[s:e]] or
                    s == start and compact(text[e:end]) in RAW_MODIFIERS[text[s:e]]):
                continue
            if term.kind == "attribute":
                if permitted is not None and term.concept not in permitted:
                    continue
                if permitted is None and term.concept.startswith(("tops.", "trousers.", "outerwear.")):
                    continue
                if term.axis in {"market_name", "form"} and (s, e) == (start, end):
                    continue
            candidates.append((s, e, term))
        left = start
        attrs, unmapped = [], []
        # Walk left through adjacent modifiers only, so the next garment cannot
        # inherit the first garment's colour, fabric, or fit.
        for s, e, term in sorted(candidates, key=lambda h: (-h[1], h[0], h[2].concept)):
            contained = s >= start and e <= end
            if not contained and not _before(text, e, left):
                continue
            piece = _piece(text, s, e)
            if term.kind == "attribute":
                if not any(a["id"] == term.concept and a["start"] <= s and a["end"] >= e for a in attrs):
                    attrs.append({**piece, "id": term.concept, "axis": term.axis})
            else:
                unmapped.append(piece)
            consumed.add((s, e))
            left = min(left, s)
        attrs.sort(key=lambda a: (a["start"], a["end"], a["id"]))
        mentions.append({**_piece(text, left, end), "item_id": head.concept,
            "attributes": attrs, "unmapped_features": sorted(unmapped, key=lambda a: a["start"]),
            "kind": head.kind, "mapping_status": "mapped" if head.concept and not unmapped
            else "partial" if head.concept or attrs else "unresolved"})
        if head_name in BROAD_CATEGORIES:
            mentions[-1]["category_id"] = BROAD_CATEGORIES[head_name]
            mentions[-1]["category_only"] = True
        previous_end = end

    # A bare neck shape does not identify a knit, and raw diamond geometry need
    # not mean argyle. Strongly ambiguous garments and features can stand alone.
    standalone = []
    for s, e, term in modifiers:
        if (s, e) in consumed or any(s < m["end"] and m["start"] < e for m in mentions):
            continue
        explicit_material = term.axis == "material" and re.match(r"\s*(?:원단|소재|혼방|재질)", text[e:])
        if term.kind == "raw_attribute" or term.axis in STANDALONE_AXES or (
                term.axis == "material" and (len(compact(text[s:e])) > 1 or explicit_material)):
            standalone.append((s, e, term))
    for s, e, term in _specific(standalone):
        piece = _piece(text, s, e)
        attrs = [{**piece, "id": term.concept, "axis": term.axis}] if term.concept else []
        # A sequence such as 기모 데님 explicitly names two attributes of one
        # unspecified garment/fabric. Preserve both without inventing jeans.
        if mentions and mentions[-1]["kind"] == "attribute" and attrs and (
                mentions[-1]["end"] <= s and not text[mentions[-1]["end"]:s].strip()):
            last = mentions[-1]
            last.update(_piece(text, last["start"], e))
            last["attributes"].extend(attrs)
            continue
        mentions.append({**piece, "item_id": "", "attributes": attrs, "unmapped_features": [] if attrs else [piece],
            "kind": "attribute", "mapping_status": "partial" if attrs else "unresolved"})
    _open_candidates(text, mentions, model)
    mentions.sort(key=lambda m: m["start"])
    for i, mention in enumerate(mentions):
        mention["id"] = f"m{i + 1}"
        next_start = mentions[i+1]["start"] if i+1 < len(mentions) else len(text)
        mention["quantity"] = (_quantity(text, mention["end"], next_start)
                               if mention["kind"] in {"garment", "candidate"} else None)
    return mentions
