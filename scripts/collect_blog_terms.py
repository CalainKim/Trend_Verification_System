#!/usr/bin/env python3
"""패션 블로그 글의 낱말 빈도를 날짜별로 모은다 (NAVER API HUB 블로그 검색).

개요 2번 (나) "아무도 몰랐던 게 새로 등장할 때"를 앞으로 지켜보기 위한 수집이다.
블로그 검색은 기간 지정이 없고 최신순 1,000건까지만 준다. "코디"처럼 글이 많은 말은
최신 1,000건이 몇 시간 치밖에 안 되어, 하루 한 번으로는 하루를 다 못 담는다(2026-11-23
첫 실행에서 어제 글 0개). 그래서 3시간마다 최신 글을 받아 쌓는다.

  넓은 검색어    QUERIES. 특정 상품을 정해 두지 않고 패션 글 전체를 훑는다
  원문은 버린다  글마다 주소의 지문(SHA-1)과 작성일만 기억해 같은 글을 두 번 세지 않는다.
                제목과 요약에서 뽑은 낱말의 "나온 글 수"만 날짜별로 더한다. 약관의 보관과
                재배포 조항을 아직 원문으로 확인하지 못해 원문을 남기지 않는다
  AI 미사용     낱말은 규칙으로 뽑는다 (early_signal.tokens)
  하루 마감     오늘 이전 날짜는 다음 실행 때 signal_raw 로 옮긴다 (channel=naver_blog,
                metric=post_count). 낱말은 entity=term 으로 그날 3글 이상에 나온 말만,
                검색어별 글 수는 entity=posts;q=<검색어>
  빈틈 표시     한 번에 받은 1,000건이 이전 실행에서 본 글까지 닿지 못하면 그 사이를
                놓친 것이다. 그날 몇 번 놓쳤는지 metadata.gaps 에 남긴다
  한도          검색어 하나에 최대 10번. 8개 × 하루 8번 = 640번, 한도는 25,000번

  python scripts/collect_blog_terms.py
"""
import hashlib
import json
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from early_signal.tokens import terms  # noqa: E402
from trend_pipeline import config, storage  # noqa: E402
from trend_pipeline.models import RawRecord  # noqa: E402

QUERIES = ["코디", "데일리룩", "OOTD", "오오티디", "공항패션", "하울", "요즘 유행", "패션 추천"]
API = "https://naverapihub.apigw.ntruss.com/search/v1/blog"
MIN_POSTS = 3

SCHEMA = """
create table if not exists blog_seen (h text primary key, day text, q text);
create table if not exists blog_acc (day text, term text, n integer, primary key (day, term));
create table if not exists blog_posts (day text, q text, n integer, gaps integer default 0,
                                       primary key (day, q));
create table if not exists blog_closed (day text primary key);
"""


def latest(cid: str, sec: str, query: str, seen) -> tuple[list[dict], int, bool]:
    """최신 글을 받는다. 이미 본 글에 닿으면 멈춘다. (새 글, 호출 수, 이전에 본 글까지 닿았나)"""
    new, calls = [], 0
    for start in range(1, 1001, 100):
        url = API + "?" + urllib.parse.urlencode(
            {"query": query, "display": 100, "start": start, "sort": "date", "format": "json"})
        req = urllib.request.Request(url, headers={"X-NCP-APIGW-API-KEY-ID": cid, "X-NCP-APIGW-API-KEY": sec})
        items = json.load(urllib.request.urlopen(req, timeout=30)).get("items", [])
        calls += 1
        hit_seen = False
        for it in items:
            h = hashlib.sha1(it.get("link", "").encode()).hexdigest()
            if seen(h):
                hit_seen = True
                continue
            new.append({"h": h, "day": it.get("postdate", ""),
                        "text": f"{it.get('title', '')} {it.get('description', '')}"})
        if hit_seen or len(items) < 100:
            return new, calls, hit_seen
        time.sleep(0.15)
    return new, calls, False


def close_days(db: sqlite3.Connection, conn, run_id: str) -> int:
    """오늘 이전의 마감 안 된 날을 signal_raw 로 옮긴다."""
    today = date.today().strftime("%Y%m%d")
    days = [d for (d,) in db.execute(
        "select distinct day from blog_posts where day < ? and day not in (select day from blog_closed)", (today,))]
    moved = 0
    for d in days:
        iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        recs = [RawRecord(channel="naver_blog", keyword_raw=q, metric_type="post_count", metric_value=n,
                          observed_at=iso, entity=f"posts;q={q}", run_id=run_id, metadata={"gaps": g})
                for q, n, g in db.execute("select q, n, gaps from blog_posts where day=?", (d,))]
        recs += [RawRecord(channel="naver_blog", keyword_raw=t, metric_type="post_count", metric_value=n,
                           observed_at=iso, entity="term", run_id=run_id)
                 for t, n in db.execute("select term, n from blog_acc where day=? and n>=?", (d, MIN_POSTS))]
        moved += storage.insert_raw(conn, recs)
        db.execute("insert into blog_closed values (?)", (d,))
        db.execute("delete from blog_acc where day=?", (d,))      # 마감한 날의 누적은 지운다
        db.execute("delete from blog_seen where day < ?", (d,))   # 지난 지문도 지운다
    db.commit()
    return moved


def main(argv=None) -> int:
    """한 번 돌 때마다 검색어별 새 글을 받아 날짜별 누적에 더하고, 지난 날을 마감한다."""
    cid, sec = config.naver_credentials()
    conn = storage.connect()
    storage.init_db(conn)
    db = conn            # 같은 DB 파일에 작업용 표를 둔다 (git 에 올라가지 않는다)
    db.executescript(SCHEMA)
    run_id = f"blog-terms-{uuid.uuid4().hex[:8]}"
    first_run = db.execute("select count(*) from blog_seen").fetchone()[0] == 0
    used = 0
    for q in QUERIES:
        try:
            new, calls, reached = latest(cid, sec, q,
                                         lambda h: db.execute("select 1 from blog_seen where h=?", (h,)).fetchone())
        except urllib.error.HTTPError as e:
            print(f"  {q}: HTTP {e.code} {e.read().decode(errors='replace')[:120]}")
            continue
        used += calls
        per_day: dict[str, int] = {}
        for p in new:
            db.execute("insert or ignore into blog_seen values (?, ?, ?)", (p["h"], p["day"], q))
            per_day[p["day"]] = per_day.get(p["day"], 0) + 1
            for t in terms(p["text"]):
                db.execute("insert into blog_acc values (?, ?, 1) on conflict(day, term) do update set n=n+1",
                           (p["day"], t))
        gap = 0 if (reached or first_run) else 1
        for d, n in per_day.items():
            db.execute("insert into blog_posts values (?, ?, ?, 0) on conflict(day, q) do update set n=n+?",
                       (d, q, n, n))
        if gap and new:
            db.execute("update blog_posts set gaps=gaps+1 where day=? and q=?", (max(per_day), q))
        db.commit()
        print(f"  {q:<8} 새 글 {len(new):>4}개  호출 {calls}{'  (빈틈 가능)' if gap else ''}")
    moved = close_days(db, conn, run_id)
    conn.close()
    print(f"호출 {used}번. 마감해 옮긴 행 {moved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
