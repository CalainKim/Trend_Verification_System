"""Compare equal-length KST publication windows over observed and simulated documents."""
import csv
import hashlib
import heapq
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import lru_cache

from common import SCOPES, STUDY, feature_name, features, in_scope

DAY = timedelta(days=1)


@lru_cache(maxsize=1)
def corpus():
    by_day = defaultdict(list)
    coverage = defaultdict(set)
    totals = Counter()
    with (STUDY / "패션언급_통합.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["provenance"], date.fromisoformat(row["day"])
            by_day[key].append(row)
            coverage[key].add(row.get("sim_channel") or row["source"])
            totals[key[0]] += 1
    # Keep the full simulation available alongside the fixed 15,000-document demo.
    synthetic = (r for (source, _), rows in by_day.items() if source == "synthetic" for r in rows)
    sample = heapq.nsmallest(15_000, synthetic, key=lambda r: hashlib.sha256(
        (r["source"] + "/" + r["record_id"]).encode()).digest())
    for row in sample:
        key = "synthetic_sample", date.fromisoformat(row["day"])
        by_day[key].append(row)
        coverage[key].add(row.get("sim_channel") or row["source"])
    manifest = json.loads((STUDY / "manifest.json").read_text(encoding="utf8"))
    return by_day, coverage, totals, manifest


def days(start, end):
    return [start + i * DAY for i in range((end - start).days + 1)]


def parse_window(start, end):
    start, end = date.fromisoformat(start), date.fromisoformat(end)
    if start > end or (end - start).days > 3660 or start.toordinal() <= (end - start).days + 1:
        raise ValueError("조회할 날짜 범위를 확인하세요.")
    return start, end


def population(rows):
    authors = set()
    reactions = defaultdict(set)
    for r in rows:
        author = r["source"], r["author_key"]
        authors.add(author)
        if r["evidence_kind"] == "feature_praise":
            reactions[r["feature_id"]].add(author)
    return authors, reactions


def analyze(start, end, scope, source, selected="", day="", offset=0):
    by_day, coverage, _, manifest = corpus()
    allowed = features(scope)
    if scope not in SCOPES or source not in ("observed", "synthetic_sample", "synthetic") or (selected and selected not in allowed):
        raise ValueError("품목과 자료 선택을 확인하세요.")
    start, end = parse_window(start, end)
    if day and not start <= date.fromisoformat(day) <= end:
        raise ValueError("선택한 기간 안의 날짜를 선택하세요.")
    if offset < 0:
        raise ValueError("원문 위치를 확인하세요.")
    period = days(start, end)
    prior = days(start - len(period) * DAY, start - DAY)

    def scoped(d):
        return (r for r in by_day.get((source, d), ()) if in_scope(r["item_id"], scope))

    def coverage_of(window):
        observed = [coverage[(source, d)] for d in window if (source, d) in coverage]
        return len(observed), set().union(*observed)

    current_days, channels = coverage_of(period)
    prior_days, prior_channels = coverage_of(prior)
    rows = [r for d in period for r in scoped(d)]
    authors, current = population(rows)
    former_authors, previous = population(r for d in prior for r in scoped(d))
    partial = (source == "observed" and manifest["cutoff_partial"] and
               prior[0].isoformat() <= manifest["sample_range"][0] <= end.isoformat())
    comparable = bool(current_days == prior_days == len(period) and channels == prior_channels
                      and authors and former_authors and not partial)
    keys = (current.keys() | previous.keys()) & allowed.keys()
    if selected:
        keys.add(selected)
    if not keys and allowed:
        keys.add("trousers.leg_shape.straight" if "trousers.leg_shape.straight" in allowed else next(iter(allowed)))
    ranking = []
    for key in keys:
        now = len(current[key]) if current_days else None
        before = len(previous[key]) if prior_days else None
        delta = now - before if now is not None and before is not None else None
        expanding = comparable and delta > 0 and now >= 2 and now * len(former_authors) > before * len(authors)
        ranking.append(dict(id=key, label=feature_name(key), now=now, before=before, delta=delta, expanding=expanding))
    ranking.sort(key=lambda r: (r["delta"] is None, -(r["delta"] or 0), -(r["now"] or 0), r["id"]))
    selected = selected or (ranking[0]["id"] if ranking else "")
    series = []
    prev_count = None
    for d in [start - DAY, *period]:
        count = len(population(scoped(d))[1][selected]) if (source, d) in coverage else None
        if d >= start:
            delta = count - prev_count if count is not None and prev_count is not None else None
            series.append(dict(day=d.isoformat(), count=count, delta=delta))
        prev_count = count
    evidence = [r for r in rows if r["evidence_kind"] == "feature_praise" and r["feature_id"] == selected]
    terms = [term for term, _ in Counter(r["term"] for r in evidence).most_common(5)]
    evidence = sorted((r for r in evidence if not day or r["day"] == day),
                      key=lambda r: (r["published_at"], r["source"], r["record_id"]), reverse=True)
    fields = ("day", "source", "record_id", "term", "quote", "url", "item_id")
    return dict(start=str(start), end=str(end), previousStart=str(prior[0]), previousEnd=str(prior[-1]),
                currentDays=current_days, priorDays=prior_days, length=len(period), comparable=comparable,
                population=len(authors), previousPopulation=len(former_authors),
                ranking=ranking, selected=selected, series=series, terms=terms, evidenceCount=len(evidence),
                evidence=[{k: r[k] for k in fields} for r in evidence[offset:offset + 40]])
