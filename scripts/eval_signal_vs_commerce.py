#!/usr/bin/env python3
"""신호(지금은 네이버 검색)가 커머스 반응일보다 먼저 왔는지 채점하고 보고서를 쓴다.

신호 시작 주는 커머스와 같은 규칙 C 로 뽑는다(같은 잣대로 재야 비교가 공정하다).
소셜 자료가 생기면 --signal 로 채널만 바꿔 같은 채점을 돌린다.

출력  docs/early-signal/eval-<신호>.md    결과 요약
      docs/early-signal/eval-<신호>.png   앞선 날수 분포와 사례 그림

  python scripts/eval_signal_vs_commerce.py               검색(naver_datalab)
  python scripts/eval_signal_vs_commerce.py --horizon 13  석 달 안만 인정
"""
import argparse
import sqlite3
import statistics
import sys
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from early_signal.evaluate import score  # noqa: E402
from early_signal.onset import anomaly_weeks, fill_weeks, flags, onsets  # noqa: E402
from find_commerce_onsets import GENERIC  # noqa: E402

OUT = ROOT / "docs" / "early-signal"
FONT = "/System/Library/Fonts/AppleSDGothicNeo.ttc"
SIGNALS = {"search": ("naver_datalab", "unit=week", "네이버 검색")}
COMMERCE = ("naver_shopping", "unit=week;cat=50000000")


def load(conn, channel, entity):
    """키워드별 {주: 값}."""
    out = {}
    for k, o, v in conn.execute("select keyword_raw, observed_at, metric_value from signal_raw "
                                "where channel=? and entity=?", (channel, entity)):
        out.setdefault(k, {})[date.fromisoformat(o[:10])] = v
    return out


