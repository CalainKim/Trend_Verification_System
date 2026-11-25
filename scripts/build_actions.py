#!/usr/bin/env python3
"""이번 주 신호를 가상 셀러의 상품과 재고에 맞춰 행동을 제안하는 화면을 만든다.

입력
  build/frontend_data.js        유형별 주간 추적(TRACK), 유형별 순위표(P), 주(WEEK)
  data/mock/seller_catalog.json 가상 셀러의 상품, 재고, 7일 판매, 리드타임
출력
  HTML 한 장. 웹 배포판에서는 /app/actions/ 에 두어 모니터와 같은 비밀번호 뒤에 있다.

--link 를 주면 모니터 화면(app/index.html)에 이 화면으로 가는 버튼을 붙인다.
화면 글자는 anonymize_web 을 거쳐 쇼핑몰 이름이 남지 않는다.

  python scripts/build_actions.py -o build/web/app/actions/index.html --link build/web/app/index.html
"""
import argparse
import html
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from trend_poc.actions import (BOOST, CLEAR, HOLD, KEEP, ONBOARD, ORDER, REORDER,  # noqa: E402
                               SOURCE, WATCH, plan)
from anonymize_web import anonymize, leftovers  # noqa: E402

DATA = ROOT / "build" / "frontend_data.js"
CATALOG = ROOT / "data" / "mock" / "seller_catalog.json"

# 행동마다 색. 급한 것일수록 진하다
COLOR = {REORDER: "#d9480f", BOOST: "#2b8a3e", ONBOARD: "#1c64f2", SOURCE: "#5f3dc4",
         CLEAR: "#c2255c", KEEP: "#495057", HOLD: "#868e96", WATCH: "#adb5bd"}
PURPOSE = ("MD 가 매주 기획 회의 전에, 이번 주 신호 가운데 노출을 늘릴 것, 리오더할 것, "
           "새로 들일 것, 재고를 털 것을 고르도록 돕습니다.")


def read_const(src: str, name: str):
    """frontend_data.js 에서 const NAME = {...}; 한 줄을 읽어 파이썬 값으로 돌려준다."""
    m = re.search(rf"const {name} = (.*?);\n", src, re.S)
    if not m:
        raise SystemExit(f"{DATA} 에 {name} 이 없다. scripts/export_frontend.py 를 먼저 돌린다")
    return json.loads(m.group(1))


def market_refs(rows: list, brand: str | None = None, n: int = 3) -> list[dict]:
    """유형 순위표에서 새로 들어왔거나 많이 오른 상품을 골라 참고 상품으로 돌려준다."""
    out = []
    for r in rows:
        rank, prev, b, name = r[0], r[1], r[2], r[3]
        if brand and b != brand:
            continue
        rise = None if prev is None else prev - rank
        if prev is not None and rise <= 0:
            continue
        out.append({"rank": rank, "prev": prev, "brand": b, "name": name, "rise": rise})
    out.sort(key=lambda x: (x["prev"] is not None, -(x["rise"] or 0), x["rank"]))
    return out[:n]


def esc(s) -> str:
    """HTML 에 넣어도 안전하게 바꾼다."""
    return html.escape(str(s), quote=True)


def chip(text: str, color: str, solid: bool = False) -> str:
    """색 알약 하나."""
    if solid:
        return f'<span class="chip solid" style="--c:{color}">{esc(text)}</span>'
    return f'<span class="chip" style="--c:{color}">{esc(text)}</span>'


