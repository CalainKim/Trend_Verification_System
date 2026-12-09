"""Source/panel-specific author shares with equal windows and honest missingness."""
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
import uuid

from .store import digest, dumps, stamp
from .reading import ensure_reading, version

POLICY = json.loads(Path(__file__).with_name("policy.json").read_text(encoding="utf-8"))
LABELS = {"new_expression": "미등록 표현", "new_observation": "새 관측", "rising": "급상승 후보",
          "resurging": "재상승 후보", "observation_only": "비교 자료 부족", "sparse": "근거 부족",
          "concentrated": "원글 집중", "count_only": "건수 증가", "stable": "증가 미확인",
          "decreased": "관측 감소", "sustained": "관측 유지", "missing": "관측 부족"}


def target_key(target):
    return digest({k: target.get(k) for k in ("kind", "itemId", "featureId", "expression", "productId")})[:24]


def panel_key(run):
    return run.get("panelKey") or digest({k: run.get(k) for k in
        ("source", "samplingTrack", "selectionRule", "sort", "scope", "collectorVersion", "provenance")})[:24]


def span(first, last):
    return dict(start=str(first), end=str(last))


def coverage(runs, first, last):
    covered = set()
    relevant = []
    for run in runs:
        lo, hi = run.get("coverageStart"), run.get("coverageEnd")
        if not lo or not hi:
            continue
        if hi < str(first) or lo > str(last):
            continue
        relevant.append(run["id"])
        if run["status"] == "complete" and run.get("coverageComplete") and not run.get("missing"):
            a, b = max(first, date.fromisoformat(lo)), min(last, date.fromisoformat(hi))
            covered.update(str(a + timedelta(days=i)) for i in range((b-a).days+1))
    days = (last-first).days + 1
    return dict(complete=len(covered) == days, coveredDays=len(covered), requiredDays=days,
                missingDays=[str(first+timedelta(days=i)) for i in range(days) if str(first+timedelta(days=i)) not in covered],
                collectionRunIds=relevant)


def aggregate(rows, target, first, last, runs):
    raw = [r for r in rows if str(first) <= r["day"] <= str(last)]
    excluded = Counter(r["excluded"] for r in raw if r.get("excluded"))
    eligible = [r for r in raw if not r.get("excluded")]
    pending = [r for r in eligible if r["reading"]["status"] not in {"complete", "no_candidate"}]
    complete = [r for r in eligible if r not in pending]
    # Features use authors discussing the same item as the denominator. Item
    # and unresolved-expression targets use the whole preselected source panel.
    item = target.get("itemId") if target["kind"] == "feature" else None
    denominator = [r for r in complete if not item or item == "unscoped" or any(
        h["target"].get("itemId") == item for h in r["reading"]["hits"])]
    who = lambda r: (r["source"], r["author_key"]) if r.get("author_key") else None
    authors = {who(r) for r in denominator if who(r)}
    key = target_key(target)
    selected = [(r, [h for h in r["reading"]["hits"] if target_key(h["target"]) == key]) for r in complete]
    selected = [(r, h) for r, h in selected if h]
    target_authors = {who(r) for r, _ in selected if who(r)}
    roots = Counter(r["root_id"] for r, _ in selected)
    product_sets = [{h["target"]["productId"] for h in r["reading"]["hits"] if h["target"].get("productId")} for r, _ in selected]
    products = Counter(p for ids in product_sets for p in ids)
    sentiment = {s: len({r["id"] for r, hits in selected if any(h["sentiment"] == s for h in hits)})
                 for s in ("positive", "negative", "mention")}
    evidences = [dict(documentId=r["id"], recordId=r["record_id"], source=r["source"],
                      authorKey=r.get("author_key"), rootId=r["root_id"], parentId=r.get("parent_id"),
                      publishedAt=r.get("published_at"), firstObservedAt=r["first_observed_at"],
                      date=r["day"], url=r.get("url"), provenance=r["provenance"],
                      timePrecision=r.get("time_precision"), backfill=r.get("backfill", False),
                      quote=h["quote"], term=h["term"], sentiment=h["sentiment"], basis=h["basis"])
                 for r, hits in selected for h in hits]
    cov = coverage(runs, first, last)
    return dict(**span(first, last), rawDocuments=len(raw), eligibleDocuments=len(eligible),
                observationState="missing" if not raw and not cov["complete"] else "observed" if selected else "observed_zero" if cov["complete"] else "not_seen_in_partial_sample",
                processedDocuments=len(complete), noCandidateDocuments=sum(r["reading"]["status"] == "no_candidate" for r in complete),
                pendingDocuments=len(pending), denominatorDocuments=len(denominator), denominatorAuthors=len(authors),
                unknownAuthorDocuments=sum(not r.get("author_key") for r in denominator),
                authorIdentificationRate=sum(bool(r.get("author_key")) for r in denominator)/len(denominator) if denominator else None,
                documents=len(selected), authors=len(target_authors), origins=len(roots),
                largestOriginShare=max(roots.values(), default=0)/len(selected) if selected else 0,
                originDistribution=dict(roots), productDistribution=dict(products),
                largestProductShare=max(products.values(), default=0)/len(selected) if selected else 0,
                unknownProductDocuments=sum(not ids for ids in product_sets),
                authorShare=len(target_authors)/len(authors) if authors else None,
                excluded=dict(excluded), coverage=cov, sentiments=sentiment, evidence=evidences)


