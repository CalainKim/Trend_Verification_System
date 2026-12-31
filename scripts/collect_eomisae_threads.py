"""Bounded public board census with original comments, reply ancestry and run logs.

No keyword or sentiment filtering. Unknown comment dates remain unknown rather
than borrowing a parent's publication date. Relative dates retain their bounds.
"""
import argparse
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.parse import urljoin, urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fashion_observations/sns_pilot"))
from community_originals import Reader, KST, row, read_article, body_text
from bs4 import BeautifulSoup

BASE = "https://eomisae.co.kr"


def comment_day(display, observed):
    match = re.fullmatch(r"(\d{4})[.-](\d{2})[.-](\d{2})(?:\s+\d{2}:\d{2}(?::\d{2})?)?", display)
    if match:
        day = "-".join(match.groups())
        datetime.fromisoformat(day)
        return day, {"precision": "day", "basis": "explicit_year", "displayed": display}
    relative = re.fullmatch(r"(\d+)\s*(초|분|시간|일)\s*전", display)
    if relative:
        amount, unit = int(relative[1]), relative[2]
        seconds = {"초": 1, "분": 60, "시간": 3600, "일": 86400}[unit]
        before = observed - timedelta(seconds=(amount + 1) * seconds)
        after = observed - timedelta(seconds=amount * seconds)
        day = before.date().isoformat() if before.date() == after.date() else ""
        return day, {"precision": "relative_interval", "basis": "displayed_relative_time", "displayed": display,
                     "earliest": before.isoformat(), "latest": after.isoformat()}
    return "", {"precision": "unknown", "displayed": display}


def comments(raw, root_id, observed):
    soup = BeautifulSoup(raw, "html.parser")
    stack = []
    for node in soup.select('div._comment[id^="comment_"]'):
        rid = node["id"].removeprefix("comment_")
        content = node.find(class_=re.compile(rf"^comment_{re.escape(rid)}_\d+$"))
        if content is None:
            continue
        uid = next(re.fullmatch(rf"comment_{re.escape(rid)}_(\d+)", c)[1]
                   for c in content.get("class", []) if re.fullmatch(rf"comment_{re.escape(rid)}_(\d+)", c))
        author = hashlib.sha256(("eomisae:" + uid).encode()).hexdigest()[:16] if uid != "0" else ""
        indent = re.search(r"padding-left\s*:\s*(\d+)px", node.get("style", ""))
        depth = int(indent[1]) // 32 if indent else 0
        while stack and stack[-1][0] >= depth:
            stack.pop()
        parent = stack[-1][1] if depth and stack else root_id if not depth else None
        ident = "eomisae:comment:" + rid
        stack.append((depth, ident))
        display = node.select_one(".date")
        day, timing = comment_day(display.get_text(" ", strip=True) if display else "", observed)
        yield dict(id=ident, source="eomisae", record_id="comment:" + rid, root_id=root_id, parent_id=parent,
                   kind="reply" if depth else "comment", published_at=day, day=day, author_key=author,
                   text=body_text(content), title="", context_json="[]", observed_at=observed.isoformat(),
                   url=BASE + "/" + root_id.split(":")[-1] + "#comment_" + rid,
                   metadata_json=json.dumps({"time": timing, "depth": depth,
                       "parent_relation": "html_indentation" if depth and parent else "post_comment" if not depth else "unresolved"}, ensure_ascii=False))