def card(r: dict, track: dict, P: dict) -> str:
    """유형 하나의 행동 카드."""
    tr = track[r["type"]]
    tops = " → ".join(str(x) for x in tr.get("tops", [])[-4:])
    weeks = [w[5:].replace("-", "/") for w in tr.get("weeks", [])[-4:]]
    share = r.get("top_brand_share") or 0
    sig = [("TOP100 안 상품 수", f"{tops}", f"{weeks[0]} ~ {weeks[-1]}" if weeks else ""),
           ("후보로 잡힌 주", f"{tr.get('streak', 0)}주 연속", tr.get("direction", "")),
           ("이번 주 오른 브랜드", f"{(tr.get('brands') or [0])[-1]}곳",
            f"최다 {r['top_brand']} {share:.0%}" if r.get("top_brand") else "")]
    sig_html = "".join(f'<div class="kv"><span class="k">{esc(k)}</span><b>{esc(v)}</b>'
                       f'<small>{esc(s)}</small></div>' for k, v, s in sig)
    if r["carried"]:
        s = r["stock"]
        cover = "충분" if math.isinf(s["cover_days"]) else f"{s['cover_days']:.0f}일 치"
        mine = [("취급 상품", f"{s['skus']}개", ""), ("재고", f"{s['stock']:,}장", cover),
                ("최근 7일 판매", f"{s['sold_7d']:,}장", f"하루 {s['daily']:.1f}장"),
                ("리드타임", f"{s['lead_time_days']}일", "")]
        mine_html = "".join(f'<div class="kv"><span class="k">{esc(k)}</span><b>{esc(v)}</b>'
                            f'<small>{esc(x)}</small></div>' for k, v, x in mine)
    else:
        mine_html = '<div class="kv wide"><span class="k">내 상품</span><b>취급하지 않음</b><small>가상 셀러 기준</small></div>'
    refs = ""
    if r["action"] in (ONBOARD, SOURCE):
        items = market_refs(P.get(r["type"], []), r.get("target") if r["action"] == ONBOARD else None)
        if items:
            li = "".join(
                f'<li><span class="rk">{x["rank"]}위</span>'
                f'<span class="mv">{"신규" if x["prev"] is None else "▲" + str(x["rise"])}</span>'
                f'<span class="br">{esc(x["brand"])}</span><span class="nm">{esc(x["name"])}</span></li>'
                for x in items)
            refs = f'<div class="refs"><p class="lbl">참고할 시장 상품 (이번 주 순위)</p><ul>{li}</ul></div>'
    qty = f'<span class="qty">약 {r["qty"]:,}장</span>' if r.get("qty") else ""
    color = COLOR[r["action"]]
    return f'''
<article class="card" style="--c:{color}">
  <header><h3>{esc(r["type"])}</h3>{chip(r["action"], color, True)}{qty}<span class="sig">신호: {esc(r["signal"])}</span></header>
  <p class="why">{esc(r["reason"])}</p>
  <div class="cols">
    <section><p class="lbl">시장 신호</p><div class="grid">{sig_html}</div></section>
    <section><p class="lbl">내 상품 (가상)</p><div class="grid">{mine_html}</div></section>
  </div>
  {refs}
</article>'''


RULES = [
    ("확대 또는 유지", "취급, 재고 부족", REORDER, "리드타임 안에 바닥나기 전에 채웁니다"),
    ("확대", "취급, 재고 넉넉", BOOST, "이미 있는 재고로 수요를 받습니다"),
    ("유지", "취급, 재고 넉넉", KEEP, "지금 운영을 이어 갑니다"),
    ("확대 또는 유지", "미취급, 한 브랜드 몫 35% 이상", ONBOARD, "그 브랜드를 들이는 쪽이 빠릅니다"),
    ("확대 또는 유지", "미취급, 여러 브랜드로 퍼짐", SOURCE, "비슷한 상품을 직접 들입니다"),
    ("약함 또는 축소", "취급, 재고 45일 치 초과", CLEAR, "묶음, 할인으로 먼저 줄입니다"),
    ("약함, 축소, 브랜드 쏠림", "취급", HOLD, "추가 발주를 미룹니다"),
    ("약함 또는 브랜드 쏠림", "미취급", WATCH, "들일 이유가 아직 약합니다"),
]