def comparable(a, b, track, policy):
    reasons = []
    if track != "baseline":
        reasons.append("exploration_sample")
    for label, w in (("previous", a), ("current", b)):
        if not w["coverage"]["complete"]:
            reasons.append(label + "_collection_gap")
        if w["pendingDocuments"]:
            reasons.append(label + "_reading_incomplete")
        if w["denominatorAuthors"] < policy["minDenominatorAuthors"]:
            reasons.append(label + "_small_denominator")
        if w["authorIdentificationRate"] is None or w["authorIdentificationRate"] < policy["minAuthorIdentification"]:
            reasons.append(label + "_unknown_authors")
    if min(a["denominatorAuthors"], b["denominatorAuthors"]) > 0:
        ratio = b["denominatorAuthors"] / a["denominatorAuthors"]
        if max(ratio, 1/ratio) > policy["maxDenominatorRatio"]:
            reasons.append("denominator_shift")
    return reasons


def classify(target, older, before, current, track, policy):
    reasons = comparable(before, current, track, policy)
    comparable_change = not reasons
    delta = (current["authorShare"] - before["authorShare"]) if comparable_change else None
    ratio = (current["authorShare"] / before["authorShare"]) if comparable_change and before["authorShare"] else None
    change = dict(comparable=comparable_change, shareDelta=delta, shareRatio=ratio,
                  growthPercent=(ratio-1)*100 if ratio is not None else None,
                  previousZeroConfirmed=comparable_change and before["documents"] == 0)
    unregistered = target["kind"] == "expression" and not target.get("registeredConceptId")
    discovery = "unregistered_expression" if unregistered else "registered_target"
    if not current["documents"]:
        return "missing" if reasons else "decreased", reasons, change, discovery
    if not comparable_change:
        return "new_expression" if unregistered else "observation_only", reasons, change, discovery
    if current["documents"] < policy["minDocuments"] or current["authors"] < policy["minAuthors"]:
        return "new_expression" if unregistered else "sparse", ["minimum_evidence"] + reasons, change, discovery
    if current["largestOriginShare"] > policy["maxOriginShare"] or current["origins"] < policy["minOrigins"]:
        return "concentrated", ["origin_concentration"], change, discovery
    # A zero trough can be a resurgence, but only when an earlier comparable
    # window established the feature. Never display an infinite growth ratio.
    older_ok = not comparable(older, before, track, policy)
    rebound = older_ok and older["authors"] >= policy["minAuthors"] and older["authorShare"] > 0 and (
        before["authorShare"] <= older["authorShare"] * policy["resurgenceTroughRatio"])
    if rebound and delta >= policy["minShareIncrease"] and current["authors"] >= before["authors"] + policy["minAuthorIncrease"] and (
        ratio is None or ratio >= policy["shareRatio"]):
        return "resurging", [], change, discovery
    if before["documents"] == 0:
        return "new_expression" if unregistered else "new_observation", [], change, discovery
    if before["authors"] < policy["minPriorAuthors"]:
        return "sparse", ["sparse_previous_evidence"], change, discovery
    if delta >= policy["minShareIncrease"] and ratio >= policy["shareRatio"] and current["authors"] >= before["authors"] + policy["minAuthorIncrease"]:
        return "rising", [], change, discovery
    if delta <= -policy["minShareIncrease"]:
        return "decreased", [], change, discovery
    if current["documents"] > before["documents"]:
        return "count_only", [], change, discovery
    return "stable", [], change, discovery


