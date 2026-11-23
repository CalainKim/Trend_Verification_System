#!/usr/bin/env python3
"""키워드마다 커머스 반응일(팔리기 시작한 날)을 규칙 C 로 뽑아 CSV 와 그림으로 낸다.

입력  DB 의 주 단위 쇼핑 클릭 지수 (scripts/collect_commerce_baseline.py 가 받은 것)
출력  docs/early-signal/commerce-onsets.csv   키워드, 반응일, 작년 대비 배수, 최근 평균, 이어진 주
      docs/early-signal/commerce-onsets.png   몇 키워드의 흐름 위에 반응일을 표시한 그림

  python scripts/find_commerce_onsets.py
  python scripts/find_commerce_onsets.py --plot 기모 셔링 코르셋
"""
import argparse
import csv
import sqlite3
import sys
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from early_signal.onset import anomaly_weeks, onsets  # noqa: E402

ENTITY = "unit=week;cat=50000000"
# 늘 검색되는 대분류. 유행의 단위가 아니라 기준점에서 뺀다 (2026-11-23 첫 목록, 사용자 검토 대상)
GENERIC = ("긴팔", "반팔", "티셔츠", "셔츠", "니트", "탑")
OUT = ROOT / "docs" / "early-signal"
FONT = "/System/Library/Fonts/AppleSDGothicNeo.ttc"


def load(conn) -> dict[str, dict[date, float]]:
    """키워드별 {주: 값}."""
    out: dict[str, dict[date, float]] = {}
    for k, o, v in conn.execute(
            "select keyword_raw, observed_at, metric_value from signal_raw "
            "where channel='naver_shopping' and entity=? order by observed_at", (ENTITY,)):
        out.setdefault(k, {})[date.fromisoformat(o[:10])] = v
    return out


def plot(data, found, names, path: Path) -> None:
    """키워드마다 흐름을 그리고 반응일에 세로 표시를 단다."""
    try:
        F, f2 = ImageFont.truetype(FONT, 22), ImageFont.truetype(FONT, 15)
    except OSError:
        F = f2 = ImageFont.load_default()
    W, H, cols = 760, 250, 2
    rows = (len(names) + cols - 1) // cols
    img = Image.new("RGB", (W * cols, H * rows), "white")
    d = ImageDraw.Draw(img)
    t0, t1 = 2017.58, 2026.95

    def x_of(L, R, dt):
        yr = dt.year + (dt.timetuple().tm_yday - 1) / 365
        return L + (R - L) * (yr - t0) / (t1 - t0)

    for i, k in enumerate(names):
        ox, oy = (i % cols) * W, (i // cols) * H
        L, T, R, B = ox + 50, oy + 40, ox + W - 20, oy + H - 40
        ks = [o for o in found if o.keyword == k]
        d.text((ox + 50, oy + 8), f"{k}  반응일 {len(ks)}번", font=F, fill="black")
        d.line((L, B, R, B), fill="#999")
        for y in range(2018, 2027):
            x = x_of(L, R, date(y, 1, 1))
            d.text((x - 18, B + 8), str(y), font=f2, fill="#666")
        for o in ks:
            x = x_of(L, R, o.week)
            d.line((x, T, x, B), fill="#1c64f2", width=2)
        pts = [(x_of(L, R, w), B - (B - T) * v / 100) for w, v in sorted(data.get(k, {}).items())]
        if len(pts) > 1:
            d.line(pts, fill="#d9480f", width=2)
    img.save(path)


def main(argv=None) -> int:
    """반응일을 뽑아 저장하고 요약을 출력한다."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plot", nargs="*", default=["기모", "하프집업", "셔링", "피그먼트", "코르셋", "와플"])
    a = ap.parse_args(argv)
    conn = sqlite3.connect(ROOT / "data" / "signals.sqlite")
    allk = load(conn)
    bad = anomaly_weeks(allk)               # 자료 이상 구간은 대분류까지 모두 넣어 잰다
    data = {k: v for k, v in allk.items() if k not in GENERIC}
    found = [o for k in sorted(data) for o in onsets(k, data[k], bad)]
    if bad:
        print(f"자료 이상 구간 {len(bad)}주: {min(bad)} ~ {max(bad)}")
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "commerce-onsets.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["keyword", "onset_week", "ratio_vs_last_year", "level_4w", "weeks_on"])
        for o in found:
            w.writerow([o.keyword, o.week.isoformat(), o.ratio, o.level, o.weeks_on])
    plot(data, found, a.plot, OUT / "commerce-onsets.png")
    per = {k: sum(1 for o in found if o.keyword == k) for k in data}
    print(f"키워드 {len(data)}개 (대분류 {len(GENERIC)}개 제외), 커머스 반응일 {len(found)}개")
    print(f"  한 번도 안 잡힌 키워드 {sum(1 for v in per.values() if v == 0)}개")
    print(f"  잡힌 횟수가 많은 키워드: " + ", ".join(f"{k} {n}" for k, n in sorted(per.items(), key=lambda x: -x[1])[:8]))
    for k in a.plot:
        print(f"  {k}: " + (", ".join(o.week.isoformat() for o in found if o.keyword == k) or "없음"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