def page(rows: list, track: dict, P: dict, week: dict, catalog: dict) -> str:
    """화면 전체 HTML."""
    counts = {a: sum(1 for r in rows if r["action"] == a) for a in ORDER}
    summary = "".join(f'<div class="sum" style="--c:{COLOR[a]}"><b>{n}</b><span>{esc(a)}</span></div>'
                      for a, n in counts.items() if n)
    cards = "".join(card(r, track, P) for r in rows)
    rules = "".join(f"<tr><td>{esc(s)}</td><td>{esc(m)}</td><td>{chip(a, COLOR[a], True)}</td><td>{esc(w)}</td></tr>"
                    for s, m, a, w in RULES)
    return f'''<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>이번 주 할 일 | Trend Monitor</title>
<style>
@font-face{{font-family:Pretendard;src:url(/assets/fonts/PretendardVariable.woff2) format("woff2");font-weight:100 900}}
:root{{--ink:#16181c;--sub:#5d6066;--line:#e7e5df;--bg:#f6f5f1;--card:#fff}}
*{{box-sizing:border-box}}
body{{margin:0;font-family:Pretendard,"Apple SD Gothic Neo",sans-serif;color:var(--ink);background:var(--bg);line-height:1.6;font-size:15px}}
.wrap{{max-width:1080px;margin:0 auto;padding:28px 20px 60px}}
.top{{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:18px}}
.back{{color:var(--sub);text-decoration:none;font-size:14px;padding:8px 14px;border-radius:999px;background:rgba(255,255,255,.7);border:1px solid var(--line)}}
.back:hover{{color:var(--ink)}}
.wk{{color:var(--sub);font-size:13px}}
h1{{font-size:30px;margin:0 0 6px;letter-spacing:-.4px}}
.purpose{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px 20px;margin:14px 0 18px}}
.purpose p{{margin:0}}
.purpose .note{{color:var(--sub);font-size:13px;margin-top:6px}}
.sums{{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:22px}}
.sum{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px 16px;display:flex;align-items:baseline;gap:8px}}
.sum b{{font-size:22px;color:var(--c)}}
.sum span{{font-size:13px;color:var(--sub)}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:18px 20px;margin-bottom:14px;box-shadow:0 1px 0 rgba(0,0,0,.02)}}
.card header{{display:flex;align-items:center;flex-wrap:wrap;gap:10px}}
.card h3{{margin:0;font-size:20px}}
.chip{{display:inline-block;font-size:12.5px;font-weight:600;padding:3px 11px;border-radius:999px;color:var(--c);background:color-mix(in srgb,var(--c) 10%,white)}}
.chip.solid{{color:#fff;background:var(--c)}}
.qty{{font-weight:700;color:var(--c)}}
.sig{{margin-left:auto;font-size:13px;color:var(--sub)}}
.why{{margin:10px 0 14px;font-size:15.5px}}
.cols{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.lbl{{margin:0 0 6px;font-size:12.5px;color:var(--sub);font-weight:600}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(104px,1fr));gap:8px}}
.kv{{background:var(--bg);border-radius:12px;padding:9px 12px;display:flex;flex-direction:column}}
.kv.wide{{grid-column:1/-1}}
.kv .k{{font-size:12px;color:var(--sub)}}
.kv b{{font-size:15px}}
.kv small{{font-size:12px;color:var(--sub);min-height:1em}}
.refs{{margin-top:14px}}
.refs ul{{list-style:none;margin:0;padding:0}}
.refs li{{display:flex;gap:10px;padding:6px 0;border-top:1px solid var(--line);font-size:14px;align-items:baseline}}
.refs .rk{{width:40px;color:var(--sub)}}
.refs .mv{{width:46px;color:#d9480f;font-weight:600}}
.refs .br{{width:110px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.refs .nm{{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
h2{{font-size:18px;margin:34px 0 10px}}
table{{width:100%;border-collapse:collapse;background:var(--card);border-radius:14px;overflow:hidden;border:1px solid var(--line);font-size:14px}}
th,td{{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line)}}
th{{background:#efede7;font-size:13px}}
.foot{{color:var(--sub);font-size:13px;margin-top:10px}}
@media (max-width:720px){{.cols{{grid-template-columns:1fr}}.sig{{margin-left:0;width:100%}}h1{{font-size:24px}}table{{font-size:12.5px}}}}
</style></head>
<body><div class="wrap">
<div class="top"><a class="back" href="../">← 모니터로</a><span class="wk">감지 {esc(week.get("detect", ""))}, 확인 {esc(week.get("hold", ""))} 기준</span></div>
<h1>이번 주 할 일</h1>
<div class="purpose"><p><b>{esc(PURPOSE)}</b></p>
<p class="note">셀러 상품, 재고, 판매는 실제 자료가 없어 만든 가상 데이터입니다. 셀러: {esc(catalog.get("seller", ""))}. 시장 신호는 실제 자료입니다.</p></div>
<div class="sums">{summary}</div>
{cards}
<h2>신호와 행동을 잇는 규칙</h2>
<table><tr><th>시장 신호</th><th>내 상황</th><th>행동</th><th>이유</th></tr>{rules}</table>
<p class="foot">리오더와 소싱은 되돌리기 어렵고 리드타임이 있습니다. 반짝 오른 신호에 반응하면 물건이 도착할 즈음 수요가 꺼져 재고가 남습니다.
그래서 여러 주 이어진 신호(후보로 3주 이상)에만 리오더와 소싱을 제안하고, 한 브랜드에 쏠린 신호는 판촉일 수 있어 지켜봅니다.
재고 일수는 지금 재고를 최근 7일 하루 평균 판매로 나눈 값입니다.</p>
</div></body></html>
'''


