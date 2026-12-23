"""Versioned, resumable local model readings. HTTP handlers only read this store.

The old tag corpus supplies target candidates, never sentiment labels. A reading
keeps the original, exact quote offsets, BERT spans and all Kanana decisions.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from common import ROOT, ITEMS, VOCAB, features

sys.path.insert(0, str(ROOT / "fashion_observations/sns_pilot"))
from original_models import (Models, SENTIMENT_VERSION, KANANA_VERSION, INSTRUCTION,
                             NEGATIVE_INSTRUCTION, LINK_INSTRUCTION)

DB = Path(os.environ.get("REACTION_READINGS_DB", ROOT / "private/local_demo/model_readings.sqlite3"))
POLICY = "target-reactions-v3"
PROMPTS = hashlib.sha256((INSTRUCTION + NEGATIVE_INSTRUCTION + LINK_INSTRUCTION).encode()).hexdigest()
ONTOLOGY = hashlib.sha256((ROOT / "fashion_mvp/ontology.json").read_bytes() +
                         (ROOT / "fashion_mvp/collection_export/vocabulary.json").read_bytes()).hexdigest()
VERSION = hashlib.sha256((POLICY + PROMPTS + ONTOLOGY + SENTIMENT_VERSION + KANANA_VERSION).encode()).hexdigest()
LEGACY_CACHE = hashlib.sha256(("target-reactions-v1" + PROMPTS + ONTOLOGY + SENTIMENT_VERSION + KANANA_VERSION).encode()).hexdigest()
MODELS = dict(sentiment=SENTIMENT_VERSION, kanana=KANANA_VERSION, policy=POLICY,
              prompts=PROMPTS, ontology=ONTOLOGY, version=VERSION)
ALLOWED = {item: frozenset(features(item)) for item in ITEMS}
PROFILE = ROOT / "private/local_demo/reader-profile.json"


def configure(mode):
    global MODE, POLICY, VERSION, MODELS
    if mode not in {"dual", "fast"}:
        raise ValueError("판독 방식은 dual 또는 fast입니다.")
    MODE = mode
    POLICY = "bert-ontology-fast-v1" if mode == "fast" else "target-reactions-v3"
    VERSION = hashlib.sha256((POLICY + ONTOLOGY + SENTIMENT_VERSION if mode == "fast" else
                              POLICY + PROMPTS + ONTOLOGY + SENTIMENT_VERSION + KANANA_VERSION).encode()).hexdigest()
    MODELS = dict(mode=mode, sentiment=SENTIMENT_VERSION, kanana=None if mode == "fast" else KANANA_VERSION,
                  policy=POLICY, prompts=None if mode == "fast" else PROMPTS, ontology=ONTOLOGY, version=VERSION)


configure(os.environ.get("REACTION_READER_MODE") or
          (json.loads(PROFILE.read_text(encoding="utf-8"))["mode"] if PROFILE.exists() else "dual"))


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS readings (
        key TEXT PRIMARY KEY, version TEXT NOT NULL, provenance TEXT NOT NULL,
        source TEXT NOT NULL, record_id TEXT NOT NULL, day TEXT NOT NULL,
        status TEXT NOT NULL, input_json TEXT NOT NULL, result_json TEXT,
        error TEXT, updated_at TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 0)""")
    db.execute("CREATE INDEX IF NOT EXISTS reading_queue ON readings(version,status,priority,day)")
    db.execute("CREATE INDEX IF NOT EXISTS reading_source_version ON readings(source,record_id,version)")
    db.execute("CREATE TABLE IF NOT EXISTS inference (key TEXT PRIMARY KEY, result TEXT NOT NULL)")
    try:
        yield db
        db.commit()
    finally:
        db.close()


def candidates(row):
    """Strip every historical sentiment label; require verbatim evidence."""
    found = {}
    for h in row["hits"]:
        item, feature, quote = h["item_id"], h["feature_id"], h["quote"]
        if item not in ITEMS or feature not in ALLOWED[item] or not quote or not h["term"] or h["term"] not in quote:
            continue
        start = row["text"].find(quote)
        if start < 0:
            continue
        key = item, feature, start, start + len(quote)
        found[key] = dict(item_id=item, feature_id=feature, quote=quote, start=start,
                          end=start + len(quote), term=h["term"], basis=h["basis"])
    return sorted(found.values(), key=lambda h: (h["start"], h["item_id"], h["feature_id"]))


