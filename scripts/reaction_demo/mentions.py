"""Item-scoped, sentiment-independent document mentions in the retained corpus.

Matching is deliberately conservative: a registered spelling must resolve to one
applicable leaf. The stored praise decision is never used as a mention filter.
"""
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

import history
from common import GROUPS, SCOPES, VOCAB, features, in_scope
from tag_reader import extract, normalized

KST = timezone(timedelta(hours=9))
DAY = timedelta(days=1)
SOURCES = ("observed", "synthetic_sample", "synthetic")


def metadata():
    rows, _, totals, _ = history.corpus()
    counts = dict(totals, synthetic_sample=sum(len(v) for (s, _), v in rows.items() if s == "synthetic_sample"))
    last_days = {source: str(max(d for (kind, d) in rows if kind == source)) for source in SOURCES}
    return dict(totals=counts, lastDays=last_days, groups=GROUPS, scopes=SCOPES)


def publication_day(row):
    stamp = row.get("published_at", "")
    try:
        dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        return (dt.replace(tzinfo=KST) if dt.tzinfo is None else dt.astimezone(KST)).date()
    except ValueError:
        return date.fromisoformat(row["day"])


@lru_cache(maxsize=3)
def index(source):
    by_day, _, _, _ = history.corpus()
    raw = [r for (kind, _), rows in by_day.items() if kind == source for r in rows]
    raw.sort(key=lambda r: (publication_day(r), r.get("published_at", ""), r["source"], r["record_id"]))
    result, covered = defaultdict(list), set()
    seen_ids, seen_urls, seen_text = set(), set(), set()
    for row in raw:
        day = publication_day(row)
        covered.add(day)
        body = row.get("text") or row.get("quote", "")
        identity = row["source"], row["record_id"]
        url = row.get("url", "").strip()
        # Identical wording from different people is still different evidence.
        # A known author's repeated copy is a repost; thread/origin IDs are not
        # document IDs because independent comments can share the same thread.
        fingerprint = (row["source"], row["author_key"], normalized(body)) if row.get("author_key") and body else None
        duplicate = identity in seen_ids or (url and url in seen_urls) or (fingerprint and fingerprint in seen_text)
        seen_ids.add(identity)
        if url:
            seen_urls.add(url)
        if fingerprint:
            seen_text.add(fingerprint)
        if duplicate:
            continue
        hits = extract(body, row["item_id"])
        result[day].append(dict(row, day=str(day), hits=hits, identity=identity))
    return result, covered


def buckets(start, end, unit):
    result, current = [], start
    while current <= end:
        if unit == "day":
            nominal_start = nominal_end = current
        elif unit == "week":
            nominal_start = current - current.weekday() * DAY
            nominal_end = nominal_start + 6 * DAY
        else:
            nominal_start = current.replace(day=1)
            # December 9999 can be queried without overflowing the date type.
            nominal_end = date.max if current.year == 9999 and current.month == 12 else (
                date(current.year + (current.month == 12), current.month % 12 + 1, 1) - DAY)
        last = min(end, nominal_end)
        result.append(dict(start=str(current), end=str(last), days=(last - current).days + 1,
                           clipped=current != nominal_start or last != nominal_end))
        if last == end:
            break
        current = last + DAY
    return result


def analyze(start, end, scope, source, unit="day", selected="", bucket_start="", offset=0):
    if scope not in SCOPES or source not in SOURCES or unit not in ("day", "week", "month") or offset < 0:
        raise ValueError("품목, 자료, 집계 단위를 확인하세요.")
    if selected and selected not in features(scope):
        raise ValueError("선택한 품목의 속성을 확인하세요.")
    start, end = history.parse_window(start, end)
    if end > datetime.now(KST).date():
        raise ValueError("오늘 이후의 게시일은 조회할 수 없습니다.")
    periods = buckets(start, end, unit)
    if bucket_start and (not selected or bucket_start not in {b["start"] for b in periods}):
        raise ValueError("선택한 기간 안의 점을 선택하세요.")
    records, covered = index(source)
    _, _, _, manifest = history.corpus()
    partial_day = manifest.get("sample_range", [""])[0] if source == "observed" and manifest.get("cutoff_partial") else ""
    for b in periods:
        first, last = date.fromisoformat(b["start"]), date.fromisoformat(b["end"])
        b["coveredDays"] = sum(d in covered for d in history.days(first, last))
        b["partial"] = b["coveredDays"] < b["days"] or first.isoformat() <= partial_day <= last.isoformat()

    documents, hits_by_feature = set(), defaultdict(dict)
    for d in history.days(start, end):
        for row in records.get(d, ()):
            relevant = [h for h in row["hits"] if in_scope(h["item_id"], scope)]
            if in_scope(row["item_id"], scope) or relevant:
                documents.add(row["identity"])
            for hit in relevant:
                hits_by_feature[hit["feature_id"]].setdefault(row["identity"], dict(row, **hit))
    ranking = []
    for key, evidence in hits_by_feature.items():
        daily = Counter(r["day"] for r in evidence.values())
        series = [dict(count=sum(n for day, n in daily.items() if b["start"] <= day <= b["end"])
                       if b["coveredDays"] else None) for b in periods]
        ranking.append(dict(id=key, label=VOCAB[key]["label"], count=len(evidence), series=series))
    ranking.sort(key=lambda r: (-r["count"], unicodedata.normalize("NFKC", r["label"]), r["id"]))
    selected = selected if selected in hits_by_feature else (ranking[0]["id"] if ranking and not selected else "")
    evidence = list(hits_by_feature.get(selected, {}).values())
    terms = [term for term, _ in Counter(r["term"] for r in evidence).most_common(5)]
    selected_period = next((b for b in periods if b["start"] == bucket_start), None)
    if selected_period:
        evidence = [r for r in evidence if selected_period["start"] <= r["day"] <= selected_period["end"]]
    evidence.sort(key=lambda r: (r["day"], r.get("published_at", ""), r["source"], r["record_id"]), reverse=True)
    fields = ("day", "source", "record_id", "term", "quote", "url", "item_id")
    return dict(start=str(start), end=str(end), unit=unit, scope=scope, source=source,
                documents=len(documents), coveredDays=sum(b["coveredDays"] for b in periods),
                length=(end - start).days + 1, buckets=periods, ranking=ranking, selected=selected,
                bucketStart=bucket_start, terms=terms, evidenceCount=len(evidence),
                evidence=[{k: r.get(k, "") for k in fields} for r in evidence[offset:offset + 40]])