LINK = ('<div id="tc-actions-link" style="position:fixed;left:50%;transform:translateX(-50%);bottom:44px;z-index:9999;'
        'display:flex;gap:8px">'
        + ''.join(f'<a href="{href}" style="display:inline-flex;align-items:center;gap:8px;padding:11px 18px;'
                  'border-radius:999px;background:rgba(22,24,28,.86);color:#fff;font:600 14px Pretendard,sans-serif;'
                  'text-decoration:none;box-shadow:0 8px 24px rgba(0,0,0,.18);backdrop-filter:blur(10px);'
                  f'-webkit-backdrop-filter:blur(10px)">{label} <span aria-hidden="true">→</span></a>'
                  for href, label in (("signals/", "초기 신호"), ("actions/", "이번 주 할 일")))
        + '</div>')


def add_link(app: Path) -> bool:
    """모니터 화면 끝에 행동 제안 화면으로 가는 버튼을 붙인다. 이미 있으면 그대로 둔다."""
    s = app.read_text(encoding="utf-8")
    if "tc-actions-link" in s:
        return False
    i = s.rfind("</body>")
    s = s[:i] + LINK + s[i:] if i >= 0 else s + LINK
    app.write_text(s, encoding="utf-8")
    return True


def main(argv=None) -> int:
    """자료를 읽어 행동을 정하고 HTML 을 쓴다. 쇼핑몰 이름이 남으면 1 로 끝난다."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--link", help="버튼을 붙일 모니터 index.html")
    a = ap.parse_args(argv)
    src = DATA.read_text(encoding="utf-8")
    track, P, week = read_const(src, "TRACK"), read_const(src, "P"), read_const(src, "WEEK")
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    rows = plan(track, catalog["items"])
    out = anonymize(page(rows, track, P, week, catalog))
    left = leftovers(out)
    if left:
        print("쇼핑몰 이름이 남았다:", left[:5])
        return 1
    o = Path(a.out)
    o.parent.mkdir(parents=True, exist_ok=True)
    o.write_text(out, encoding="utf-8")
    print(f"  행동 제안 {len(rows)}개 → {o}")
    for r in rows:
        print(f"    {r['type']:<6} {r['signal']:<6} {r['action']}")
    if a.link and add_link(Path(a.link)):
        print(f"  모니터에 '이번 주 할 일' 버튼을 붙였다 ({a.link})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