def identity(row):
    payload = dict(provenance=row["provenance"], source=row["source"], record_id=row["record_id"],
                   text=row["text"], day=row["day"], candidates=candidates(row), version=VERSION)
    if row.get("parent_context"):
        payload["parent_context"] = row["parent_context"]
    return hashlib.sha256(encoded(payload).encode()).hexdigest()


def enqueue(source, start, end, retry=False, priority=1):
    import tag_study
    from history import parse_window
    if source not in ("observed", "synthetic", "synthetic_sample"):
        raise ValueError("자료를 확인하세요.")
    start, end = parse_window(start, end)
    count = 0
    with connect() as db:
        for day, rows in tag_study.index(source).items():
            if not start <= day <= end:
                continue
            for row in rows:
                key = identity(row)
                db.execute("""INSERT OR IGNORE INTO readings
                    (key,version,provenance,source,record_id,day,status,input_json,updated_at,priority)
                    VALUES (?,?,?,?,?,?,'pending',?,?,?)""",
                    (key, VERSION, row["provenance"], row["source"], row["record_id"], row["day"], encoded(row), now(), priority))
                db.execute("UPDATE readings SET priority=max(priority,?) WHERE key=?", (priority, key))
                if retry:
                    db.execute("UPDATE readings SET status='pending',error=NULL WHERE key=? AND status='error'", (key,))
                count += 1
    return count


def snapshot(source, start, end):
    """One database snapshot for counts and evidence, with no inference on GET."""
    if source == 'demo':
        import demo_corpus
        return demo_corpus.snapshot(start, end)
    import tag_study
    data = defaultdict(list)
    counts = Counter(total=0, complete=0, pending=0, processing=0, error=0, unprocessed=0, review=0, noCandidates=0)
    daily = defaultdict(Counter)
    sources = defaultdict(Counter)
    inspection = []
    with connect() as db:
        stored = {r["key"]: r for r in db.execute(
            "SELECT key,status,result_json,error,updated_at FROM readings WHERE version=? AND day BETWEEN ? AND ?",
            (VERSION, str(start), str(end)))}
    seen = set()
    for day, rows in tag_study.index(source).items():
        if not str(start) <= str(day) <= str(end):
            continue
        for row in rows:
            key = identity(row)
            if key in seen:
                continue
            seen.add(key)
            saved = stored.get(key)
            status = saved["status"] if saved else "unprocessed"
            result = json.loads(saved["result_json"]) if saved and saved["result_json"] else {}
            counts["total"] += 1
            counts[status] += 1
            counts["noCandidates"] += status == "complete" and result.get("outcome") == "no_candidates"
            daily[str(day)]["total"] += 1
            daily[str(day)][status] += 1
            sources[row["source"]]["total"] += 1
            sources[row["source"]][status] += 1
            reviews = [h for h in result.get("decisions", []) if h["sentiment"] == "review"]
            counts["review"] += bool(reviews)
            reading = dict(status=status, key=key, updatedAt=saved["updated_at"] if saved else None,
                           spans=result.get("spans", []), decisions=result.get("decisions", []),
                           error=saved["error"] if saved else None)
            # Unprocessed and failed records never inherit corpus sentiment.
            data[day].append({**row, "candidate_hits": row["hits"],
                              "hits": result.get("hits", []) if status == "complete" else [], "reading": reading})
            if reviews or status == "error":
                inspection.append(dict(day=row["day"], source=row["source"], record_id=row["record_id"],
                                       text=row["text"], reading=reading))
    revision = hashlib.sha256(encoded(sorted((key, value["status"], value["updated_at"]) for key, value in stored.items())).encode()).hexdigest()[:16]
    return data, dict(**counts, days=dict(daily), sources=dict(sources), models=MODELS, revision=revision,
                      processingComplete=counts["complete"] == counts["total"],
                      reviewExamples=sorted(inspection, key=lambda r: (r["day"], r["record_id"]), reverse=True)[:20])


def cached(db, key, infer):
    value = db.execute("SELECT result FROM inference WHERE key=?", (key,)).fetchone()
    if value:
        return json.loads(value[0])
    result = infer()
    db.execute("INSERT OR REPLACE INTO inference VALUES (?,?)", (key, encoded(result)))
    db.commit()
    return result


