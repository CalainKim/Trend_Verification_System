"""Append-only originals, collection membership, reader versions and signal events."""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import uuid

ROOT = Path(__file__).resolve().parents[2]
KST = timezone(timedelta(hours=9))


def stamp():
    return datetime.now(KST).isoformat(timespec="microseconds")


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(dumps(value).encode("utf-8")).hexdigest()


def day(value):
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.replace(tzinfo=KST).date().isoformat() if dt.tzinfo is None else dt.astimezone(KST).date().isoformat()
    except (ValueError, TypeError):
        return ""


class Store:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("DISCOVERY_DB", ROOT / "private/discovery/signals.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS collection_runs(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, source_key TEXT NOT NULL,
          day TEXT NOT NULL, first_observed_at TEXT NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS run_documents(run_id TEXT REFERENCES collection_runs(id),
          document_id TEXT REFERENCES documents(id), PRIMARY KEY(run_id,document_id));
        CREATE TABLE IF NOT EXISTS readings(document_id TEXT REFERENCES documents(id), version TEXT,
          payload TEXT NOT NULL, PRIMARY KEY(document_id,version));
        CREATE TABLE IF NOT EXISTS detection_runs(id TEXT PRIMARY KEY, issued_at TEXT NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS signal_state(id TEXT PRIMARY KEY, fingerprint TEXT, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events(cursor INTEGER PRIMARY KEY AUTOINCREMENT,
          signal_id TEXT NOT NULL, issued_at TEXT NOT NULL, payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS document_day ON documents(day);
        CREATE TABLE IF NOT EXISTS expression_candidates(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
        """)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()

    def begin(self, **manifest):
        ident = "collection-" + uuid.uuid4().hex
        run = dict(id=ident, startedAt=stamp(), status="running", coverageComplete=False,
                   coverageStart=None, coverageEnd=None, missing=[], requests=[], **manifest)
        self.db.execute("INSERT INTO collection_runs VALUES(?,?)", (ident, dumps(run)))
        self.db.commit()
        return run

    def finish(self, run, **changes):
        run.update(changes, endedAt=stamp())
        run["documents"] = self.db.execute("SELECT COUNT(*) FROM run_documents WHERE run_id=?", (run["id"],)).fetchone()[0]
        self.db.execute("UPDATE collection_runs SET payload=? WHERE id=?", (dumps(run), run["id"]))
        self.db.commit()
        if run.get('provenance','observed')=='observed':
            try:
                from .model_bridge import enqueue_collection
                run['commonReading']=enqueue_collection(self,run)
            except Exception as exc:
                run['commonReading']=dict(status='queue_failed',error=type(exc).__name__,inference_started=False)
            self.db.execute('UPDATE collection_runs SET payload=? WHERE id=?',(dumps(run),run['id']));self.db.commit()
        return run

    def save(self, run, record):
        r = dict(record)
        source, rid = r["source"], str(r["record_id"])
        if source != run["source"]:
            raise ValueError("수집 실행과 원문 출처가 다릅니다.")
        r.update(record_id=rid, day=day(r.get("published_at")),
                 provenance=run.get("provenance", "observed"),
                 observed_at=r.get("observed_at") or stamp())
        r.setdefault("text", "")
        r.setdefault("record_type", "post")
        r.setdefault("root_id", r.get("root_post_id") or rid)
        r.setdefault("author_key", "")
        r.setdefault("time_precision", "unknown" if not r["day"] else "day")
        r.setdefault("url", "")
        # A changed source record gets a new immutable version. Re-fetching the
        # same record does not change its first observation or multiply people.
        identity = {k: v for k, v in r.items() if k not in {"observed_at", "first_observed_at", "backfill", "captured_comment_at"}}
        source_key = source + ":" + rid
        ident = "doc-" + digest(identity)[:32]
        self.db.execute("INSERT OR IGNORE INTO documents VALUES(?,?,?,?,?)",
                        (ident, source_key, r["day"], r["observed_at"], dumps(r)))
        self.db.execute("INSERT OR IGNORE INTO run_documents VALUES(?,?)", (run["id"], ident))
        self.db.commit()
        return ident

    def runs(self):
        return [json.loads(r[0]) for r in self.db.execute("SELECT payload FROM collection_runs ORDER BY rowid")]

    def read_documents(self, provenance="observed", cutoff=None):
        records = []
        for r in self.db.execute("SELECT * FROM documents ORDER BY first_observed_at,id"):
            payload = json.loads(r["payload"])
            if payload["provenance"] != provenance or (cutoff and r["first_observed_at"] > cutoff):
                continue
            records.append(dict(payload, id=r["id"], source_key=r["source_key"], first_observed_at=r["first_observed_at"]))
        return records

    def reading(self, ident, version):
        r = self.db.execute("SELECT payload FROM readings WHERE document_id=? AND version=?", (ident, version)).fetchone()
        return json.loads(r[0]) if r else None

    def save_reading(self, ident, version, reading):
        self.db.execute("INSERT OR IGNORE INTO readings VALUES(?,?,?)", (ident, version, dumps(reading)))
        for hit in reading.get('hits',[]):
            target=hit.get('target',{})
            if target.get('kind')!='expression':continue
            cid='candidate-'+digest(target.get('expression'))[:24]
            row=self.db.execute('SELECT payload FROM expression_candidates WHERE id=?',(cid,)).fetchone()
            value=json.loads(row[0]) if row else dict(id=cid,label=target['label'],type=target.get('entityType','expression'),status='candidate',evidence=[])
            evidence=dict(documentId=ident,quote=hit['quote'],term=hit['term'],readerVersion=version)
            if evidence not in value['evidence']:value['evidence'].append(evidence)
            self.db.execute('INSERT OR REPLACE INTO expression_candidates VALUES(?,?)',(cid,dumps(value)))
        self.db.commit()

    def events(self, after=0, limit=100, provenance="observed"):
        if after < 0 or not 1 <= limit <= 500 or provenance not in {"observed", "synthetic"}:
            raise ValueError("잘못된 이벤트 조회 조건입니다.")
        # Cursor scans are stable even when observed/synthetic events interleave.
        batch = self.db.execute("SELECT cursor,payload FROM events WHERE cursor>? ORDER BY cursor LIMIT ?", (after, limit)).fetchall()
        items = [dict(json.loads(r["payload"]), cursor=r["cursor"]) for r in batch
                 if json.loads(r["payload"]).get("provenance") == provenance]
        return dict(events=items, nextCursor=batch[-1]["cursor"] if batch else after, hasMore=len(batch) == limit)

    def event(self, signal_id, event_type, payload, issued=None):
        issued = issued or stamp()
        value = dict(payload, signalId=signal_id, eventType=event_type, issuedAt=issued, schemaVersion="discovery-event-v1")
        cur = self.db.execute("INSERT INTO events(signal_id,issued_at,payload) VALUES(?,?,?)", (signal_id, issued, dumps(value)))
        return dict(value, cursor=cur.lastrowid)

    def latest(self, run_id=None, provenance="observed"):
        if provenance not in {"observed", "synthetic"}:
            raise ValueError("자료 구분은 observed 또는 synthetic입니다.")
        if run_id:
            row = self.db.execute("SELECT payload FROM detection_runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            return json.loads(row[0])
        for row in self.db.execute("SELECT payload FROM detection_runs ORDER BY rowid DESC"):
            result = json.loads(row[0])
            if result["provenance"] == provenance:
                return result
        return dict(candidates=[], provenance=provenance, status="not_run")

    def status(self):
        counts = {}
        for row in self.db.execute("SELECT payload FROM documents"):
            p = json.loads(row[0])["provenance"]
            counts[p] = counts.get(p, 0) + 1
        return dict(documents=counts, collectionRuns=self.runs(), latest=self.latest(),
                    database=str(self.path), notice="규칙 기반 관측 후보입니다. 실측 확산 성능은 검증하지 않았습니다.")
