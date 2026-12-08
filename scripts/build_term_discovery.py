"""Build a local dictionary review index from collected outfit captions and community posts.

Run with the repository's Python. No network, inference models or previous MD decisions
are needed. Source archives and the resulting text excerpts stay under private/.
"""

import argparse
import csv
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import NamedTemporaryFile
import unicodedata


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/reaction_demo"))
from quality_gate import disclosure, archived_ad_roots
ARCHIVE = ROOT / "private/clean_praise_5000/work/archive/snap.sqlite"
COMMUNITY = ROOT / "private/early_sources_202608_11/community.csv"
THREADS = ROOT / "private/community_threads/originals.sqlite3"
DC_THREADS = ROOT / "private/dcinside_fashion_10000/archive.sqlite3"
EOMISAE_THREADS = ROOT / "private/eomisae_threads/originals.sqlite3"
OUTPUT = ROOT / "private/term_discovery_review/discovery.json"
CATALOG = ROOT / "fashion_mvp/collection_export"
PLATFORM = "무신사 스냅"
SOURCE_OPTIONS = [
    {"id": "eomisae", "label": "어미새", "note": "기존 글과 확보된 댓글 일부. 12월 2일 목록 추가 수집은 403 응답으로 중단"},
    {"id": "musinsa_snap", "label": "무신사 스냅 일반 피드", "note": "검색어 없이 보관한 착장 글. 연속 수집 여부는 미검증"},
    {"id": "dcinside", "label": "디시인사이드", "note": "남자패션 게시글, 댓글, 대댓글. 확보한 페이지의 원문"},
    {"id": "ssf_diver", "label": "SSF 다이버", "note": "검색으로 확보한 착장 글과 댓글 중 광고 표시 원글과 그 댓글 제외"},
    {"id": "ootdkorea", "label": "OOTD Korea", "note": "착장 본문. 독립 댓글 수집은 미확인"},
    {"id": "fanplus", "label": "팬플러스", "note": "게시글과 댓글. 팬 반응이 섞여 있으며 대댓글 관계는 미확인"},
    {"id": "ruliweb", "label": "루리웹", "note": "확보한 패션 게시글과 댓글 일부"},
    {"id": "instagram", "label": "인스타그램", "note": "미수집. 원문과 댓글 수집 경로가 연결되지 않음", "available": False},
]
KST = timezone(timedelta(hours=9))
WORD = r"[가-힣A-Za-z0-9_]"
TOKEN = re.compile(WORD + "+")
HASHTAG = re.compile(r"#(" + WORD + r"{2,30})(?!" + WORD + ")")
NON_TEXT = re.compile(r"https?://[^\s]+|(?<!\w)@[^\s#]+", re.I)
PARTICLES = sorted(
    "으로부터 으로도 으로는 으로만 으로 에서도 에서는 에서 에게 에다 에는 에도 "
    "이라고 이라는 이라고도 이랑 이나 이라서 이어서 이야말로 이면서 이지만 "
    "로도 로는 로만 처럼 같이 만큼 보다 까지 마저 라고 라는 라서 랑 이라 인데 "
    "입니다 이에요 예요 에요 으로써 은 는 이 가 을 를 에 도 의 와 과 로 만".split(),
    key=len, reverse=True,
)
ENDING = "(?:" + "|".join(PARTICLES) + ")?"
STYLE_END = r"(?:코어룩|(?:코어|시크|룩)(?:코디|스타일|무드)|코어|시크|웨어|패션|룩|코디|무드|스타일링|돌려입기|레이어드|핏)"
STYLE_WORD = re.compile(f"(?P<form>{WORD}{{1,17}}{STYLE_END}){ENDING}$")
SEPARATED_STYLE = re.compile(
    f"(?<!{WORD})(?P<form>(?P<left>{WORD}{{1,12}})[ \t]+(?:코어룩|코어|시크|웨어|룩)){ENDING}(?!{WORD})"
)
DETAIL_PHRASE = re.compile(
    f"(?<!{WORD})(?P<form>(?P<left>{WORD}{{1,14}}?)[ \t]*(?:디테일|조직|짜임)){ENDING}(?!{WORD})"
)
GENERIC_DETAIL_PREFIXES = set("그 이 저 이런 저런 그런 요런 어떤 모든 전체 각각 작은 큰 미세한 섬세한 "
                              "좋은 예쁜 이쁜 예뻤던 매력적인 고급스러운 특별한 하나하나 있는 없는 제품 상품 옷".split())