def detect(store, start, end, provenance="observed", observed_cutoff=None, policy=None):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    width = (last-first).days+1
    if not 1 <= width <= 366 or provenance not in {"observed", "synthetic"}:
        raise ValueError("1~366일의 기간과 observed/synthetic 자료 구분을 지정하세요.")
    settings = dict(POLICY if policy is None else policy)
    issued = stamp()
    reader_version = version()
    detector_version = "discovery-detector-v1-" + digest(Path(__file__).read_text(encoding="utf-8"))[:16]
    cutoff = observed_cutoff or issued
    pfirst, plast = first-timedelta(days=width), first-timedelta(days=1)
    ofirst, olast = pfirst-timedelta(days=width), pfirst-timedelta(days=1)
    all_rows = store.read_documents(provenance, cutoff)
    records = {r["id"]: r for r in all_rows if r["day"] <= str(last)}
    runs = [r for r in store.runs() if r.get("provenance", "observed") == provenance and r["startedAt"] <= cutoff]
    panels = defaultdict(list)
    for run in runs:
        panels[panel_key(run)].append(run)
    candidates = []
    audits = []
    for panel, batches in panels.items():
        ids = {r[0] for b in batches for r in store.db.execute("SELECT document_id FROM run_documents WHERE run_id=?", (b["id"],))}
        # Keep the latest available version per native original. All older
        # revisions remain in the ledger and published event evidence.
        latest = {}
        for ident in ids:
            if ident in records:
                r = records[ident]
                prev = latest.get(r["source_key"])
                if not prev or (r["first_observed_at"], r["id"]) > (prev["first_observed_at"], prev["id"]):
                    latest[r["source_key"]] = r
        rows = [dict(r) for r in latest.values()]
        rows.sort(key=lambda r: (r["day"], r["first_observed_at"], r["id"]))
        for r in rows:
            r["reading"] = ensure_reading(store, r)
        ad_roots = {r["root_id"] for r in rows if r["record_type"] == "post" and r["reading"].get("disclosed")}
        seen = {}
        for r in rows:
            norm = " ".join(r["text"].casefold().split())
            # Short equal replies may be independent reactions. Full posts or
            # long copied replies are conservative repost suspects.
            fp = digest(norm) if r["record_type"] == "post" or len(norm) >= 80 else None
            r["excluded"] = ("deleted_or_empty" if r.get("deleted") or not norm else
                "advertisement" if r["reading"].get("disclosed") or r["root_id"] in ad_roots else
                "repost" if r.get("duplicate_of") or (fp and fp in seen) else "")
            if fp:
                if fp in seen:
                    r["duplicate_of"] = seen[fp]
                else:
                    seen[fp] = r["id"]
        track = batches[0]["samplingTrack"]
        targets = {target_key(h["target"]): h["target"] for r in rows if str(ofirst) <= r["day"] <= str(last)
                   and not r["excluded"] for h in r["reading"]["hits"]}
        # Include previously issued targets even after all mentions disappear.
        for state in store.db.execute("SELECT payload FROM signal_state"):
            state = json.loads(state[0])
            if state["candidate"]["panelId"] == panel and state["candidate"]["provenance"] == provenance:
                t = state["candidate"]["target"]
                targets[target_key(t)] = t
        audits.append(dict(panelId=panel, source=batches[0]["source"], samplingTrack=track,
                           records=len(rows), undated=sum(not r["day"] for r in rows),
                           excluded=dict(Counter(r["excluded"] for r in rows if r["excluded"])),
                           collectionRunIds=[b["id"] for b in batches]))
        for target in targets.values():
            older = aggregate(rows, target, ofirst, olast, batches)
            before = aggregate(rows, target, pfirst, plast, batches)
            current = aggregate(rows, target, first, last, batches)
            signal_id = "signal-" + digest([provenance, panel, target_key(target), width, settings])[:24]
            prior_state = store.db.execute("SELECT payload FROM signal_state WHERE id=?", (signal_id,)).fetchone()
            state = json.loads(prior_state[0]) if prior_state else None
            if not current["documents"] and not state:
                continue
            status, reasons, change, discovery = classify(target, older, before, current, track, settings)
            if state and status == "stable" and change["comparable"] and state["candidate"]["status"] in {"rising", "resurging", "new_observation", "sustained"} and current["authors"] >= settings["minAuthors"]:
                status = "sustained"
            next_start, next_end = last+timedelta(days=1), last+timedelta(days=width)
            candidate = dict(signalId=signal_id, panelId=panel, source=batches[0]["source"],
                samplingTrack=track, provenance=provenance, target=target, status=status, label=LABELS[status],
                discoveryKind=discovery, reasons=reasons, change=change, previous=before, current=current, older=older,
                readingVersion=reader_version, detectorVersion=detector_version, policyVersion=settings["version"], reviewStatus=state.get("reviewStatus", "unreviewed") if state else "unreviewed",
                followup=dict(status="pending", start=str(next_start), end=str(next_end)),
                expressionReview=dict(required=True, label=target["label"], evidence=current["evidence"],
                                      url="/app/signals/#review") if target["kind"] == "expression" else None,
                scopeNote="확보한 출처와 표본 범위의 관측입니다. 시장 전체의 유행이나 인과적 전파를 뜻하지 않습니다.")
            if state and first >= date.fromisoformat(state["candidate"]["current"]["end"])+timedelta(days=1):
                candidate["followupOf"] = dict(issuedAt=state["firstIssuedAt"],
                    status="observed" if change["comparable"] else "collection_or_reading_gap", outcome=status)
            elif state and state["candidate"]["current"]["start"] == str(first) and state["candidate"]["current"]["end"] == str(last) and state["candidate"].get("followupOf"):
                candidate["followupOf"] = state["candidate"]["followupOf"]
            candidates.append(candidate)
    priority = {s: i for i, s in enumerate(("rising", "resurging", "new_observation", "new_expression", "concentrated", "observation_only", "sparse", "sustained", "decreased", "missing", "count_only", "stable"))}
    candidates.sort(key=lambda c: (priority[c["status"]], -c["current"]["authors"], c["signalId"]))
    for i, c in enumerate(candidates):
        c["reviewRank"] = i+1
        c["withinReviewBudget"] = i < settings["reviewLimit"]
    result = dict(id="detection-"+uuid.uuid4().hex, issuedAt=issued, dataCutoff=str(last), observedCutoff=cutoff,
                  provenance=provenance, windowDays=width, current=span(first,last), previous=span(pfirst,plast),
                  detectorVersion=detector_version,
                  older=span(ofirst,olast), policy=settings, candidates=candidates, panels=audits,
                  readerMethod="literal_ontology_and_naming_rules", candidateCount=len(candidates),
                  performanceClaim=None, status="complete")
    if version() != reader_version:
        raise ValueError("판독 도중 사전 또는 판독기가 변경됐습니다. 같은 버전으로 다시 실행하세요.")
    # Serialize state updates, immutable event append and run snapshot together.
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        for c in candidates:
            prior = store.db.execute("SELECT fingerprint,payload FROM signal_state WHERE id=?", (c["signalId"],)).fetchone()
            old = json.loads(prior["payload"]) if prior else None
            if old and c["current"]["end"] < old["candidate"]["current"]["end"]:
                # Historical replays are preserved in detection_runs, but may
                # not roll the live signal state back to an older cutoff.
                continue
            body = {k: v for k, v in c.items() if k not in {"reviewRank", "withinReviewBudget", "reviewStatus"}}
            fp = digest(body)
            if prior and fp == prior["fingerprint"]:
                continue
            if not old and c["status"] in {"stable", "count_only", "decreased", "missing"}:
                continue
            event = store.event(c["signalId"], "observation_updated" if old else "candidate_created",
                                dict(candidate=c, detectionRunId=result["id"], dataCutoff=str(last),
                                     observedCutoff=cutoff, provenance=provenance), issued)
            state = dict(candidate=c, firstIssuedAt=old["firstIssuedAt"] if old else issued,
                         reviewStatus=old.get("reviewStatus", "unreviewed") if old else "unreviewed",
                         lastEventCursor=event["cursor"])
            store.db.execute("INSERT OR REPLACE INTO signal_state VALUES(?,?,?)", (c["signalId"], fp, dumps(state)))
        store.db.execute("INSERT INTO detection_runs VALUES(?,?,?)", (result["id"], issued, dumps(result)))
    return result


def review(store, signal_id, status, reason):
    if status not in {"watching", "held", "dismissed"} or not isinstance(reason, str) or not reason.strip():
        raise ValueError("관찰/보류/제외 상태와 검토 이유가 필요합니다.")
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        row = store.db.execute("SELECT payload FROM signal_state WHERE id=?", (signal_id,)).fetchone()
        if not row:
            raise KeyError(signal_id)
        state = json.loads(row[0])
        state["reviewStatus"] = status
        state["candidate"]["reviewStatus"] = status
        event = store.event(signal_id, "review_updated", dict(provenance=state["candidate"]["provenance"],
                status=status, reason=reason.strip(), candidate=state["candidate"], dataCutoff=state["candidate"]["current"]["end"]))
        store.db.execute("UPDATE signal_state SET payload=? WHERE id=?", (dumps(state), signal_id))
    return event