def task_bundle(row):
    text = row["text"]
    targets = candidates(row)
    tasks, keys = [], []
    for h in targets:
        # Kanana sees the exact quote and its local original context, never an invented paraphrase.
        context = text[max(0, h["start"] - 200):min(len(text), h["end"] + 200)]
        item_context = ("수집 시 연결된 후기 또는 착장 태그 품목: " + ITEMS[h["item_id"]]
                        if h["basis"] in {"구매 후기", "착장 상품 태그", "태그 후기"} else
                        "합성 시나리오의 지정 품목: " + ITEMS[h["item_id"]]
                        if row["provenance"] == "synthetic" and h["basis"] == "합성 설계" else "")
        if h["basis"] == "부모 원문 품목" and row.get("parent_context"):
            item_context = "부모 원문 (대상 품목 확인용이며 현재 댓글의 감정 근거가 아님): " + row["parent_context"][:600]
        for mode in ("link", "positive", "negative"):
            task = dict(text=context, focus=h["quote"], item=ITEMS[h["item_id"]],
                        feature=VOCAB[h["feature_id"]]["label"], context=item_context, mode=mode)
            tasks.append(task)
            keys.append(hashlib.sha256((KANANA_VERSION + PROMPTS + "focus-mode-v1" + encoded(task)).encode()).hexdigest())
    return targets, tasks, keys


def infer_tasks(db, model, tasks, keys):
    results = [None] * len(tasks)
    missing = []
    for i, key in enumerate(keys):
        legacy = hashlib.sha256((LEGACY_CACHE + encoded(tasks[i])).encode()).hexdigest()
        hit = db.execute("SELECT result FROM inference WHERE key IN (?,?) ORDER BY key=? DESC LIMIT 1", (key, legacy, key)).fetchone()
        if hit:
            results[i] = json.loads(hit[0])
        else:
            missing.append(i)
    for offset in range(0, len(missing), 96):
        indices = missing[offset:offset + 96]
        values = model.kanana([tasks[i] for i in indices])
        if len(values) != len(indices):
            raise ValueError("카나나 판독 수가 요청과 맞지 않습니다.")
        for i, result in zip(indices, values):
            if result.get("answer") not in ("Yes", "No"):
                raise ValueError("카나나 판독 형식이 맞지 않습니다.")
            results[i] = result
            db.execute("INSERT OR REPLACE INTO inference VALUES (?,?)", (keys[i], encoded(result)))
        db.commit()
    return results


def read_document(row, model, db):
    if MODE == "fast":
        return read_fast_document(row, model, db)
    text = row["text"]
    targets, tasks, keys = task_bundle(row)
    if not targets:
        return dict(spans=[], decisions=[], hits=[], models=MODELS, outcome="no_candidates",
                    execution={"device": "none", "reason": "현재 사전 범위의 유효한 품목·특징 후보 없음"})
    sentiment_key = hashlib.sha256((SENTIMENT_VERSION + "\0full-v1\0" + text).encode()).hexdigest()
    def validate_spans(spans):
        if any(not (0 <= s["start"] < s["end"] <= len(text)) or text[s["start"]:s["end"]] != s["text"] for s in spans):
            raise ValueError("감정모델 근거의 원문 위치가 맞지 않습니다.")
        return spans
    spans = validate_spans(cached(db, sentiment_key, lambda: validate_spans(model.sentiment(text))))
    results = infer_tasks(db, model, tasks, keys)
    decisions, hits = [], []
    for i, h in enumerate(targets):
        link, positive, negative = results[i * 3:i * 3 + 3]
        # The feature spelling itself must occur inside a model span. A sentiment
        # elsewhere in the quote is not borrowed from a neighbouring feature.
        positions = []
        cursor = h["start"]
        while h["term"] and cursor < h["end"]:
            at = text.find(h["term"], cursor, h["end"])
            if at < 0:
                break
            positions.append((at, at + len(h["term"])))
            cursor = at + len(h["term"])
        matched = [s for s in spans
                   if not text[s["start"]:h["start"]].strip(" \t\r\n.,!?。！？")
                   and not text[h["end"]:s["end"]].strip(" \t\r\n.,!?。！？")
                   and any(s["start"] <= a and b <= s["end"] for a, b in positions)]
        polarities = {s["polarity"] for s in matched} & {"positive", "negative"}
        yes = {p for p, value in (("positive", positive), ("negative", negative)) if value["answer"] == "Yes"}
        linked = link["answer"] == "Yes"
        if linked and yes and yes == polarities:
            sentiment = next(iter(yes)) if len(yes) == 1 else "mixed"
            reason = "두 모델의 대상 구절 평가가 일치"
        elif linked and not yes and not polarities:
            sentiment, reason = "mention", "대상 연결 확인, 직접 긍정·부정 근거 없음"
        elif not linked and not yes and not polarities:
            sentiment, reason = "excluded", "카나나에서 대상 연결을 확인하지 못함"
        else:
            sentiment, reason = "review", "모델 평가 또는 대상 연결이 일치하지 않아 검토 필요"
        # Agreement is not ground truth. Explicit questions and ambiguous quote
        # locations cannot establish a direct evaluation, even when both say so.
        if any(mark in h["quote"] for mark in ("?", "？")):
            sentiment, reason = "review", "질문 표기가 있어 직접 평가 집계를 보류"
        elif text.find(h["quote"], h["start"] + 1) >= 0:
            sentiment, reason = "review", "동일 구절의 원문 위치가 여러 곳이어서 검토 필요"
        elif h["basis"] == "착장 상품 태그" and sentiment in {"positive", "negative", "mixed"}:
            sentiment, reason = "review", "착장 상품 태그의 평가를 소비자 반응으로 확정하지 않음"
        decision = dict(**h, sentiment=sentiment, linked=linked, reason=reason,
                        modelSpans=matched, kanana=dict(link=link, positive=positive, negative=negative))
        decisions.append(decision)
        if linked:
            if sentiment == "mixed":
                hits.extend({**decision, "sentiment": p} for p in ("positive", "negative"))
            else:
                hits.append(decision)
    return dict(spans=spans, decisions=decisions, hits=hits, models=MODELS,
                execution=getattr(model, "execution", {"device": "cpu"}))


