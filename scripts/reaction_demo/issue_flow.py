"""Transparent issue-candidate checks over past-only, equal-length subwindows.

These are prototype screening rules, not calibrated probabilities or a claim of
market-wide growth. Denominators are the collected, model-read detail candidates.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from math import ceil

POLICY = dict(min_documents=5, min_authors=3, min_origins=3, min_baseline=2,
              count_ratio=1.5, share_ratio=1.25, author_increase=2, max_origin_share=.6)


def assess(start, end, originals, evidence, history=True):
    length = (end - start).days + 1
    width = min(7, length // 2)
    exploratory = any(r.get("sampling_track") == "exploration" for batch in originals.values() for r in batch)
    if width < 3:
        return dict(status="short_period", label="판정 기간 부족", reason="최소 6일을 선택해 같은 길이의 앞뒤 구간을 비교합니다.", events=[], policy=POLICY)
    daily = defaultdict(list)
    for row, hits in evidence:
        confirmed = [h for h in hits if h["sentiment"] in {"positive", "negative", "mention"}
                     and h.get("basis") != "착장 상품 태그"]
        if confirmed:
            daily[row["day"]].append((row, confirmed))

    def window(a, b):
        result = dict(start=str(a), end=str(b), documents=0, denominator=0, coveredDays=0, pending=0,
                      authors=set(), origins=Counter(), sources=set(), panelSources=set(), groups=defaultdict(set), unknownAuthors=0)
        seen = set()
        for offset in range((b-a).days + 1):
            day = a + timedelta(days=offset)
            rows = originals.get(day, [])
            complete = [r for r in rows if r["reading"]["status"] == "complete"]
            result["denominator"] += len({(r["source"], r["record_id"]) for r in complete})
            result["panelSources"].update(r["source"].removesuffix("_comment") for r in complete)
            result["coveredDays"] += bool(complete)
            result["pending"] += len(rows) - len(complete)
            for row, hits in daily.get(str(day), []):
                identity = row["source"], row["record_id"]
                if identity in seen:
                    continue
                seen.add(identity)
                source = row["source"].removesuffix("_comment")
                who = (source, row["author_key"]) if row.get("author_key") else None
                result["documents"] += 1
                result["sources"].add(source)
                result["origins"][source, row["origin_id"]] += 1
                if who:
                    result["authors"].add(who)
                    for h in hits:
                        result["groups"][h["item_id"].split(".")[0]].add(who)
                else:
                    result["unknownAuthors"] += 1
        result["groups"] = sorted(g for g, authors in result["groups"].items() if len(authors) >= 2)
        result["authors"] = len(result["authors"])
        result["largestOriginShare"] = max(result["origins"].values(), default=0) / max(1, result["documents"])
        result["origins"] = len(result["origins"])
        result["sources"] = sorted(result["sources"])
        result["panelSources"] = sorted(result["panelSources"])
        result["share"] = result["documents"] / result["denominator"] if result["denominator"] else None
        return result

    def judge(a, b):
        if exploratory:
            return "sampling_unverified", "수집 범위 검증 필요", "탐색 표본입니다. 같은 출처와 품목의 비교 가능한 작성자 분모가 검증되지 않아 관측 건수만 표시합니다."
        if a["pending"] or b["pending"]:
            return "pending", "판독 중", "비교 구간의 모델 판독이 완료되면 상승 여부를 판정합니다."
        if min(a["coveredDays"], b["coveredDays"]) < ceil(width * .7):
            return "coverage", "자료 부족", "양쪽 구간에 수집된 날짜가 충분하지 않습니다."
        if b["documents"] < POLICY["min_documents"] or b["authors"] < POLICY["min_authors"]:
            return "sparse", "자료 부족", "최근 구간에 확인된 특징 원문 5건과 식별 가능한 작성자 3명이 필요합니다."
        if b["largestOriginShare"] > POLICY["max_origin_share"] or b["origins"] < POLICY["min_origins"]:
            return "concentrated", "한정된 글에 집중", "댓글 수가 늘었더라도 서로 다른 글로 퍼진 근거가 부족합니다."
        if a["documents"] < POLICY["min_baseline"]:
            return "new_observation", "새 관측", "이전 구간의 원문이 2건 미만이어서 상승률 판정을 보류합니다."
        count_up = b["documents"] >= a["documents"] * POLICY["count_ratio"]
        share_up = b["share"] is not None and a["share"] is not None and b["share"] >= a["share"] * POLICY["share_ratio"]
        authors_up = b["authors"] >= a["authors"] + POLICY["author_increase"]
        if count_up and share_up and authors_up:
            newly_sampled = set(b["panelSources"]) - set(a["panelSources"])
            if newly_sampled & set(b["sources"]):
                return "source_shift", "수집 출처 변화", "최근 구간에만 수집된 출처가 포함되어 같은 출처의 증가인지 추가 확인이 필요합니다."
            return "rising", "상승 후보", "원문 수, 판독 후보 중 비중, 식별 작성자가 함께 증가했습니다."
        if b["documents"] > a["documents"]:
            return "count_only", "건수 증가", "원문 수는 늘었지만 비중과 작성자의 동반 증가 기준은 충족하지 않았습니다."
        return "stable", "상승 미확인", "비교 구간에서 상승 후보 기준을 충족하지 않았습니다."

    events = []
    latest = None
    for offset in (range(width * 2 - 1, length) if history else [length - 1]):
        at = start + timedelta(days=offset)
        a = window(at - timedelta(days=width * 2 - 1), at - timedelta(days=width))
        b = window(at - timedelta(days=width - 1), at)
        status, label, reason = judge(a, b)
        latest = dict(status=status, label=label, reason=reason, prior=a, recent=b, windowDays=width)
        if status == "rising":
            events.append(dict(day=str(at), documents=b["documents"], authors=b["authors"], groups=b["groups"]))
    points = []
    if history:
        for offset in range(length):
            day = start + timedelta(days=offset)
            source_rows = originals.get(day, [])
            complete = [r for r in source_rows if r["reading"]["status"] == "complete"]
            points.append(dict(day=str(day), count=len({(r["source"], r["record_id"]) for r, _ in daily.get(str(day), [])}) if complete else None,
                               pending=len(source_rows)-len(complete)))
    return dict(**latest, events=events, points=points, policy=POLICY,
                spreadGroups=sorted(set(latest["recent"]["groups"]) - set(latest["prior"]["groups"])),
                denominatorLabel="수집되어 판독 완료된 태그 포함 원문")