def listed(raw, board):
    soup = BeautifulSoup(raw, "html.parser")
    seen = set()
    for a in soup.select("a[href]"):
        match = re.fullmatch(rf"/{board}/(\d+)/?", a["href"])
        if not match or match[1] in seen:
            continue
        classes = " ".join(str(p.get("class", "")) for p in a.parents if getattr(p, "attrs", None))
        if re.search(r"notice|notice_list", classes, re.I):
            continue
        title = a.get_text(" ", strip=True)
        if not title or title == "Read More" or "게시판 이용 규정" in title or "게시판 공통 규정" in title:
            continue
        seen.add(match[1])
        yield row("eomisae", match[1], title, "", board)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=int, default=2)
    parser.add_argument("--max-posts", type=int, default=120)
    args = parser.parse_args()
    folder = ROOT / "private/eomisae_threads"
    folder.mkdir(exist_ok=True)
    (folder / "html").mkdir(exist_ok=True)
    db = sqlite3.connect(folder / "originals.sqlite3")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
      CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY,source TEXT,record_id TEXT,root_id TEXT,parent_id TEXT,
        kind TEXT,published_at TEXT,day TEXT,author_key TEXT,text TEXT,title TEXT,context_json TEXT,observed_at TEXT,url TEXT,metadata_json TEXT);
      CREATE TABLE IF NOT EXISTS requests(url TEXT,observed_at TEXT,sha256 TEXT,bytes INTEGER);
      CREATE TABLE IF NOT EXISTS collection_runs(id TEXT PRIMARY KEY,manifest_json TEXT);
      CREATE TABLE IF NOT EXISTS posts(id TEXT PRIMARY KEY,board TEXT,status TEXT);
    """)
    began = datetime.now(KST).isoformat(timespec="seconds")
    run = dict(started_at=began, sampling_track="exploration", boards=["fe", "dl", "pot"],
        selection_rule="latest board pages, no keyword or praise filtering; partial time coverage",
        sort="regdate desc", pages_per_board=args.pages, post_cap=args.max_posts,
        inclusion_probability=None, requested_pages=[], fetched_posts=0, comment_pages=0, status="running",
        note="Reply parent derived from visible indentation; comment time precision retained. Not a complete period denominator.")
    def save_record(record):
        db.execute("INSERT OR IGNORE INTO records VALUES(" + ",".join("?" for _ in record) + ")", tuple(record.values()))
    def get(url):
        raw = client.get(url)
        observed = datetime.now(KST)
        digest = hashlib.sha256(raw).hexdigest()
        (folder / "html" / (digest + ".html")).write_bytes(raw)
        db.execute("INSERT INTO requests VALUES(?,?,?,?)", (url, observed.isoformat(), digest, len(raw)))
        db.commit()
        return raw, observed
    try:
        client = Reader("eomisae")
        selected = {}
        for page in range(1, args.pages + 1):
            for board in run["boards"]:
                url = f"{BASE}/{board}?page={page}&sort_index=regdate&order_type=desc"
                raw, _ = get(url)
                run["requested_pages"].append(url)
                for record in listed(raw, board):
                    selected.setdefault(record["record_id"], (record, board))
        run["listed_posts"] = len(selected)
        for record, board in list(selected.values())[:args.max_posts]:
            if db.execute("SELECT 1 FROM posts WHERE id=? AND status='complete'", (record["record_id"],)).fetchone():
                continue
            raw, observed = get(record["url"])
            text = read_article(record, raw)
            root = "eomisae:" + record["record_id"]
            published = record["published_at"]
            day = datetime.fromisoformat(published).astimezone(KST).date().isoformat() if published else ""
            save_record(dict(id=root, source="eomisae", record_id=record["record_id"], root_id=root, parent_id=None,
                kind="post", published_at=published, day=day, author_key=record["author_key"], text=text,
                title=record["title"], context_json="[]", observed_at=observed.isoformat(), url=record["url"],
                metadata_json=json.dumps({"board": board, "status": record["status"], "time_precision": "second" if published else "unknown"})))
            for comment in comments(raw, root, observed):
                comment["url"] = record["url"] + "#comment_" + comment["record_id"].split(":")[-1]
                save_record(comment)
            pages, visited = [], set()
            for a in BeautifulSoup(raw, "html.parser").select('a[href*="cpage="]'):
                url = urljoin(record["url"], a["href"])
                query = parse_qs(urlsplit(url).query)
                if urlsplit(url).netloc == "eomisae.co.kr" and query.get("cpage") and (record["record_id"] in url):
                    pages.append(url.split("#")[0])
            while pages:
                url = pages.pop(0)
                if url in visited:
                    continue
                if len(visited) >= 50:
                    raise RuntimeError("Comment page cap reached; incomplete thread")
                visited.add(url)
                craw, at = get(url)
                run["comment_pages"] += 1
                for comment in comments(craw, root, at):
                    comment["url"] = record["url"] + "#comment_" + comment["record_id"].split(":")[-1]
                    save_record(comment)
                for a in BeautifulSoup(craw, "html.parser").select('a[href*="cpage="]'):
                    more = urljoin(record["url"], a["href"]).split("#")[0]
                    if urlsplit(more).netloc == "eomisae.co.kr" and record["record_id"] in more and more not in visited:
                        pages.append(more)
            status = "complete" if record["status"] == "full_body" else record["status"]
            db.execute("INSERT OR REPLACE INTO posts VALUES(?,?,?)", (record["record_id"], board, status))
            db.commit()
            run["fetched_posts"] += 1
            if run["fetched_posts"] % 10 == 0:
                print(json.dumps({"posts_this_run": run["fetched_posts"], "records": db.execute("SELECT count(*) FROM records").fetchone()[0]}), flush=True)
        run["status"] = "partial"
        run["stop_reason"] = "bounded page and post pilot; not full target-period coverage"
    except Exception as exc:
        run["status"] = "stopped"
        run["stop_reason"] = type(exc).__name__ + ": " + str(exc)
        raise
    finally:
        run["ended_at"] = datetime.now(KST).isoformat()
        run["records"] = [dict(r) for r in db.execute("SELECT kind,count(*) AS records,sum(day='') AS undated FROM records GROUP BY kind")]
        db.execute("INSERT OR REPLACE INTO collection_runs VALUES(?,?)", (began, json.dumps(run, ensure_ascii=False)))
        db.commit()
        (folder / "coverage.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(run, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
