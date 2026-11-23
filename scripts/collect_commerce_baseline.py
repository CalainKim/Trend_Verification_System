#!/usr/bin/env python3
"""속성 키워드마다 네이버 쇼핑 클릭 지수를 주 단위로 길게 받는다.

초기 신호 포착(docs/early-signal/OVERVIEW.md)의 평가 4-(1) "쇼핑몰에서 그 상품이
실제로 팔리기 시작한 날"을 정하는 재료다. 쇼핑몰 순위는 2026-09-06 부터밖에 없어서
과거 사례의 커머스 반응일을 알 수 없다. 네이버 쇼핑 클릭은 쇼핑 쪽 반응이고 공식
API 로 2017-08 부터 받을 수 있어 그 대리 지표로 쓴다.

  한 요청에 키워드 하나     요청 안의 최댓값이 100 이 되는 상대값이라, 키워드마다
                          따로 받아야 자기 흐름(언제 평소보다 튀었나)을 읽을 수 있다
  분야는 패션의류          50000000. 여성의류와 남성의류를 모두 담는다
  entity=unit=week        기존의 일 단위 행과 키가 겹치면 INSERT OR IGNORE 로 조용히
                          버려진다. 주 단위임을 entity 에 적어 따로 둔다

  python scripts/collect_commerce_baseline.py --dry-run        몇 번 부를지만 본다
  python scripts/collect_commerce_baseline.py                  74개 전부 받는다
  python scripts/collect_commerce_baseline.py --only 기모 와플   몇 개만 받는다
"""
import argparse
import dataclasses
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from trend_pipeline import config, storage  # noqa: E402
from trend_pipeline.collectors.naver_shopping import NaverShoppingCollector  # noqa: E402

CATEGORY = "50000000"          # 패션의류
START = "2017-08-01"           # 쇼핑인사이트가 주는 가장 이른 날
ENTITY = f"unit=week;cat={CATEGORY}"


def keywords(only=None) -> list[str]:
    """속성 사전의 표준어 목록. only 를 주면 그것만."""
    attrs = yaml.safe_load((ROOT / "data" / "attributes.yml").read_text(encoding="utf-8"))["attributes"]
    names = [a["canonical"] for a in attrs]
    if only:
        missing = [k for k in only if k not in names]
        if missing:
            raise SystemExit(f"속성 사전에 없다: {missing}")
        names = [k for k in names if k in only]
    return names


def main(argv=None) -> int:
    """키워드마다 주 단위 클릭 지수를 받아 DB 에 넣고 요약을 출력한다."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", nargs="*", help="이 키워드만 받는다")
    ap.add_argument("--end", default=None, help="끝 날짜 (기본: 지난 일요일)")
    ap.add_argument("--dry-run", action="store_true", help="부르지 않고 계획만 출력")
    a = ap.parse_args(argv)

    today = date.today()
    end = a.end or (today - timedelta(days=today.weekday() + 1)).isoformat()   # 지난 일요일
    names = keywords(a.only)
    print(f"분야 {CATEGORY} (패션의류), {START} ~ {end}, 주 단위, 키워드 {len(names)}개 = 호출 {len(names)}번")
    if a.dry_run:
        print("  " + ", ".join(names))
        return 0

    cid, secret = config.naver_credentials()
    shop = NaverShoppingCollector(cid, secret, min_interval_sec=0.3)
    conn = storage.connect()
    storage.init_db(conn)
    run_id = f"commerce-baseline-{uuid.uuid4().hex[:8]}"
    empty, total = [], 0
    try:
        for i, k in enumerate(names, 1):
            recs = list(shop.collect_keyword(CATEGORY, {k: [k]}, START, end,
                                             time_unit="week", run_id=run_id))
            recs = [dataclasses.replace(r, entity=ENTITY) for r in recs]
            n = storage.insert_raw(conn, recs)
            total += n
            nonzero = sum(1 for r in recs if r.metric_value > 0)
            if nonzero == 0:
                empty.append(k)
            print(f"  [{i:>2}/{len(names)}] {k:<8} {len(recs):>4}주 받음, 새로 {n:>4}행, 0 이 아닌 주 {nonzero}")
    finally:
        shop.close() if hasattr(shop, "close") else None
        conn.close()
    print(f"새로 넣은 행 {total}. run_id {run_id}")
    if empty:
        print(f"클릭이 한 번도 잡히지 않은 키워드 {len(empty)}개 (기준점으로 쓸 수 없다): {', '.join(empty)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
