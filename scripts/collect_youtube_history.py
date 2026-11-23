#!/usr/bin/env python3
"""커머스 반응일 앞뒤의 유튜브 업로드 수를 4주 단위로 받는다 (공식 Data API).

초기 신호 포착(docs/early-signal/OVERVIEW.md) 평가의 소셜 쪽 재료다. 과거를 기간
지정으로 셀 수 있는 공식 API 가 유튜브뿐이라 과거 검증은 이것으로 한다.

  무엇을 세나      "키워드 코디"로 검색해 그 4주 사이에 올라온 영상 수. 조회수는 지금까지
                 쌓인 값이라 미래가 섞인다. 올린 날짜는 바뀌지 않으니 업로드 수를 센다
  어느 기간을      커머스 반응일마다 앞 80주(4주 블록 20개)와 반응 직후 4주. 규칙 C 로
                 "작년 같은 시기 대비"를 재려면 그만큼 거슬러 가야 한다
  공통 격자        블록은 2016-01-04 부터 4주씩 자른 같은 격자를 쓴다. 한 키워드에 반응일이
                 둘이어도 겹치는 블록은 한 번만 받는다
  한도             검색은 하루 100번이 끝이다. 받은 블록은 DB 에 남고 다시 받지 않으며,
                 한도에 걸리면 저장하고 멈춘다. 다음 날 같은 명령으로 이어 받는다
  넘침             한 블록에 영상이 많으면 MAX_PAGES 쪽(50개씩)까지만 세고 capped 를 남긴다
  한계             지금 검색에 나오는 영상만 셀 수 있다. 그동안 지워진 옛 영상은 빠진다

  python scripts/collect_youtube_history.py --plan     몇 번 부를지만 본다
  python scripts/collect_youtube_history.py            한도까지 받는다
"""
import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from trend_pipeline import storage  # noqa: E402
from trend_pipeline.models import RawRecord  # noqa: E402

GRID0 = date(2016, 1, 4)        # 공통 격자의 시작 (월요일)
BLOCK = timedelta(weeks=4)
BEFORE, AFTER = 20, 1           # 반응일 앞 블록 수, 뒤 블록 수
MAX_PAGES = 4
SUFFIX = " 코디"
ENTITY = "q=코디;block=28d"
API = "https://www.googleapis.com/youtube/v3/search"


class QuotaExceeded(Exception):
    """하루 검색 한도를 다 썼다."""


def api_key() -> str:
    """.env 에서 YOUTUBE_API_KEY 를 읽는다. 값은 출력하지 않는다."""
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("YOUTUBE_API_KEY="):
            k = line.split("=", 1)[1].strip().strip("'\"")
            if k:
                return k
    raise SystemExit(".env 에 YOUTUBE_API_KEY 가 없다")


def block_of(d: date) -> date:
    """d 가 들어 있는 격자 블록의 시작 날짜."""
    return GRID0 + BLOCK * ((d - GRID0) // BLOCK)


def plan() -> list[tuple[str, date]]:
    """받아야 할 (키워드, 블록 시작) 목록. 반응일 순으로 겹침 없이."""
    rows = list(csv.DictReader((ROOT / "docs" / "early-signal" / "commerce-onsets.csv").open(encoding="utf-8")))
    want: list[tuple[str, date]] = []
    seen = set()
    for r in sorted(rows, key=lambda r: r["onset_week"]):
        b0 = block_of(date.fromisoformat(r["onset_week"]))
        for k in range(-BEFORE, AFTER + 1):
            item = (r["keyword"], b0 + BLOCK * k)
            if item[1] >= GRID0 and item not in seen:
                seen.add(item)
                want.append(item)
    return want


def done(conn) -> set[tuple[str, date]]:
    """이미 받은 블록."""
    return {(k, date.fromisoformat(o[:10])) for k, o in conn.execute(
        "select keyword_raw, observed_at from signal_raw where channel='youtube' and entity=?", (ENTITY,))}


def count(key: str, keyword: str, start: date) -> tuple[int, int, bool]:
    """그 블록에 올라온 영상 수, 쓴 호출 수, 넘침 여부."""
    params = {"part": "id", "q": keyword + SUFFIX, "type": "video", "regionCode": "KR",
              "relevanceLanguage": "ko", "maxResults": 50, "key": key,
              "publishedAfter": f"{start.isoformat()}T00:00:00Z",
              "publishedBefore": f"{(start + BLOCK).isoformat()}T00:00:00Z"}
    n, calls, token = 0, 0, None
    while calls < MAX_PAGES:
        if token:
            params["pageToken"] = token
        try:
            r = json.load(urllib.request.urlopen(API + "?" + urllib.parse.urlencode(params), timeout=30))
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            if e.code == 403 and "quota" in body.lower():
                raise QuotaExceeded() from e
            raise
        calls += 1
        n += len(r.get("items", []))
        token = r.get("nextPageToken")
        if not token:
            return n, calls, False
        time.sleep(0.2)
    return n, calls, True


def main(argv=None) -> int:
    """남은 블록을 한도까지 받는다."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true", help="부르지 않고 남은 양만 출력")
    ap.add_argument("--limit", type=int, default=100, help="이번에 쓸 최대 호출 수")
    a = ap.parse_args(argv)
    conn = storage.connect()
    storage.init_db(conn)
    todo = [x for x in plan() if x not in done(conn)]
    kws = sorted({k for k, _ in plan()})
    print(f"키워드 {len(kws)}개, 블록 전체 {len(plan())}개, 남은 블록 {len(todo)}개 (블록당 1~{MAX_PAGES}번 호출)")
    if a.plan or not todo:
        conn.close()
        return 0
    key = api_key()
    run_id = f"youtube-history-{uuid.uuid4().hex[:8]}"
    used = got = 0
    try:
        for kw, start in todo:
            if used + MAX_PAGES > a.limit:
                break
            n, calls, capped = count(key, kw, start)
            used += calls
            storage.insert_raw(conn, [RawRecord(
                channel="youtube", keyword_raw=kw, metric_type="upload_count", metric_value=n,
                observed_at=start.isoformat(), entity=ENTITY, run_id=run_id,
                metadata={"query": kw + SUFFIX, "block_days": 28, "pages": calls, "capped": capped,
                          "source": "YouTube Data API v3 search.list"})])
            got += 1
            print(f"  {kw:<8} {start}  {n:>3}개{' (넘침)' if capped else ''}  호출 {calls}")
    except QuotaExceeded:
        print("하루 검색 한도에 걸렸다. 받은 데까지 저장했다. 내일 같은 명령으로 이어 받는다")
    finally:
        conn.close()
    print(f"이번에 받은 블록 {got}개, 쓴 호출 {used}번, 남은 블록 {len(todo) - got}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
