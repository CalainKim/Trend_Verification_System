"""Incremental local model readings for the private full-text collection."""
import csv
import hashlib
import json
import shutil
import sqlite3
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from original_models import INSTRUCTION, TRIAGE, KANANA_VERSION, SENTIMENT_VERSION, Models
from ontology_intake import OBJECT_LIMIT, SCREENING_FIELDS, SCREENING_FILE, admitted_keys, object_key, screen
from praise_decision import ACCEPTED, decide
from youtube_originals import replacement


DOCUMENT_COLUMNS = ("snapshot_id", "text_sha256", "kanana_model", "sentiment_model",
                    "status", "candidate_count", "positive_count", "both_positive_count",
                    "grounded_positive_count", "review_count", "decision_reasons",
                    "kanana_decisions", "sentiment_spans")
EVIDENCE_COLUMNS = (
    "snapshot_id", "source", "record_type", "record_id", "origin_id", "source_group", "author_key",
    "published_at", "url", "title", "text_sha256", "decision_type", "status", "decision_reason", "item_id", "item",
    "feature_id", "feature", "feature_axis", "feature_scope", "chapter_start_seconds", "evidence_start_seconds",
    "last_cue_start_seconds", "sentiment_start_seconds", "evidence_url", "context", "context_source",
    "start", "end", "text", "feature_start", "feature_end", "sentiment", "aspect", "sentiment_text",
    "sentiment_start", "sentiment_end", "feature_level", "ontology_relation", "direct_praise_text", "direct_praise_start",
    "direct_praise_end", "kanana_answer", "kanana_yes_minus_no_logit",
    "kanana_model", "sentiment_model",
)


def serialized(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


PROMPT_FINGERPRINT = digest("link-or-open-triage-v1\0" + INSTRUCTION + "\0" + TRIAGE)


def load_originals(directory):
    csv.field_size_limit(max(csv.field_size_limit(), 16 * 1024 * 1024))
    with (directory / "originals.csv").open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src))


def cache_db(directory):
    db = sqlite3.connect(directory / ".original_inference.sqlite3", timeout=60)
    db.execute("CREATE TABLE IF NOT EXISTS inference (key TEXT PRIMARY KEY, result TEXT NOT NULL)")
    return db


