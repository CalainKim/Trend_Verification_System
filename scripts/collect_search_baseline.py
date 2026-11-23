#!/usr/bin/env python3
"""속성 키워드마다 네이버 검색어 트렌드를 주 단위로 길게 받는다.

초기 신호 포착(docs/early-signal/OVERVIEW.md)의 방법 A. 소셜 API 는 과거 몇 년 치를
주지 않아서, 먼저 "검색이 쇼핑 클릭보다 먼저 움직이나"로 평가 틀 전체를 완성한다.
소셜 자료가 들어오면 같은 틀에 넣는다.

  쇼핑 클릭과 같은 조건   키워드 하나씩, 표준어 하나, 주 단위. 요청 안의 최댓값이 100 인
                        상대값이라 키워드마다 따로 받는다
  2016-01 부터           검색어 트렌드가 주는 가장 이른 날
  entity=unit=week       기존 일 단위 행과 키가 겹치지 않게 한다
  주의                   검색은 쇼핑과 달리 패션 분야로 좁힐 수 없다. "울", "타이",
                        "커브"처럼 뜻이 여럿인 말은 패션이 아닌 검색도 섞인다

  python scripts/collect_search_baseline.py --dry-run
  python scripts/collect_search_baseline.py
"""
import argparse
import dataclasses
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from trend_pipeline import config, storage  # noqa: E402
from trend_pipeline.collectors.naver_datalab import NaverDataLabCollector  # noqa: E402
from collect_commerce_baseline import keywords  # noqa: E402

START = "2016-01-01"
ENTITY = "unit=week"


def main(argv=None) -> int:
    """키워드마다 주 단위 검색 지수를 받아 DB 에 넣는다."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    today = date.today()
    end = (today - timedelta(days=today.weekday() + 1)).isoformat()
    names = keywords(a.only)
    print(f"검색어 트렌드 {START} ~ {end}, 주 단위, 키워드 {len(names)}개 = 호출 {len(names)}번")
    if a.dry_run:
        return 0
    cid, secret = config.naver_credentials()
    c = NaverDataLabCollector(cid, secret, min_interval_sec=0.3)
    conn = storage.connect()
    storage.init_db(conn)
    run_id = f"search-baseline-{uuid.uuid4().hex[:8]}"
    total, empty = 0, []
    try:
        for i, k in enumerate(names, 1):
            recs = list(c.collect({k: [k]}, START, end, time_unit="week", run_id=run_id))
            recs = [dataclasses.replace(r, entity=ENTITY) for r in recs]
            n = storage.insert_raw(conn, recs)
            total += n
            if not any(r.metric_value > 0 for r in recs):
                empty.append(k)
            print(f"  [{i:>2}/{len(names)}] {k:<8} {len(recs):>4}주, 새로 {n:>4}행")
    finally:
        conn.close()
    print(f"새로 넣은 행 {total}. run_id {run_id}")
    if empty:
        print(f"검색이 한 번도 잡히지 않은 키워드: {', '.join(empty)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
