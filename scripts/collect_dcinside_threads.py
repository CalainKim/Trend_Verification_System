"""Archive public fashion threads and their replies, without inferred sentiments.

Every source record is retained separately. The target export includes dated text
with a direct fashion term or an explicit parent-context link. Context is a
collection candidate, NOT a confirmed feature mention or independent person.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urlencode
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://gall.dcinside.com"
UA = "TrendsetterFashionResearch/1.0"
KST = timezone(timedelta(hours=9))
START, END = "2024-12-03", "2026-12-02"


def stamp():
    return datetime.now(KST).isoformat(timespec="seconds")


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def plain(markup):
    soup = BeautifulSoup(markup or "", "html.parser")
    for n in soup.select("script,style"):
        n.decompose()
    return soup.get_text("\n", strip=True)


def author(uid):
    # Anonymous nicknames and partial IPs cannot identify distinct people.
    return (hashlib.sha256(("dcinside:" + uid).encode()).hexdigest() if uid else None)


def parse_time(raw, post_time, observed_at):
    """Keep missing years explicit; resolve only when exactly one year is possible."""
    raw = (raw or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y.%m.%d %H:%M:%S", "%y.%m.%d %H:%M:%S",
                "%Y.%m.%d %H:%M", "%y.%m.%d %H:%M"):
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=KST)
            precision = "second" if fmt.endswith("%S") else "minute"
            return dt.isoformat(), "explicit_year", precision
        except ValueError:
            pass
    if not post_time:
        return None, "unresolved", None
    lo, hi = datetime.fromisoformat(post_time), datetime.fromisoformat(observed_at)
    possible = []
    for year in range(lo.year, hi.year + 1):
        for fmt in ("%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M"):
            try:
                dt = datetime.strptime(str(year) + "." + raw, fmt).replace(tzinfo=KST)
                precision_end = dt if fmt.endswith('%S') else dt + timedelta(seconds=59)
                if lo - timedelta(seconds=1) <= precision_end and dt <= hi + timedelta(minutes=1):
                    possible.append((dt.isoformat(), "second" if fmt.endswith("%S") else "minute"))
                break
            except ValueError:
                pass
    if len(possible) == 1:
        return possible[0][0], "unique_year_between_post_and_capture", possible[0][1]
    return None, "ambiguous_year" if possible else "unresolved", None


def vocabulary():
    data = json.loads((ROOT / "fashion_mvp/collection_export/vocabulary.json").read_text(encoding="utf8"))
    terms = set("패션 무신사 무탠다드 유니클로 수아레 자라 스파오 탑텐 폴로 아디다스 나이키 뉴발란스 노스페이스 아크테릭스 파타고니아 스톤아일랜드 스투시 꼼데가르송 아미 코스 우영미 준지 라코스테 빈폴 헤지스 브랜디드 모드나인 토피 에스피오나지 인사일런스 쿠어 커버낫 디키즈 칼하트 리바이스 리복 살로몬 아식스 운동화 스니커즈 로퍼 부츠 신발 구두 양말 가방 백팩 모자 벨트 머플러 목도리 장갑 안경 옷장 옷값 옷핏 옷질 코디 착장 착샷 룩북 원단 봉제 보풀 사이즈 기장 소매 넥라인 경량패딩 롱패딩 숏패딩 구스다운 덕다운 후드티 후드집업 청바지 청자켓 가디건 카디건 점퍼 잠바 아우터 바지 상의 하의 와이드핏 오버핏 워싱 코듀로이".split())
    for v in data:
        if v["axis"] == "item":
            terms.update(t.casefold() for t in [v["label"], *v.get("aliases", [])] if len(t) >= 2)
    return sorted(terms, key=lambda t: (-len(t), t))


TERMS = vocabulary()


def relevance(text, parent_basis=None):
    normalized = text.casefold()
    found = [t for t in TERMS if t in normalized]
    if found:
        return "direct_term", found
    substantive = re.sub(r"[\s\W\dㅋㅎㅠㅜㅡ]+", "", text)
    if parent_basis in {"direct_term", "parent_context"} and len(substantive) >= 2:
        return "parent_context", []
    return "unconfirmed", []


class Archive:
    def __init__(self, folder):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder / "archive.sqlite3", timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS records (
          id TEXT PRIMARY KEY, post_id TEXT NOT NULL, parent_id TEXT,
          kind TEXT NOT NULL, published_at TEXT, text TEXT NOT NULL,
          relevance TEXT NOT NULL, eligible INTEGER NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS posts (
          id TEXT PRIMARY KEY, listed_at TEXT, title TEXT, comment_count INTEGER,
          status TEXT NOT NULL DEFAULT 'pending', error TEXT);
        CREATE TABLE IF NOT EXISTS pages(page INTEGER PRIMARY KEY, captured_at TEXT, count INTEGER);
        CREATE TABLE IF NOT EXISTS requests(url TEXT, method TEXT, captured_at TEXT, status INTEGER, sha256 TEXT);
        """)

    def save(self, record):
        record["eligible_for_export"] = bool(record["published_at"] and record["text"]
            and START <= record["published_at"][:10] <= END
            and record["fashion_relevance"] != "unconfirmed" and not record.get("deleted", False))
        self.db.execute("INSERT OR IGNORE INTO records VALUES(?,?,?,?,?,?,?,?,?)", (
            record["record_id"], record["root_post_id"], record["parent_id"], record["record_type"],
            record["published_at"], record["text"], record["fashion_relevance"],
            int(record["eligible_for_export"]), dumps(record)))
        self.db.commit()

    def count(self):
        return self.db.execute("SELECT count(*) FROM records WHERE eligible=1").fetchone()[0]

    def export(self, target, status, error=None):
        counts = dict(self.db.execute("SELECT kind,count(*) FROM records GROUP BY kind"))
        selected = self.db.execute("SELECT payload FROM records WHERE eligible=1 ORDER BY published_at DESC,id LIMIT ?", (target,)).fetchall()
        selected = sorted((json.loads(row[0]) for row in selected), key=lambda r: (r["published_at"], r["record_id"]))
        for filename, rows in (("fashion_10000.jsonl", selected),
                               ("all_records.jsonl", (json.loads(r[0]) for r in self.db.execute("SELECT payload FROM records ORDER BY published_at,id")))):
            tmp = self.folder / (filename + ".tmp")
            with tmp.open("w", encoding="utf8", newline="\n") as out:
                for row in rows:
                    out.write(dumps(row) + "\n")
            tmp.replace(self.folder / filename)
        manifest = dict(status=status, target=target, exported=len(selected), eligible=self.count(),
            archive_counts=counts, export_counts=dict(Counter(r["record_type"] for r in selected)),
            relevance_counts=dict(Counter(r["fashion_relevance"] for r in selected)),
            author_status_counts=dict(Counter(r["author_status"] for r in selected)),
            processed_posts=dict(self.db.execute("SELECT status,count(*) FROM posts GROUP BY status")),
            pages_captured=self.db.execute("SELECT count(*) FROM pages").fetchone()[0],
            timestamp_basis=dict(Counter(r["timestamp_basis"] for r in selected)),
            start=selected[0]["published_at"] if selected else None,
            end=selected[-1]["published_at"] if selected else None,
            captured_at=stamp(), error=error, source="dcinside", gallery="mf", gallery_name="남자패션",
            synthetic_count=0, sentiment_evaluated=False,
            sampling="Newest board pages backwards; all accessible text posts, comments and replies; no sentiment or popularity filter.",
            caveats=["Parent-context entries are fashion discussion candidates, not confirmed feature mentions.",
                     "Anonymous writers have no stable author key and must not be counted as distinct people.",
                     "Missing comment years are inferred only if unique between post and capture; original date text is preserved.",
                     "Deleted text, media-only and unconfirmed chatter remain archival context and do not fill the target.",
                     "Not a complete platform census; capture time differs from posting time; this archive is not yet model-reviewed."])
        (self.folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf8")
        return manifest


class Client:
    def __init__(self, archive, interval):
        self.archive = archive
        self.session = requests.Session()
        self.session.headers["User-Agent"] = UA
        response = self.session.get(BASE + "/robots.txt", timeout=25)
        response.raise_for_status()
        policy = response.content.decode("utf8")
        (archive.folder / "robots.txt").write_text(policy, encoding="utf8")
        self.rules = RobotFileParser()
        self.rules.parse(policy.splitlines())
        self.interval = max(.35, interval, self.rules.crawl_delay(UA) or 0)
        self.last = 0

    def request(self, url, data=None, referer=None):
        if not self.rules.can_fetch(UA, url):
            raise RuntimeError("robots disallows " + url)
        time.sleep(max(0, self.last + self.interval - time.monotonic()))
        self.last = time.monotonic()
        headers = {"Referer": referer, "X-Requested-With": "XMLHttpRequest"} if referer else {}
        response = self.session.request("POST" if data is not None else "GET", url,
            data=data, headers=headers, timeout=25, allow_redirects=False)
        self.archive.db.execute("INSERT INTO requests VALUES(?,?,?,?,?)", (
            url, "POST" if data is not None else "GET", stamp(), response.status_code,
            hashlib.sha256(response.content).hexdigest()))
        self.archive.db.commit()
        if response.status_code in {401, 403, 429} or response.is_redirect:
            raise RuntimeError("Access stopped; HTTP " + str(response.status_code))
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response


def list_page(client, page):
    url = BASE + "/mgallery/board/lists/?" + urlencode(dict(id="mf", page=page))
    response = client.request(url)
    if response is None:
        return 0
    soup = BeautifulSoup(response.content, "html.parser")
    count = 0
    for row in soup.select("tr.ub-content.us-post"):
        rid = row.get("data-no", "")
        if not rid.isdigit() or row.get("data-type") in {"icon_notice", "icon_survey"}:
            continue
        title, date, replies = row.select_one(".gall_tit a"), row.select_one(".gall_date[title]"), row.select_one(".reply_num")
        if not title or not date:
            continue
        count += 1
        client.archive.db.execute("INSERT OR IGNORE INTO posts(id,listed_at,title,comment_count) VALUES(?,?,?,?)",
            (rid, date["title"], title.get_text(" ", strip=True), int(re.sub(r"\D", "", replies.get_text()) or 0) if replies else 0))
    client.archive.db.execute("INSERT OR REPLACE INTO pages VALUES(?,?,?)", (page, stamp(), count))
    client.archive.db.commit()
    return count


def collect_post(client, rid):
    url = BASE + "/mgallery/board/view/?" + urlencode(dict(id="mf", no=rid))
    response = client.request(url)
    if response is None:
        return "unavailable"
    if not response.content:
        time.sleep(2)
        response = client.request(url)
        if response is None or not response.content:
            return "empty_response"
    soup = BeautifulSoup(response.content, "html.parser")
    body, title = soup.select_one(".write_div"), soup.select_one(".title_subject")
    if body is None or title is None:
        raise RuntimeError("Unexpected article page; stopping instead of bypassing access: " + rid)
    date, writer = soup.select_one(".gallview_head .gall_date[title]"), soup.select_one(".gallview_head .gall_writer")
    raw_date = date["title"] if date else ""
    captured = stamp()
    dt, basis, precision = parse_time(raw_date, None, captured)
    title_text, body_text = title.get_text(" ", strip=True), plain(str(body))
    text = title_text + ("\n" + body_text if body_text else "")
    rel, terms = relevance(text)
    post_key = "dcinside:mf:post:" + rid
    common = dict(source="dcinside", provenance="observed", gallery_id="mf", root_post_id=post_key,
                  native_post_id=rid, observed_at=captured, url=url)
    uid = writer.get("data-uid", "") if writer else ""
    client.archive.save(dict(common, record_id=post_key, native_id=rid, parent_id=None,
        record_type="post", title=title_text, body=body_text, text=text,
        author_key=author(uid), author_status="registered" if uid else "anonymous_unresolved",
        published_at=dt, timestamp_raw=raw_date, timestamp_basis=basis, timestamp_precision=precision,
        fashion_relevance=rel, matched_terms=terms, context_record_id=None, deleted=False))
    token = soup.select_one("#e_s_n_o")
    if token is None:
        raise RuntimeError("Public comment parameters unavailable: " + rid)
    all_comments, seen = [], set()
    for page in range(1, 501):
        payload = dict(id="mf", no=rid, cmt_id="mf", cmt_no=rid, e_s_n_o=token["value"],
                       comment_page=page, sort="D", prevCnt="", _GALLTYPE_="M")
        response = client.request(BASE + "/board/comment/", data=payload, referer=url)
        if response is None:
            raise RuntimeError("Comment endpoint disappeared")
        result = response.json()
        if not isinstance(result, dict) or "comments" not in result:
            raise RuntimeError("Unexpected comment response; stopping")
        comments = result.get("comments") or []
        captured_comments = stamp()
        fresh = [dict(c, captured_at=captured_comments) for c in comments if str(c.get("no", "")) not in seen]
        all_comments.extend(fresh)
        seen.update(str(c.get("no", "")) for c in fresh)
        pagination = BeautifulSoup(result.get("pagination") or "", "html.parser")
        page_numbers = [int(n) for n in re.findall(r"comment_page\((\d+)", str(pagination))]
        page_numbers += [int(a.get_text()) for a in pagination.select("a,em") if a.get_text().isdigit()]
        if not fresh or not comments or page >= max(page_numbers or [1]):
            break
    else:
        raise RuntimeError("Comment pagination limit reached; incomplete thread")
    # Replies can arrive before their parent in an API page. Resolve context independently.
    by_id = {str(c["no"]): c for c in all_comments if c.get("no")
             and str(c["no"]) != "0" and c.get("nicktype") != "COMMENT_BOY"}
    rels = {}
    def comment_relevance(cid, visiting=None):
        if cid in rels:
            return rels[cid]
        visiting = set() if visiting is None else visiting
        if cid in visiting or cid not in by_id:
            return ("unconfirmed", [])
        visiting.add(cid)
        c = by_id[cid]
        parent = str(c.get("c_no") or "")
        parent_basis = comment_relevance(parent, visiting)[0] if parent in by_id else rel
        rels[cid] = relevance(plain(c.get("memo")), parent_basis)
        return rels[cid]
    for cid, c in by_id.items():
        # DC's automated promotional comment is not a community reaction.
        raw = c.get("reg_date", "")
        cdt, cbasis, cprecision = parse_time(raw, dt, c["captured_at"])
        parent = str(c.get("c_no") or "")
        nested = int(c.get("depth") or 0) > 0
        parent_key = "dcinside:mf:comment:" + parent if nested and parent else post_key
        crel, cterms = comment_relevance(cid)
        deleted = c.get("del_yn") == "Y" or str(c.get("is_delete")) == "1"
        uid = c.get("user_id") or ""
        memo = plain(c.get("memo")) if not deleted else ""
        client.archive.save(dict(common, record_id="dcinside:mf:comment:" + cid, native_id=cid,
            parent_id=parent_key, record_type="reply" if nested else "comment", text=memo,
            author_key=author(uid), author_status="registered" if uid else "anonymous_unresolved",
            published_at=cdt, timestamp_raw=raw, timestamp_basis=cbasis, timestamp_precision=cprecision,
            fashion_relevance=crel, matched_terms=cterms, context_record_id=parent_key,
            deleted=deleted, depth=int(c.get("depth") or 0), modified=str(c.get("is_modified")) in {"1", "Y", "True"},
            parent_relation="api_c_no" if nested else "post_comment", captured_comment_at=c["captured_at"],
            media_only=bool(not memo and not deleted), parent_present=parent in by_id if nested else True))
    return "complete"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=int, default=10000)
    parser.add_argument("--folder", type=Path, default=ROOT / "private/dcinside_fashion_10000")
    parser.add_argument("--interval", type=float, default=.45)
    parser.add_argument("--max-pages", type=int, default=300)
    args = parser.parse_args()
    archive = Archive(args.folder)
    client = Client(archive, args.interval)
    done = 0
    empty_responses = 0
    try:
        while archive.count() < args.target:
            pending = archive.db.execute("SELECT id,listed_at FROM posts WHERE status='pending' ORDER BY listed_at DESC,id DESC").fetchone()
            if pending is None:
                page = archive.db.execute("SELECT coalesce(max(page),0)+1 FROM pages").fetchone()[0]
                if page > args.max_pages or not list_page(client, page):
                    break
                continue
            rid = pending[0]
            if pending[1][:10] < START:
                break
            status = collect_post(client, rid)
            empty_responses = empty_responses + 1 if status == "empty_response" else 0
            if empty_responses >= 3:
                raise RuntimeError("Three consecutive empty responses; stopped for access review")
            archive.db.execute("UPDATE posts SET status=?,error=NULL WHERE id=?", (status, rid))
            archive.db.commit()
            done += 1
            if done % 10 == 0:
                report = archive.export(args.target, "collecting")
                print(dumps({k: report[k] for k in ["captured_at", "exported", "archive_counts", "start"]}), flush=True)
        report = archive.export(args.target, "complete" if archive.count() >= args.target else "incomplete")
        print(dumps(report), flush=True)
    except BaseException as exc:
        archive.export(args.target, "stopped", str(exc))
        raise


if __name__ == "__main__":
    main()
