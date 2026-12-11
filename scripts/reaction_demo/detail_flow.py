"""Aggregate saved model readings; never run inference in an HTTP request."""
import json
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache

import tag_study
import model_readings
from issue_flow import assess
from common import GROUPS, ITEMS, ROOT, VOCAB, features
from history import days, parse_window
from mentions import buckets
from tag_reader import MASK, embedded_item, lexicons, matches

ORDER = ("tops", "trousers", "outerwear")
RULES = json.loads((ROOT / "fashion_mvp/ontology.json").read_text(encoding="utf8"))["axis_rules"]
DETAILS = {k: v for k, v in VOCAB.items() if v["axis"] in RULES}


def display_hits(hits):
    # Repeated tags can point at the same quote; present that evidence once.
    return list({(h["item_id"], h["feature_id"], h["sentiment"], h["quote"]): h for h in hits}.values())


@lru_cache(maxsize=60000)
def lexical(text):
    """Same vocabulary/boundaries as the stored reader; no target attachment."""
    attrs, attr_pattern, items, item_pattern = lexicons()
    text = MASK.sub(lambda m: " " * len(m[0]), text)
    found = list(matches(text, attrs, attr_pattern))
    feature_ids = frozenset(k for ids, *_ in found for k in ids if k in DETAILS)
    item_ids = {k for ids, *_ in matches(text, items, item_pattern) for k in ids}
    for ids, term, *_ in found:
        item = embedded_item(term)
        if item:
            item_ids.add(item)
    return feature_ids, frozenset(i.partition(".")[0] for i in item_ids if i in ITEMS)


@lru_cache(maxsize=None)
def valid_link(item, feature):
    return item in ITEMS and feature in features(item) and bool(RULES.get(VOCAB[feature]["axis"], {}).get("relation"))