def read_fast_document(row, model, db):
    """Domain BERT spans plus existing ontology targets; no invented LLM judgments."""
    targets = candidates(row)
    if not targets:
        return dict(spans=[], decisions=[], hits=[], models=MODELS, outcome="no_candidates",
                    execution={"device": "none", "reason": "현재 사전 범위의 유효한 품목·특징 후보 없음"})
    text = row["text"]
    key = hashlib.sha256((SENTIMENT_VERSION + "\0full-v1\0" + text).encode()).hexdigest()
    spans = cached(db, key, lambda: model.sentiment(text))
    if any(not (0 <= s["start"] < s["end"] <= len(text)) or text[s["start"]:s["end"]] != s["text"] for s in spans):
        raise ValueError("감정모델 근거의 원문 위치가 맞지 않습니다.")
    decisions, hits = [], []
    for h in targets:
        matched = [s for s in spans if s["start"] < h["end"] and h["start"] < s["end"]
                   and h["term"] in text[max(s["start"], h["start"]):min(s["end"], h["end"])]
                   and not text[s["start"]:h["start"]].strip(" \t\r\n.,!?。！？")
                   and not text[h["end"]:s["end"]].strip(" \t\r\n.,!?。！？")]
        polarities = {s["polarity"] for s in matched} & {"positive", "negative"}
        sentiment = (next(iter(polarities)) if len(polarities) == 1 else "mixed") if polarities else "mention"
        reason = "BERT가 해당 특징을 포함한 구절에서 평가를 판독" if polarities else "사전 후보 연결, 직접 평가 구절 없음"
        ambiguous = len({t["item_id"] for t in targets if t["start"] == h["start"] and t["end"] == h["end"] and t["feature_id"] == h["feature_id"]}) > 1
        if any(mark in h["quote"] for mark in ("?", "？")) or text.find(h["quote"], h["start"] + 1) >= 0 or ambiguous:
            sentiment, reason = "review", "질문·반복 구절·여러 품목의 대상 구분은 추가 검토 필요"
        elif h["basis"] == "착장 상품 태그" and polarities:
            sentiment, reason = "review", "착장 상품 태그의 평가를 소비자 반응으로 확정하지 않음"
        decision = dict(**h, sentiment=sentiment, linked=True, reason=reason, modelSpans=matched,
                        reader="fast", linkage="ontology_candidate")
        decisions.append(decision)
        hits.extend({**decision, "sentiment": p} for p in (("positive", "negative") if sentiment == "mixed" else (sentiment,)))
    return dict(spans=spans, decisions=decisions, hits=hits, models=MODELS,
                execution=getattr(model, "execution", {"device": "cpu"}))