# A free phrase needs a noun-like left side observed independently as a tag or
# in the catalog. Preserve the writer's spaces and the explicit operator.
PHRASE = re.compile(
    f"(?<!{WORD})(?P<form>(?P<left>{WORD}{{1,14}})[ \t]+"
    f"(?:레이어드|돌려입기|스타일링|매치|스타일|무드|코디)){ENDING}(?!{WORD})"
)
PAIR = re.compile(f"(?<!{WORD})(?P<form>(?P<left>{WORD}{{1,14}})[ \t]*[+×][ \t]*(?P<right>{WORD}{{1,14}}))(?!{WORD})")
QUOTED_NAME = f"{WORD}{{1,16}}(?:[ \t]+{WORD}{{1,12}}){{0,2}}"
NAMED = re.compile(f"(?<!{WORD})(?P<form>{WORD}{{2,16}}?)(?:이라고|라고)[ \t]*(?:부르|불리|불러)")
NAMED_QUOTE = re.compile(f"['‘“\"](?P<form>{QUOTED_NAME})['’”\"](?:이라고|라고|이라는|라는)[ \t]*(?:부르|불리|불러|이름|별명)")
NAME_AFTER_CUE = re.compile(
    f"(?<!{WORD})(?:일명|별명은|별칭은)[ \t]+(?:['‘“\"](?P<quoted>{QUOTED_NAME})['’”\"]|"
    f"#?(?P<bare>{WORD}{{2,16}})(?!{WORD}))"
)
TECHNICAL = re.compile(r"무신사(?:스냅|추천템|키즈|크루)|무진장스타일좋다|리틀무신사크루|스냅챌린지|^[0-9_]+$|https?", re.I)
STOP = set(
    "무신사 스냅 오늘의스냅 오오티디 오늘의코디 오늘의착장 데일리룩 ootd daily dailylook "
    "추천 코디 일상 데일리 좋아요 맞팔 팔로우 패션스타그램 인스타그램 옷스타그램 "
    "패션 스타일 룩 코어 웨어 시크 무드 코디추천 여행코디 착장 오늘 주말 출근 "
    "입는 있는 예쁜 오늘의 이런 저런 같은 요즘 이렇게 하는 입은 요런 되는 좋은 다른 "
    "스타일링 이번 제대로 한번 다시 여러 때는 내가 저는 나의 되는듯 활용한 어울리는 입기 "
    "겨울 여름 가을 여행 봄 사진 분위기 브랜드 서울 일본 카페 운동 데이트 귀여운 "
    "상의 하의 아우터 신발 모자 가방 musinsakids top bottom shoes bag "
    "그냥 진짜 근데 그래서 그렇다 나랑 너랑 필수 오프라인 온라인 대만 여친 남친 초록 무채색 광고 협찬".split()
)
GARMENT_FORM = re.compile(r".+(?:자켓|재킷|팬츠|셔츠|니트|가디건|카디건|코트|패딩|파카|블루종|후디|스웨트|데님|진|부츠|슈즈|스커트)$", re.I)