def analyze(start, end, source="observed", unit="day", selected="", group="", bucket_start="", offset=0, sentiment=""):
    if source not in ("observed", "synthetic", "synthetic_sample", "demo") or unit not in ("day", "week", "month"):
        raise ValueError("실측 또는 합성 자료와 집계 단위를 선택하세요.")
    if selected and selected not in DETAILS or group not in ("", *ORDER) or offset < 0:
        raise ValueError("디테일과 품목을 확인하세요.")
    if sentiment not in ("", "positive", "negative", "mention", "review"):
        raise ValueError("반응을 확인하세요.")
    start, end = parse_window(start, end)
    if str(end) > max(v["range"][1] for v in tag_study.manifest()["groups"].values()):
        raise ValueError("수집 종료일을 확인하세요.")
    periods = buckets(start, end, unit)
    if bucket_start and bucket_start not in {b["start"] for b in periods}:
        raise ValueError("조회 기간 안의 구간을 선택하세요.")
    original_records, model_coverage = model_readings.snapshot(source, start, end)
    records = {d: [r for r in rs if r["reading"]["status"] == "complete"] for d, rs in original_records.items()}
    bucket_of = {}
    for i, b in enumerate(periods):
        ds = days(date.fromisoformat(b["start"]), date.fromisoformat(b["end"]))
        b["coveredDays"] = sum(bool(records.get(d)) for d in ds)
        b["partial"] = b["coveredDays"] < b["days"]
        b["pending"] = sum(1 for d in ds for r in original_records.get(d, ()) if r["reading"]["status"] != "complete")
        b["partial"] = b["partial"] or bool(b["pending"])
        bucket_of.update(dict.fromkeys(ds, i))
    rows, seen = [], set()
    tagged = defaultdict(list)
    frequencies = defaultdict(Counter)
    for day, i in bucket_of.items():
        for row in records.get(day, ()):
            identity = row["provenance"], row["source"], row["record_id"]
            if identity in seen:
                continue
            seen.add(identity)
            rows.append((row, i))
            found = defaultdict(list)
            for h in row["hits"]:
                key = h["feature_id"]
                if key in DETAILS and valid_link(h["item_id"], key):
                    found[key].append(h)
            for key, hs in found.items():
                tagged[key].append((row, hs))
                frequencies[key][i] += 1
    keys = DETAILS.keys()
    ranking = [dict(id=k, label=VOCAB[k]["label"], groups=VOCAB[k]["groups"], count=sum(frequencies[k].values()),
                    series=[dict(count=frequencies[k][i] if b["coveredDays"] else None) for i, b in enumerate(periods)])
               for k in keys if frequencies[k] or k == selected]
    for entry in ranking:
        verdict = assess(start, end, original_records, tagged[entry["id"]], history=False)
        entry.update(issueState=verdict["status"], issueLabel=verdict["label"])
    ranking.sort(key=lambda r: (-r["count"], r["label"], r["id"]))
    selected = selected or (ranking[0]["id"] if ranking else "")
    groups = {g: dict(id=g, label=GROUPS[g], applicable=g in VOCAB.get(selected, {}).get("groups", []),
                     documents=0, keyword=0, linked=0, rejected=0, keywordOnly=0, linkedOnly=0,
                     denominator=0, authors=set(), positiveAuthors=set(), days=set(),
                     counts=Counter(positive=0, negative=0, mention=0, review=0),
                     series=[dict(count=0, keyword=0, linked=0, denominator=0, authors=set(), positiveAuthors=set(), days=set()) for _ in periods]) for g in ORDER}
    examples = []
    for row, i in rows:
        fs, lexical_groups = lexical(row["text"])
        raw = [h for h in row["hits"] if h["feature_id"] == selected]
        linked_groups = {h["item_id"].partition(".")[0] for h in raw} & set(ORDER)
        valid = [h for h in raw if valid_link(h["item_id"], selected)]
        valid_groups = {h["item_id"].partition(".")[0] for h in valid}
        baseline = set(lexical_groups) if selected in fs else set()
        # A zero means other originals about that garment were present that day.
        observed_groups = set(lexical_groups) | {h["item_id"].partition(".")[0] for h in row["hits"] if h["item_id"] in ITEMS}
        who = (row["source"].removesuffix("_comment"), row["author_key"]) if row.get("author_key") else None
        for g, result in groups.items():
            point = result["series"][i]
            if g in observed_groups:
                result["denominator"] += 1
                point["denominator"] += 1
                result["days"].add(row["day"])
                point["days"].add(row["day"])
            if g in baseline:
                result["keyword"] += 1
                point["keyword"] += 1
            if g in linked_groups:
                result["linked"] += 1
                point["linked"] += 1
            if g in valid_groups:
                hs = [h for h in valid if h["item_id"].partition(".")[0] == g]
                kinds = {h["sentiment"] for h in hs} - {"mention"} or {"mention"}
                result["counts"].update(kinds)
                result["documents"] += 1
                point["count"] += 1
                if who:
                    result["authors"].add(who)
                    point["authors"].add(who)
                if who and "positive" in kinds:
                    result["positiveAuthors"].add(who)
                    point["positiveAuthors"].add(who)
            result["keywordOnly"] += g in baseline - valid_groups
            result["linkedOnly"] += g in valid_groups - baseline
            result["rejected"] += g in linked_groups - valid_groups
        if baseline != valid_groups and len(examples) < 12:
            examples.append(dict(record_id=row["record_id"], source=row["source"], day=row["day"],
                                 provenance=row["provenance"], text=row["text"],
                                 keywordGroups=[g for g in ORDER if g in baseline],
                                 linkedGroups=[g for g in ORDER if g in valid_groups], opinions=display_hits(valid)))
    for result in groups.values():
        for field in ("authors", "positiveAuthors"):
            result[field] = len(result[field])
        result["coveredDays"] = len(result.pop("days"))
        result["share"] = result["documents"] / result["denominator"] if result["denominator"] else None
        result["processingComplete"] = model_coverage["processingComplete"]
        for point, b in zip(result["series"], periods):
            point["coveredDays"] = len(point.pop("days"))
            point["partial"] = point["coveredDays"] < b["days"] or bool(b["pending"])
            point["pending"] = b["pending"]
            point["status"] = "not_applicable" if not result["applicable"] else "observed" if point["coveredDays"] else "pending" if b["pending"] else "missing"
            for field in ("authors", "positiveAuthors"):
                point[field] = len(point[field])
            if point["status"] != "observed":
                point["count"] = None
            if not point["coveredDays"]:
                point["keyword"] = point["linked"] = None
    evidence = [(r, [h for h in hs if not group or h["item_id"].partition(".")[0] == group]) for r, hs in tagged.get(selected, [])]
    evidence = [(r, hs) for r, hs in evidence if hs]
    authors = [(set(), set()) for _ in periods]
    for r, hs in evidence:
        a, p = authors[bucket_of[date.fromisoformat(r["day"])]]
        who = r["source"].removesuffix("_comment"), r["author_key"]
        if r.get("author_key"):
            a.add(who)
        if r.get("author_key") and any(h["sentiment"] == "positive" for h in hs):
            p.add(who)
    # Designed reactions cannot substantiate an observed trend candidate.
    issue = None if source == 'demo' else assess(start, end, original_records, evidence)
    focus = next((b for b in periods if b["start"] == bucket_start), None)
    evidence = [(r, hs) for r, hs in evidence if not focus or focus["start"] <= r["day"] <= focus["end"]]
    evidence.sort(key=lambda e: (e[0]["day"], e[0]["source"], e[0]["record_id"]), reverse=True)
    profile = tag_study.reaction_profile(evidence, selected)
    if sentiment:
        evidence = [(r, [h for h in hs if h["sentiment"] == sentiment]) for r, hs in evidence
                    if sentiment in ({h["sentiment"] for h in hs} - {"mention"} or {"mention"})]
    page = [{**{k: r[k] for k in ("day", "source", "record_id", "provenance", "text", "reading")},
             "parentContext":r.get("parent_context", ""), "recordType":r.get("record_type", "post"),
             **hs[0], "opinions": display_hits(hs)} for r, hs in evidence[offset:offset + 40]]
    return dict(start=str(start), end=str(end), unit=unit, source=source, scope="all", group=group,
                documents=len(rows), coveredDays=sum(b["coveredDays"] for b in periods), length=len(bucket_of),
                buckets=periods, ranking=ranking, selected=selected, bucketStart=bucket_start,
                terms=[v[0] for v in profile["aliases"][:5]], evidenceCount=len(evidence), evidence=page,
                profile=profile, sentiment=sentiment, issueAssessment=issue,
                authorSeries=[dict(all=len(a), positive=len(p)) if (groups[group]["series"][i]["coveredDays"] if group else b["coveredDays"]) else None for i, ((a, p), b) in enumerate(zip(authors, periods))],
                groups=list(groups.values()), comparisonExamples=examples, modelCoverage=model_coverage,
                relation=RULES.get(VOCAB.get(selected, {}).get("axis"), {}).get("relation", ""),
                applicableGroups=VOCAB.get(selected, {}).get("groups", []))