def run_worker(threads=6, limit=0, device="cpu", min_priority=None, keys=None):
    """Single local worker; a crashed process releases its OS lock automatically."""
    requested_keys=tuple(keys) if keys is not None else None
    DB.parent.mkdir(parents=True, exist_ok=True)
    with DB.with_suffix(".lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
        with connect() as db:
            scope=' AND key IN ('+','.join('?' for _ in requested_keys)+')' if requested_keys is not None else ''
            if requested_keys is not None and not requested_keys:return
            db.execute("UPDATE readings SET status='pending' WHERE version=? AND status='processing'"+scope, (VERSION,*(requested_keys or [])))
            db.commit()
            from gpu_models import create_models
            model = Models(threads=threads) if device == "cpu" else create_models(threads, device, sentiment_only=MODE == "fast")
            print(encoded(dict(worker="started", execution=getattr(model, "execution", {"device": "cpu"}))), flush=True)
            count = 0
            while not limit or count < limit:
                batch_size = 32 if MODE == "fast" else 8
                size = min(batch_size, limit - count) if limit else batch_size
                rows = db.execute("SELECT * FROM readings WHERE version=? AND status='pending' AND priority>=?"+scope+" ORDER BY priority DESC,day DESC,key LIMIT ?", (VERSION,min_priority if min_priority is not None else -2147483648,*(requested_keys or []),size)).fetchall()
                if not rows:
                    break
                start = time.monotonic()
                db.executemany("UPDATE readings SET status='processing',updated_at=? WHERE key=?", [(now(),r["key"]) for r in rows])
                db.commit()
                # Fill Kanana batches across originals while keeping each original's
                # prompt independent. Final results are still committed per original.
                try:
                    unique = {}
                    pending_texts = {}
                    for row in rows:
                        original = json.loads(row["input_json"])
                        targets, tasks, keys = task_bundle(original)
                        unique.update(zip(keys,tasks))
                        if MODE == "fast" and targets and hasattr(model, "sentiment_many"):
                            text_key = hashlib.sha256((SENTIMENT_VERSION + "\0full-v1\0" + original["text"]).encode()).hexdigest()
                            if not db.execute("SELECT 1 FROM inference WHERE key=?", (text_key,)).fetchone():
                                pending_texts[text_key] = original["text"]
                    if pending_texts:
                        values = model.sentiment_many(list(pending_texts.values()))
                        if len(values) != len(pending_texts):
                            raise ValueError("BERT 판독 수가 원문 수와 맞지 않습니다.")
                        db.executemany("INSERT OR REPLACE INTO inference VALUES (?,?)",
                                       [(key, encoded(value)) for key, value in zip(pending_texts, values)])
                        db.commit()
                    if MODE != "fast":
                        infer_tasks(db, model, list(unique.values()), list(unique))
                except Exception:
                    # Isolate a failing original below; do not fail its neighbours.
                    import traceback
                    traceback.print_exc()
                for row in rows:
                    try:
                        result = read_document(json.loads(row["input_json"]), model, db)
                        db.execute("UPDATE readings SET status='complete',result_json=?,error=NULL,updated_at=? WHERE key=?",
                                   (encoded(result), now(), row["key"]))
                    except Exception as exc:
                        import traceback
                        traceback.print_exc()
                        db.execute("UPDATE readings SET status='error',error=?,updated_at=? WHERE key=?",
                                   (str(exc)[:500], now(), row["key"]))
                    db.commit()
                    count += 1
                print(encoded(dict(count=count, batch=len(rows), lastDay=rows[-1]["day"], seconds=round(time.monotonic() - start, 2))), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--source", default="observed")
    parser.add_argument("--priority", type=int, default=1)
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="cpu")
    parser.add_argument("--min-priority", type=int)
    parser.add_argument("--enqueue-only", action="store_true")
    parser.add_argument("--retry", action="store_true")
    args = parser.parse_args()
    if args.start and args.end:
        print(encoded(dict(queued=enqueue(args.source, args.start, args.end, args.retry, args.priority))), flush=True)
    if not args.enqueue_only:
        run_worker(args.threads, args.limit, args.device, args.min_priority)