def chart(sc, sig_data, com_data, label, path):
    """앞선 날수 분포와 미리 잡은 사례 넷을 그린다."""
    try:
        F, f2 = ImageFont.truetype(FONT, 22), ImageFont.truetype(FONT, 15)
    except OSError:
        F = f2 = ImageFont.load_default()
    W = 1520
    img = Image.new("RGB", (W, 760), "white")
    d = ImageDraw.Draw(img)
    # 분포: 2주 단위 막대
    d.text((40, 14), f"앞선 날수 분포 ({label}이 커머스보다 며칠 먼저)", font=F, fill="black")
    bins = [0] * 14
    for x in sc.leads_days:
        bins[min(x // 14, 13)] += 1
    mx = max(bins) or 1
    for i, b in enumerate(bins):
        x0 = 60 + i * 100
        h = 220 * b / mx
        d.rectangle((x0, 280 - h, x0 + 70, 280), fill="#1c64f2")
        d.text((x0 + 25, 282), str(b), font=f2, fill="#333")
        d.text((x0, 304), f"{i*2}~{i*2+2}주", font=f2, fill="#666")
    # 사례 넷
    cases = sorted(sc.caught, key=lambda c: -(c[1] - c[2]).days)[:4]
    for j, (k, t, s) in enumerate(cases):
        ox, oy = (j % 2) * (W // 2), 350 + (j // 2) * 200
        L, T, R, B = ox + 50, oy + 34, ox + W // 2 - 20, oy + 180
        d.text((ox + 50, oy + 4), f"{k}: {label} {s} → 커머스 {t} ({(t - s).days}일 먼저)", font=f2, fill="black")
        lo, hi = date(t.year - 2, 1, 1), date(t.year + 1, 12, 31)

        def xy(series):
            pts = sorted((w, v) for w, v in series.items() if lo <= w <= hi)
            return [(L + (R - L) * (w - lo).days / (hi - lo).days, B - (B - T) * v / 100) for w, v in pts]
        for series, col in ((com_data.get(k, {}), "#d9480f"), (sig_data.get(k, {}), "#1c64f2")):
            p = xy(series)
            if len(p) > 1:
                d.line(p, fill=col, width=2)
        for dt, col in ((s, "#1c64f2"), (t, "#d9480f")):
            x = L + (R - L) * (dt - lo).days / (hi - lo).days
            d.line((x, T, x, B), fill=col, width=1)
        d.line((L, B, R, B), fill="#999")
    d.text((40, 735), f"파랑: {label}   주황: 쇼핑 클릭   세로선: 각 시작 주", font=f2, fill="#666")
    img.save(path)


def main(argv=None) -> int:
    """채점하고 보고서와 그림을 쓴다."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--signal", default="search", choices=sorted(SIGNALS))
    ap.add_argument("--horizon", type=int, default=26)
    a = ap.parse_args(argv)
    ch, ent, label = SIGNALS[a.signal]
    conn = sqlite3.connect(ROOT / "data" / "signals.sqlite")

    com_all = load(conn, *COMMERCE)
    com_bad = anomaly_weeks(com_all)
    com = {k: v for k, v in com_all.items() if k not in GENERIC}
    truth = {k: [o.week for o in onsets(k, v, com_bad)] for k, v in com.items()}
    weeks = {k: [f[0] for f in flags(fill_weeks(v))] for k, v in com.items()}

    sig_all = load(conn, ch, ent)
    sig_bad = anomaly_weeks(sig_all)
    sig = {k: [o.week for o in onsets(k, v, sig_bad)] for k, v in sig_all.items() if k in com}

    sc = score(sig, truth, weeks, com_bad, a.horizon)
    leads = sorted(sc.leads_days)
    med = statistics.median(leads) if leads else 0
    lines = [
        f"# {label} 신호가 커머스 반응보다 먼저 왔나",
        "",
        f"{date.today()} 실행. `scripts/eval_signal_vs_commerce.py --signal {a.signal} --horizon {a.horizon}`",
        "",
        "## 결과",
        "",
        "| 항목 | 값 |",
        "| --- | --- |",
        f"| 커머스 반응일 (정답) | {sc.n_truth}개 |",
        f"| 그중 {label}이 {a.horizon}주 안에 미리 잡은 것 | {sc.n_caught}개 ({sc.recall:.0%}) |",
        f"| 놓친 비율 | {1 - sc.recall:.0%} |",
        f"| 앞선 날수 중간값 | {med:.0f}일 |",
        f"| {label} 신호 (채점 가능한 것) | {sc.n_signal}개 |",
        f"| 그중 커머스 반응이 뒤따른 것 (적중률) | {sc.n_signal_hit}개 ({sc.precision:.0%}) |",
        f"| 헛경보 비율 | {1 - sc.precision:.0%} |",
        f"| 우연 기준 (아무 주나 골랐을 때 {a.horizon}주 안에 반응이 올 확률) | {sc.chance:.1%} |",
        "",
        "## 미리 잡은 사례",
        "",
        "| 키워드 | 신호 | 커머스 반응 | 앞선 날수 |",
        "| --- | --- | --- | --- |",
    ] + [f"| {k} | {s} | {t} | {(t - s).days} |" for k, t, s in sorted(sc.caught, key=lambda c: c[1])] + [
        "",
        "## 놓친 사례",
        "",
        ", ".join(f"{k} {t}" for k, t in sc.missed) or "없음",
        "",
        "## 헛경보",
        "",
        ", ".join(f"{k} {x}" for k, x in sc.false_alarms) or "없음",
        "",
        "## 읽을 때 주의",
        "",
        f"- 검색 자료 이상 구간 {len(sig_bad)}주, 커머스 자료 이상 구간 {len(com_bad)}주를 뺐다.",
        "- 검색은 패션 분야로 좁힐 수 없어 뜻이 여럿인 말(울, 타이, 커브 등)은 다른 검색이 섞인다.",
        "- 커머스 반응일은 네이버 쇼핑 클릭으로 대신한 값이다. 실제 쇼핑몰 판매와 다를 수 있다.",
    ]
    (OUT / f"eval-{a.signal}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    chart(sc, sig_all, com_all, label, OUT / f"eval-{a.signal}.png")
    print("\n".join(lines[6:17]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