def cached(db, key):
    row = db.execute("SELECT result FROM inference WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def save(db, key, value):
    db.execute("INSERT OR REPLACE INTO inference VALUES (?,?)", (key, serialized(value)))


def check_quote(text, start, end, quote):
    if not (0 <= start < end <= len(text) and text[start:end] == quote):
        raise ValueError(f"Evidence does not match original at offsets {start}, {end}")


def read_sentiments(originals, db, models):
    readings = {}
    for index, raw in enumerate(originals, 1):
        text = raw["text"]
        key = digest(SENTIMENT_VERSION + "\0full-v1\0" + text)
        if key not in readings:
            spans = cached(db, key)
            if spans is None:
                spans = models.sentiment(text)
                for span in spans:
                    check_quote(text, span["start"], span["end"], span["text"])
                with db:
                    save(db, key, spans)
            readings[key] = spans
        if index % 100 == 0:
            print(f"Sentiment {index}/{len(originals)}", flush=True)
        yield key, readings[key]


def triage_passages(text, limit=760):
    """Keep every character for open-ended review when ontology matching finds no pair."""
    start = 0
    while start < len(text):
        end = min(start + limit, len(text))
        if end < len(text):
            split = max(text.rfind(sep, start + limit // 2, end) for sep in ("\n", ". ", " "))
            if split >= 0:
                end = split + 1
        if text[start:end].strip():
            yield dict(start=start, end=end, text=text[start:end])
        start = end


def make_tasks(originals, sentiment_readings, builder, allowed_pairs):
    tasks = {}
    plans = []
    for raw, (_, spans) in zip(originals, sentiment_readings, strict=True):
        registered = allowed_pairs[(raw["source"], raw["record_type"], raw["record_id"])]
        candidates = [u for u in builder.candidates(raw, spans)
                      if (u["item_id"], u["feature_id"]) in registered
                      and builder.has_catalog_pair(u["item_id"], u["feature_id"])]
        units = candidates or triage_passages(raw["text"])
        decisions = []
        for unit in units:
            check_quote(raw["text"], unit["start"], unit["end"], unit["text"])
            if unit.get("sentiment_text"):
                check_quote(raw["text"], unit["sentiment_start"], unit["sentiment_end"], unit["sentiment_text"])
            if unit.get("direct_praise_text"):
                check_quote(raw["text"], unit["direct_praise_start"], unit["direct_praise_end"], unit["direct_praise_text"])
                if not unit["start"] <= unit["direct_praise_start"] < unit["direct_praise_end"] <= unit["end"]:
                    raise ValueError("Direct praise falls outside the Kanana evidence window")
            task = dict(text=unit["text"], context=unit.get("context", ""),
                        item=unit.get("item", "미확인"), feature=unit.get("feature", "미확인"))
            key = digest(KANANA_VERSION + "\0" + PROMPT_FINGERPRINT + "\0" + serialized(task))
            tasks[key] = task
            decisions.append((key, unit))
        plans.append(decisions)
    return tasks, plans


def read_kanana(tasks, db, models):
    readings = {}
    pending = []
    for key in tasks:
        value = cached(db, key)
        if value is None:
            pending.append(key)
        else:
            readings[key] = value
    # Similar length prompts incur less padding. Each completed batch survives interruption.
    pending.sort(key=lambda k: (tasks[k]["item"] == "미확인", len(tasks[k]["text"]) + len(tasks[k]["context"])))
    print(f"Kanana {len(readings)} cached, {len(pending)} new judgments", flush=True)
    for start in range(0, len(pending), 12):
        keys = pending[start:start + 12]
        values = models.kanana([tasks[k] for k in keys])
        with db:
            for key, value in zip(keys, values, strict=True):
                if value["answer"] not in ("No", "Yes"):
                    raise ValueError("Invalid Kanana decision")
                save(db, key, value)
                readings[key] = value
        if start % 96 == 0 or start + len(keys) == len(pending):
            print(f"Kanana {start + len(keys)}/{len(pending)} new judgments", flush=True)
    return readings


def write_csv(directory, name, fields, rows):
    with replacement(directory / name, "utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def publish(directory, exports):
    with TemporaryDirectory(dir=directory) as tmp:
        staged = Path(tmp)
        previous = staged / "previous"
        previous.mkdir()
        for name, fields, records in exports:
            write_csv(staged, name, fields, records)
            if (directory / name).exists():
                shutil.copyfile(directory / name, previous / name)
        published = []
        try:
            for name, _, _ in exports:
                (staged / name).replace(directory / name)
                published.append(name)
        except OSError:
            for name in reversed(published):
                if (previous / name).exists():
                    (previous / name).replace(directory / name)
                else:
                    (directory / name).unlink()
            raise


def cue_timelines(directory, originals):
    """Index only cue exports which reconstruct the current transcript exactly."""
    path = directory / "youtube_transcript_segments.csv"
    if not path.is_file():
        return {}
    by_video = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for cue in csv.DictReader(stream):
            by_video[cue["origin_id"]].append(cue)
    timelines = {}
    for raw in originals:
        if raw["record_type"] != "transcript":
            continue
        cues = sorted(by_video[raw["record_id"]], key=lambda c: int(c["cue_index"]))
        if not cues or "\n".join(c["text"] for c in cues) != raw["text"]:
            continue
        starts, offset = [], 0
        for cue in cues:
            starts.append(offset)
            offset += len(cue["text"]) + 1
        timelines[raw["record_id"]] = starts, cues
    return timelines


def playback(raw, unit, timelines):
    time_fields = dict(evidence_url=raw.get("url", ""))
    if raw["record_type"] == "transcript" and raw["record_id"] in timelines:
        starts, cues = timelines[raw["record_id"]]
        def at(offset):
            return cues[bisect_right(starts, offset) - 1]
        first = at(unit["start"])
        time_fields.update(evidence_url=first["url"], evidence_start_seconds=first["start_seconds"],
                           last_cue_start_seconds=at(unit["end"] - 1)["start_seconds"])
        if unit.get("sentiment_text"):
            time_fields["sentiment_start_seconds"] = at(unit["sentiment_start"])["start_seconds"]
    return time_fields


def classify(directory, *, originals=None, models=None, builder=None, limit=OBJECT_LIMIT):
    from combine_originals import FIELDS
    from original_candidates import CandidateBuilder

    builder = builder if builder is not None else CandidateBuilder(directory)
    incoming = originals if originals is not None else load_originals(directory)
    originals, screening = screen(incoming, builder, admitted_keys(directory), limit)
    allowed = {(s["source"], s["record_type"], s["record_id"]): set(map(tuple, json.loads(s["catalog_pairs"])))
               for s in screening if s["intake_status"] == "admitted"}
    timelines = cue_timelines(directory, originals)
    models = models if models is not None else Models()
    with closing(cache_db(directory)) as db:
        sentiments = list(read_sentiments(originals, db, models))
        tasks, plans = make_tasks(originals, sentiments, builder, allowed)
        readings = read_kanana(tasks, db, models)
        documents, evidence = [], []
        for raw, (_, spans), plan in zip(originals, sentiments, plans, strict=True):
            text_hash = digest(raw["text"])
            origin = {k: raw.get(k, "") for k in EVIDENCE_COLUMNS if k in FIELDS and k != "text"}
            counts = dict(candidate_count=0, positive_count=0, both_positive_count=0,
                          grounded_positive_count=0, review_count=0)
            reasons = Counter()
            for key, unit in plan:
                model_answer = readings[key]
                status, reason = decide(unit, model_answer["answer"], model_answer["margin"], raw["record_type"])
                reasons[reason] += 1
                mapped = bool(unit.get("item_id"))
                counts["candidate_count"] += mapped
                counts["positive_count"] += status in ACCEPTED
                counts["both_positive_count"] += status == "both_positive"
                counts["grounded_positive_count"] += status == "grounded_positive"
                counts["review_count"] += status in ("review", "review_unmapped")
                evidence.append(dict(origin, **{k: v for k, v in unit.items() if k in EVIDENCE_COLUMNS},
                                     **playback(raw, unit, timelines),
                                     text_sha256=text_hash, decision_type="pair" if mapped else "document_triage",
                                     status=status, decision_reason=reason, kanana_answer=model_answer["answer"],
                                     kanana_yes_minus_no_logit=model_answer["margin"],
                                     kanana_model=KANANA_VERSION, sentiment_model=SENTIMENT_VERSION))
            if counts["both_positive_count"]:
                status = "both_positive"
            elif counts["grounded_positive_count"]:
                status = "grounded_positive"
            elif counts["review_count"]:
                status = "review"
            else:
                status = "no_agreement_on_praise" if counts["candidate_count"] else "no_mapped_pair"
            documents.append(dict(raw, **counts, text_sha256=text_hash, status=status,
                                  decision_reasons=serialized(dict(reasons)), kanana_decisions=len(plan),
                                  kanana_model=KANANA_VERSION, sentiment_model=SENTIMENT_VERSION,
                                  sentiment_spans=serialized(spans)))
        # Both exports carry the same content ID. Readers can detect a concurrent replacement.
        fingerprint = hashlib.sha256()
        for row in documents + evidence + screening:
            fingerprint.update(serialized(row).encode("utf-8") + b"\n")
        snapshot = fingerprint.hexdigest()
        for row in documents + evidence + screening:
            row["snapshot_id"] = snapshot
        publish(directory, [("garment_feature_evidence.csv", EVIDENCE_COLUMNS, evidence),
                            ("originals_classified.csv", (*FIELDS, *DOCUMENT_COLUMNS), documents),
                            ("originals.csv", FIELDS, originals), (SCREENING_FILE, SCREENING_FIELDS, screening)])
        # Drop superseded or removed text, its sentiment spans and obsolete prompts from the cache.
        active = set(tasks) | {key for key, _ in sentiments}
        with db:
            db.executemany("DELETE FROM inference WHERE key=?",
                           [(key,) for (key,) in db.execute("SELECT key FROM inference") if key not in active])
    return {"screened": len(incoming), "originals": len(documents),
            "source_objects": len({object_key(r) for r in originals}), "judgments": len(evidence),
            "both_positive": sum(r["both_positive_count"] for r in documents),
            "grounded_positive": sum(r["grounded_positive_count"] for r in documents)}


@contextmanager
def sync_lock(directory):
    # Serialize source snapshot assembly and CSV publication across independent collectors.
    # A separate SQLite lock lets inference checkpoints commit while this lock is held.
    with closing(sqlite3.connect(directory / ".original_sync.lock", timeout=30)) as lock:
        while True:
            try:
                lock.execute("BEGIN IMMEDIATE")
                break
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                    raise
        yield


def sync_directory(directory):
    from combine_originals import build
    from youtube_chapter_index import build as build_chapters

    directory = Path(directory)
    with sync_lock(directory):
        with TemporaryDirectory(dir=directory) as tmp:
            staging = Path(tmp)
            build(directory, available_only=True, destination=staging / "originals.csv")
            if any((directory / f).is_file() for f in ("youtube_descriptions.csv", "youtube_transcripts.csv")):
                build_chapters(directory)
            summary = classify(directory, originals=load_originals(staging))
    print(summary, flush=True)
    return summary