def key(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def mask_links(body):
    return NON_TEXT.sub(lambda m: " " * len(m[0]), body)


def term_id(value):
    return "surface-" + sha256(value.encode("utf-8")).hexdigest()[:18]


def retired_forms():
    entries = json.loads((CATALOG.parent / "releases/0.5.1/collection_export/vocabulary.json").read_text(encoding="utf-8"))
    return {key(name) for e in entries if e["axis"] in {"color", "color_effect"}
            for name in [e["label"], *e["aliases"], *e.get("catalog_aliases", []), *e.get("hashtag_aliases", [])]}

RETIRED_FORMS = retired_forms() | {"색상", "색감", "컬러", "배색"}

def allow_form(value):
    return 2 <= len(value) <= 30 and key(value) not in STOP and key(value) not in RETIRED_FORMS and not TECHNICAL.search(value)


def read_catalog():
    values = json.loads((CATALOG / "vocabulary.json").read_text(encoding="utf-8-sig"))
    brands = json.loads((CATALOG / "brands.json").read_text(encoding="utf-8-sig"))["brands"]
    names = defaultdict(dict)
    for entry in [*values, *brands]:
        for field in ("label", "aliases", "catalog_aliases", "hashtag_aliases"):
            labels = [entry["label"]] if field == "label" else entry.get(field, [])
            for label in labels:
                names[key(label)][entry["id"]] = entry["label"]
    return names


def year_earlier(month_start):
    return month_start.replace(year=month_start.year - 1)


def archive_period(path, through):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        latest = db.execute("SELECT MAX(posted) FROM snap WHERE keyword=''").fetchone()[0]
        if not latest:
            raise ValueError("검색어 없는 스냅 피드에 저장된 원문이 없습니다.")
        last_month = date.fromisoformat((through or latest[:7]) + "-01")
        end = (last_month.replace(day=28) + timedelta(days=4)).replace(day=1)
        start = year_earlier(end)
        previous = year_earlier(start)
    return previous, start, end - timedelta(days=1)


def selected_sources(source_ids, path):
    options = [option["id"] for option in SOURCE_OPTIONS if option.get("available", True)]
    if source_ids is None:
        return options if path == ARCHIVE else ["musinsa_snap"]
    if set(source_ids) - set(options):
        raise ValueError("사용할 수 없는 신규 표현 자료입니다.")
    return [value for value in options if value in source_ids]


def source_documents(path, community, selected, last, earliest, quality=None):
    documents, provenance = [], {}
    if "musinsa_snap" in selected:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute(
                "SELECT id, author, date(posted,'+9 hours') AS day, body FROM snap "
                "WHERE keyword='' AND trim(body)<>'' AND date(posted,'+9 hours') BETWEEN ? AND ? "
                "ORDER BY julianday(posted), id", (earliest, last),
            )
            for ident, author, day, body in rows:
                documents.append((ident, "musinsa_snap:" + str(author) if author else None, day, body))
                provenance[ident] = ("musinsa_snap", PLATFORM, "https://www.musinsa.com/snap/" + ident)
    if "eomisae" in selected:
        with community.open(encoding="utf-8-sig", newline="") as fp:
            for row in csv.DictReader(fp):
                if (row["source"] != "eomisae" or row["status"] != "full_body"
                        or not row["text"].strip() or not row["published_at"]):
                    continue
                day = datetime.fromisoformat(row["published_at"]).astimezone(KST).date().isoformat()
                if earliest <= day <= last:
                    ident = "eomisae:" + row["record_id"]
                    author = "eomisae:" + row["author_key"] if row["author_key"] else None
                    documents.append((ident, author, day, row["text"]))
                    provenance[ident] = ("eomisae", "어미새", row["url"])
    seen_ids = {d[0] for d in documents}
    def append(ident, source, author, day, body, url, kind, root, parent, observed):
        if ident in seen_ids or not body.strip() or not earliest <= day <= last:
            return
        seen_ids.add(ident)
        documents.append((ident, source + ":" + str(author) if author else None, day, body))
        label = next(o["label"] for o in SOURCE_OPTIONS if o["id"] == source)
        provenance[ident] = (source, label, url, dict(recordType=kind, rootId=root, parentId=parent,
            collectedAt=observed, adDisclosed=bool(re.search(r"#\s*(광고|협찬)|유료\s*광고|제품\s*(제공|협찬)", body, re.I))))
    for archive in ((THREADS, EOMISAE_THREADS) if path == ARCHIVE else ()):
        if not archive.exists() or not set(selected) & {"ssf_diver", "ootdkorea", "fanplus", "ruliweb", "eomisae"}:
            continue
        with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            for row in db.execute("SELECT * FROM records WHERE day BETWEEN ? AND ? ORDER BY day,id", (earliest, last)):
                if row["source"] not in selected:
                    continue
                # Do not copy parent prose into a reply: it would count the parent's expression again.
                parts = [row["title"] if row["kind"] == "post" else "", row["text"]]
                # Product-linked comments are the writer's prose; product names alone are not new expressions.
                for tag in json.loads(row["context_json"]):
                    if isinstance(tag, dict) and tag.get("review"):
                        parts.append(str(tag["review"]))
                body = "\n".join(dict.fromkeys(p for p in parts if p))
                append(row["id"], row["source"], row["author_key"], row["day"], body, row["url"],
                       row["kind"], row["root_id"], row["parent_id"], row["observed_at"])
    if path == ARCHIVE and "dcinside" in selected and DC_THREADS.exists():
        with closing(sqlite3.connect(DC_THREADS.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            for (payload,) in db.execute("SELECT payload FROM records ORDER BY published_at,id"):
                row = json.loads(payload)
                if row.get("deleted") or not row.get("published_at"):
                    continue
                day = datetime.fromisoformat(row["published_at"]).astimezone(KST).date().isoformat()
                append(row["record_id"], "dcinside", row.get("author_key"), day, row.get("text", ""), row["url"],
                       row["record_type"], row["root_post_id"], row.get("parent_id"), row.get("observed_at"))
    ad_roots = set(archived_ad_roots()) if path == ARCHIVE else set()
    def root_key(doc):
        info = provenance[doc[0]]
        context = info[3] if len(info) > 3 else {}
        root = context.get("rootId", doc[0])
        return info[0], root.removeprefix(info[0] + ":")
    for doc in documents:
        info = provenance[doc[0]]
        context = info[3] if len(info) > 3 else {}
        if context.get("recordType", "post") == "post" and disclosure(doc[3]):
            ad_roots.add(root_key(doc))
    excluded = [doc for doc in documents if disclosure(doc[3]) or root_key(doc) in ad_roots]
    excluded_ids = {doc[0] for doc in excluded}
    documents = [doc for doc in documents if doc[0] not in excluded_ids]
    if quality is not None:
        quality.update(excludedByDay=dict(Counter(d[2] for d in excluded)))
    documents.sort(key=lambda doc: (doc[2], doc[0]))
    return documents, provenance


def seed_forms(body):
    for match in HASHTAG.finditer(body):
        yield match.span(1), "해시태그"
    for match in TOKEN.finditer(body):
        term = STYLE_WORD.fullmatch(match[0])
        if term:
            yield (match.start(), match.start() + term.end("form")), "명명 표현"
    for match in SEPARATED_STYLE.finditer(body):
        if key(match["left"]) not in STOP:
            yield match.span("form"), "명명 표현"
    for match in DETAIL_PHRASE.finditer(body):
        left = key(match["left"])
        if (left not in STOP and left not in GENERIC_DETAIL_PREFIXES
                and not left.endswith(("의", "에", "라는", "같은", "스러운", "적인", "했던", "하는", "되는", "있는", "없는", "하여", "한"))
                and not match["form"].endswith(("진짜임", "가짜임"))
                and not left.isdecimal()):
            yield match.span("form"), "세부 속성 표현"
    for pattern in (NAMED, NAMED_QUOTE):
        for match in pattern.finditer(body):
            yield match.span("form"), "명명 표현"
    for match in NAME_AFTER_CUE.finditer(body):
        yield match.span("quoted" if match["quoted"] else "bare"), "명명 표현"


def phrase_forms(body, nouns):
    for match in PHRASE.finditer(body):
        if key(match["left"]) in nouns and allow_form(match["left"]):
            yield match.span("form"), "복합 표현"
    for match in PAIR.finditer(body):
        if key(match["left"]) in nouns and key(match["right"]) in nouns:
            yield match.span("form"), "복합 표현"


def excerpt(body, start, end):
    left, right = max(0, start - 58), min(len(body), end + 76)
    return body[left:right]


def mentions(body, seeds, nouns):
    """One exact attested character span per document and surface (prefer body over hashtag)."""
    body = mask_links(body)
    observed = {}
    for (start, end), kind in [*seed_forms(body), *phrase_forms(body, nouns)]:
        form = body[start:end]
        if allow_form(form):
            observed.setdefault(form, (start, end, kind))
    for token in TOKEN.finditer(body):
        if token.start() and body[token.start()-1] in "#@":
            continue
        word = token[0]
        form = word
        if key(form) not in seeds:
            form = next((word[:-len(p)] for p in PARTICLES
                         if word.endswith(p) and key(word[:-len(p)]) in seeds), "")
        if form and allow_form(form):
            prior = observed.get(form)
            if not prior or prior[2] == "해시태그":
                observed[form] = (token.start(), token.start() + len(form), "본문 표현")
    return observed


def rank_terms(before, current, min_authors, provenance, older=None):
    catalog = read_catalog()
    seeds = set()
    for _, _, _, body in chain(older or (), before, current):
        for (i, j), _ in seed_forms(mask_links(body)):
            if allow_form(body[i:j]):
                seeds.add(key(body[i:j]))
    nouns = set(catalog) | seeds
    terms = {}
    for ident, author, day, body in current:
        source_id, source_name, url = provenance[ident][:3]
        context = provenance[ident][3] if len(provenance[ident]) > 3 else {"recordType": "post", "rootId": ident}
        for form, (i, j, kind) in mentions(body, seeds, nouns).items():
            term = terms.setdefault(form, {"id": term_id(form), "label": form, "evidence": [],
                                           "previousDocuments": 0, "priorAuthors": set()})
            term["evidence"].append({
                "docId": ident, "authorId": author, "source": source_name, "sourceId": source_id, "date": day,
                "url": url, "form": form,
                "quote": excerpt(body, i, j), "kind": kind,
                **context,
            })
    for _, author, day, body in before:
        for form in mentions(body, seeds, nouns):
            if form in terms:
                terms[form]["previousDocuments"] += 1
                if older is not None:
                    terms[form].setdefault("firstPreviousDate", day)
                if author:
                    terms[form]["priorAuthors"].add(author)
    if older is not None:
        # Validate literal substring hits with the same boundaries and naming rules as
        # current evidence. Cache only matching documents during this read-only run.
        matched_forms = {}
        for form, item in terms.items():
            earliest = None
            for ident, _, day, body in older:
                if form not in body:
                    continue
                if ident not in matched_forms:
                    matched_forms[ident] = set(mentions(body, seeds, nouns))
                if form in matched_forms[ident]:
                    earliest = day
                    break
            item["seenBeforeComparison"] = earliest is not None
            item["observedBeforeSelection"] = earliest is not None or item["previousDocuments"] > 0
            item["earliestObservedDate"] = earliest or item.get("firstPreviousDate") or item["evidence"][0]["date"]
    for form, item in terms.items():
        docs = item["evidence"]
        # Inputs are chronological, but display the most recent documented usage first.
        docs.reverse()
        item["documents"] = len(docs)
        item["authors"] = len({e["authorId"] for e in docs if e["authorId"]})
        roots = Counter(e.get("rootId", e["docId"]) for e in docs)
        item["rootCount"] = len(roots)
        item["largestRootDocuments"] = max(roots.values(), default=0)
        item["adDisclosedDocuments"] = sum(bool(e.get("adDisclosed")) for e in docs)
        item["sourceCounts"] = dict(Counter(e["sourceId"] for e in docs))
        item["previousAuthors"] = len(item.pop("priorAuthors"))
        item["firstDate"], item["lastDate"] = docs[-1]["date"], docs[0]["date"]
        matches = catalog.get(key(form), {})
        item["dictionaryMatches"] = [{"id": cid, "label": label} for cid, label in sorted(matches.items())]
        item["hasNamingPattern"] = bool(STYLE_WORD.fullmatch(form) or SEPARATED_STYLE.fullmatch(form)
                                        or any(e["kind"] == "복합 표현" for e in docs))
        item["fashionFormCandidate"] = bool(item["hasNamingPattern"] or GARMENT_FORM.fullmatch(form)
            or any(e["kind"] in {"명명 표현", "세부 속성 표현"} for e in docs))
        item["eligible"] = not matches and item["authors"] >= min_authors and len(docs) >= min_authors and item["fashionFormCandidate"]
    return sorted(terms.values(), key=lambda t: (not t["eligible"], t["previousDocuments"] != 0,
                                                 not t["hasNamingPattern"], -t["authors"],
                                                 -t["documents"], t["label"]))


def build(path, through, min_authors, sources=None, community=COMMUNITY):
    previous, start, end = archive_period(path, through)
    return review_period(path, start, end, previous, min_authors, sources, community, history=False)


def build_range(path, start, end, min_authors=3, sources=None, community=COMMUNITY):
    """Review stored posts published through the cutoff on inclusive Korean dates."""
    if end < start:
        raise ValueError("종료일은 시작일 이후여야 합니다.")
    previous = start - timedelta(days=(end - start).days + 1)
    return review_period(path, start, end, previous, min_authors, sources, community, history=True)


def review_period(path, start, end, previous, min_authors, source_ids, community, history):
    first, last, previous = start.isoformat(), end.isoformat(), previous.isoformat()
    selected = selected_sources(source_ids, path)
    quality = {}
    documents, provenance = source_documents(path, community, selected, last, "0001-01-01" if history else previous, quality)
    older, before, current = [], [], []
    seen, duplicate = set(), Counter()
    for doc in documents:
        day, body = doc[2:]
        if day < previous:
            window, destination = "older", older
        elif day < first:
            window, destination = "previous", before
        else:
            window, destination = "current", current
        context = provenance[doc[0]][3] if len(provenance[doc[0]]) > 3 else {}
        # Equal short replies from separate records are not evidence of a repost.
        fingerprint = ("reply", doc[0]) if context.get("recordType") in {"comment", "reply"} else ("post", key(body))
        if fingerprint in seen:
            duplicate[window] += 1
            continue
        seen.add(fingerprint)
        destination.append(doc)
    ranked = rank_terms(before, current, min_authors, provenance, older if history else None) if current else []
    labels = [option["label"] for option in SOURCE_OPTIONS if option["id"] in selected]
    period_note = ("선택 기간과 직전 같은 일수를 비교합니다." if history else
                   "보관 스냅의 마지막 달을 기준으로 최근 12개월과 직전 12개월을 비교합니다.")
    return {"sources": {"options": SOURCE_OPTIONS, "selected": selected}, "meta": {
        "sourceLabel": ", ".join(labels) or "자료 선택 없음", "dateBasis": "published", "collectedAt": None,
        "firstDate": first, "lastDate": last,
        "previousFirstDate": previous, "previousLastDate": (start - timedelta(days=1)).isoformat(),
        "documentCount": len(current), "previousDocumentCount": len(before),
        "sourceDocumentCount": dict(Counter(provenance[d[0]][0] for d in current)),
        "recordTypeCount": dict(Counter((provenance[d[0]][3].get("recordType", "post")
            if len(provenance[d[0]]) > 3 else "post") for d in current)),
        "samplingTrack": "exploration", "comparableForTrend": False,
        "excludedCommercialDocuments": sum(v for k,v in quality.get("excludedByDay", {}).items() if first <= k <= last),
        "previousSourceDocumentCount": dict(Counter(provenance[d[0]][0] for d in before)),
        "knownAuthorCount": len({d[1] for d in current if d[1]}),
        "previousKnownAuthorCount": len({d[1] for d in before if d[1]}),
        "unknownAuthorDocuments": sum(not d[1] for d in current),
        "daysWithPosts": len({d[2] for d in current}), "previousDaysWithPosts": len({d[2] for d in before}),
        "latestPublishedDate": documents[-1][2] if documents else None, "latestPublishedInWindow": current[-1][2] if current else None,
        "historyFirstDate": documents[0][2] if documents else None, "historyDocumentCount": len(older),
        "minAuthors": min_authors, "minDocuments": min_authors, "eligibleCount": sum(t["eligible"] for t in ranked),
        "removedIdenticalDocuments": duplicate["current"], "previousRemovedIdenticalDocuments": duplicate["previous"],
        "selectionNote": (
            period_note + " 선택한 자료의 원문을 한국시간 게시일 기준으로 비교합니다. "
            "같은 게시글 본문은 조회 범위와 비교 이력 전체에서 가장 이른 한 건만 셉니다. 별도 댓글은 문장이 같다는 이유만으로 합치지 않습니다. 작성자 수는 출처별 식별 계정의 합입니다. "
            "등록된 이름과 별칭은 후보에서 제외합니다. 해시태그, 명명 표현, 구체적인 디테일과 조직을 가리키는 짧은 표현을 찾습니다. "
            "기본 목록은 패션 명명 패턴, 품목 복합어 또는 구체적 디테일 표현의 반복으로 좁힙니다. 나머지 표기는 전체 표현 검색에서 검토할 수 있습니다. "
            "탐색 표본의 반복 표현 후보이며, 같은 관측 범위의 분모가 검증되기 전에는 기간별 확산 신호로 판정하지 않습니다. "
            "광고나 협찬 표시 원문과 해당 원글의 댓글은 제외했습니다. 표시가 없는 글의 비광고 여부는 미확인입니다. "
            "한 원글에 몰린 반응을 확인해야 합니다. 수집되지 않은 자료는 반응 0건을 뜻하지 않습니다."
        ),
    }, "terms": ranked}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--through", help="마지막 달 YYYY-MM. 기본값은 수집된 가장 최근 글의 달")
    parser.add_argument("--min-authors", type=int, default=3)
    parser.add_argument("--start", type=date.fromisoformat, help="조회할 첫 게시일 (한국시간, 포함)")
    parser.add_argument("--end", type=date.fromisoformat, help="조회할 마지막 게시일 (한국시간, 포함)")
    parser.add_argument("--sources", help="사용할 자료 ID를 쉼표로 구분. 빈 문자열은 선택한 자료 없음")
    parser.add_argument("--stdout", action="store_true", help="로컬 JSON 파일 변경 없이 결과 JSON 출력")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.min_authors < 2:
        parser.error("반복 표현 후보의 작성자는 두 명 이상이어야 합니다.")
    if (args.start is None) != (args.end is None):
        parser.error("--start와 --end를 함께 지정하세요.")
    if args.start and (args.through or args.end < args.start):
        parser.error("올바른 시작일과 종료일을 지정하세요. --through는 연간 모드 전용입니다.")
    if args.start and not args.stdout and args.output == OUTPUT:
        parser.error("날짜별 결과는 --stdout 또는 별도 --output 경로를 지정하세요.")
    try:
        sources = selected_sources(args.sources.split(",") if args.sources else
                                   ([] if args.sources == "" else None), args.archive)
    except ValueError as error:
        parser.error(str(error))
    if args.sources is not None and not args.stdout and args.output == OUTPUT:
        parser.error("자료를 선택한 결과는 --stdout 또는 별도 --output 경로를 지정하세요.")
    payload = (build_range(args.archive, args.start, args.end, args.min_authors, sources) if args.start
               else build(args.archive, args.through, args.min_authors, sources))
    if args.stdout:
        sys.stdout.buffer.write(json.dumps(payload, ensure_ascii=False, separators=(",",":")).encode("utf-8"))
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, suffix=".tmp", mode="w", encoding="utf-8", delete=False) as fp:
        json.dump(payload, fp, ensure_ascii=False, separators=(",", ":"))
        temp = Path(fp.name)
    temp.replace(args.output)
    print(json.dumps(payload["meta"], ensure_ascii=True))


if __name__ == "__main__":
    main()
