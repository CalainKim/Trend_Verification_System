"""모니터(v9)의 메뉴를 새 흐름 5단계로 묶고 '초기 신호', '이번 주 할 일' 화면을 넣는다.

patch_design.py 가 부른다.

원본 디자인 파일(design/Trend Monitor v9.dc.html)은 Claude Design 이 만든 것이라 손대지 않고,
배포판을 만들 때 기존 화면(주간 요약, 검증 기록)과 같은 방식으로 붙인다.

  메뉴     '흐름' 묶음 = 1 초기 신호, 2 유형과 상품, 3 급상승 상품, 4 검증 기록, 5 이번 주 할 일.
           '보고' 묶음 = 주간 요약, 알림, 기준 설정. '지금 유행(2차)'은 초기 신호와 겹쳐 메뉴에서 뺀다
           (명령 창으로는 연다). 새 아이콘 spark, flag 는 build_web.sh 가 부품 복사본에 더한다
  첫 화면   초기 신호로 연다. 오른쪽 속성 칸은 닫힌 채로, 시작 안내 창은 띄우지 않는다
           (2026-11-25, 화면이 복잡하다는 의견)
  화면     기존 화면과 같은 제목, 타일, 카드, 줄 스타일과 디자인 시스템 색 변수만 쓴다
  데이터   data/mock/signals.json (예시). 수집 자료가 쌓이면 같은 모양으로 바꾼다
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "mock" / "signals.json"

STAGES = ["외부 신호", "상품 연결", "쇼핑몰 반응", "지속 판정", "행동 제안"]

CARD = "background:var(--color-surface-card);border:1px solid var(--color-hairline);border-radius:12px"
HEAD = "padding:14px 20px;border-bottom:1px solid var(--color-hairline);font-size:15px;font-weight:600"
ROWB = "border-bottom:1px solid var(--color-hairline-soft)"
CHIP = ("display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11px;"
        "background:var(--color-surface-strong);color:var(--color-body)")
SUB = "font-size:12px;color:var(--color-muted)"

TEMPLATE = f"""
              <sc-if value="{{{{ pn.isSignals }}}}" hint-placeholder-val="{{{{ false }}}}">
                <span style="font-size:26px;font-weight:400;letter-spacing:-0.325px">초기 신호</span>
                <span style="{SUB}">쇼핑몰 판매가 오르기 전에 바깥에서 먼저 주목받기 시작한 특징과 표현입니다. 지금은 예시 데이터이고, 수집 자료가 쌓이면 바뀝니다.</span>
                <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px">
                  <sc-for list="{{{{ sigTiles }}}}" as="t" hint-placeholder-count="4"><div data-anim="rise" data-anim-i="{{{{ $index }}}}" style="{CARD};padding:16px 18px;display:flex;flex-direction:column;gap:4px"><span style="font-size:12px;color:var(--color-body)">{{{{ t.label }}}}</span><span style="font-size:26px;font-variant-numeric:tabular-nums">{{{{ t.value }}}}</span><span style="font-size:11px;color:var(--color-muted)">{{{{ t.sub }}}}</span></div></sc-for>
                </div>
                <section data-anim="rise" style="{CARD};display:flex;flex-direction:column">
                  <div style="{HEAD}">전체 구조</div>
                  <div style="display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;padding:14px 20px 18px">
                    <sc-for list="{{{{ sigFlow }}}}" as="f" hint-placeholder-count="5"><div style="border:1px solid var(--color-hairline);border-radius:10px;padding:10px 12px;display:flex;flex-direction:column;gap:2px;background:{{{{ f.bg }}}}"><span style="font-size:11px;color:var(--color-muted)">{{{{ f.who }}}}</span><span style="font-size:13px;font-weight:600">{{{{ f.t }}}}</span><span style="font-size:11px;color:var(--color-body)">{{{{ f.s }}}}</span></div></sc-for>
                  </div>
                </section>
                <sc-for list="{{{{ sigCards }}}}" as="c" hint-placeholder-count="4"><section data-anim="rise" data-anim-i="{{{{ $index }}}}" style="{CARD};display:flex;flex-direction:column">
                  <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;{HEAD}"><span>{{{{ c.name }}}}</span><span style="{CHIP}">{{{{ c.kind }}}}</span><span style="{CHIP};background:var(--color-ink);color:var(--color-canvas)">{{{{ c.change }}}}</span><span style="flex:1"></span><span style="font-size:12px;font-weight:400;color:var(--color-muted)">{{{{ c.meta }}}}</span></div>
                  <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:12px;padding:14px 20px">
                    <div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">유튜브 업로드</span><span style="font-size:18px;font-variant-numeric:tabular-nums">{{{{ c.youtube }}}}</span></div>
                    <div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">블로그 언급</span><span style="font-size:18px;font-variant-numeric:tabular-nums">{{{{ c.blog }}}}</span></div>
                    <div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">최근 7일 언급</span><span style="font-size:18px;font-variant-numeric:tabular-nums">{{{{ c.mentions }}}}</span></div>
                  </div>
                  <div style="padding:0 20px 14px;display:flex;flex-direction:column;gap:6px">
                    <span style="{SUB}">반응 (한 글에 여러 반응이 있으면 따로 셉니다)</span>
                    <div style="display:flex;height:8px;border-radius:999px;overflow:hidden;background:var(--color-surface-strong)"><span style="width:{{{{ c.likeW }}}};background:var(--color-ink)"></span><span style="width:{{{{ c.wornW }}}};background:var(--color-body)"></span><span style="width:{{{{ c.dislikeW }}}};background:var(--color-hairline-strong)"></span></div>
                    <span style="font-size:12px;color:var(--color-body)">{{{{ c.reactText }}}}</span>
                  </div>
                  <div style="padding:8px 20px;font-size:12px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);border-top:1px solid var(--color-hairline);{ROWB}">근거 원문</div>
                  <sc-for list="{{{{ c.quotes }}}}" as="q" hint-placeholder-count="2"><div style="display:grid;grid-template-columns:minmax(0,1fr) auto;gap:14px;padding:10px 20px;font-size:13px;{ROWB}"><span>{{{{ q.pre }}}}<span style="background:var(--color-surface-strong);border-radius:4px;padding:0 3px;font-weight:600">{{{{ q.hit }}}}</span>{{{{ q.post }}}}</span><span style="{SUB}">{{{{ q.src }}}}</span></div></sc-for>
                  <div style="display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:14px;padding:12px 20px;{ROWB}">
                    <div style="display:flex;flex-direction:column;gap:6px"><span style="{SUB}">연결 태그</span><div style="display:flex;gap:6px;flex-wrap:wrap"><sc-for list="{{{{ c.tags }}}}" as="g" hint-placeholder-count="2"><span style="{CHIP}">{{{{ g.v }}}}</span></sc-for></div></div>
                    <div style="display:flex;flex-direction:column;gap:6px"><span style="{SUB}">쇼핑몰에서 함께 살펴볼 상품</span><div style="display:flex;gap:6px;flex-wrap:wrap"><sc-for list="{{{{ c.prods }}}}" as="p" hint-placeholder-count="3"><span style="border:1px solid var(--color-hairline);border-radius:8px;padding:4px 10px;font-size:12px">{{{{ p.n }}}} <span style="color:var(--color-muted)">{{{{ p.c }}}}</span></span></sc-for></div></div>
                  </div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;padding:12px 20px 16px"><sc-for list="{{{{ c.stages }}}}" as="st" hint-placeholder-count="5"><span style="padding:3px 10px;border-radius:999px;font-size:11px;border:1px solid var(--color-hairline);background:{{{{ st.bg }}}};color:{{{{ st.fg }}}}">{{{{ st.t }}}}</span></sc-for></div>
                </section></sc-for>
                <section data-anim="rise" style="{CARD};display:flex;flex-direction:column">
                  <div style="{HEAD}">처음 보는 표현</div>
                  <div style="display:grid;grid-template-columns:minmax(120px,1fr) 70px 80px minmax(160px,2fr) minmax(100px,1fr);gap:12px;padding:8px 20px;font-size:11px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);{ROWB}"><span>표현</span><span>처음 본 날</span><span>최근 6주</span><span>처음 본 문장</span><span>연결 후보 태그</span></div>
                  <sc-for list="{{{{ sigNew }}}}" as="n" hint-placeholder-count="3"><div style="display:grid;grid-template-columns:minmax(120px,1fr) 70px 80px minmax(160px,2fr) minmax(100px,1fr);gap:12px;padding:10px 20px;font-size:13px;{ROWB}"><span style="font-weight:600">{{{{ n.t }}}}</span><span style="font-family:var(--font-mono);font-size:12px">{{{{ n.first }}}}</span><span style="font-family:var(--font-mono);font-size:12px">{{{{ n.trend }}}}</span><span>{{{{ n.s }}}}</span><span><span style="{CHIP}">{{{{ n.link }}}}</span></span></div></sc-for>
                </section>
                <section data-anim="rise" style="{CARD};display:flex;flex-direction:column">
                  <div style="{HEAD}">검증: 판매 반응보다 먼저 잡았나</div>
                  <div style="display:grid;grid-template-columns:minmax(100px,1fr) 110px 90px 70px minmax(140px,1.5fr);gap:12px;padding:8px 20px;font-size:11px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);{ROWB}"><span>소스</span><span>30건 중 미리 잡음</span><span>앞선 날수</span><span>헛경보</span><span>상태</span></div>
                  <sc-for list="{{{{ sigEval }}}}" as="e" hint-placeholder-count="4"><div style="display:grid;grid-template-columns:minmax(100px,1fr) 110px 90px 70px minmax(140px,1.5fr);gap:12px;padding:10px 20px;font-size:13px;{ROWB}"><span style="font-weight:600">{{{{ e.src }}}}</span><span style="font-variant-numeric:tabular-nums">{{{{ e.caught }}}}</span><span style="font-variant-numeric:tabular-nums">{{{{ e.lead }}}}</span><span style="font-variant-numeric:tabular-nums">{{{{ e.fa }}}}</span><span style="color:var(--color-muted)">{{{{ e.status }}}}</span></div></sc-for>
                  <div style="padding:12px 20px 16px;{SUB}">판매 반응은 쇼핑 클릭 지수로 정한 "팔리기 시작한 날" 30건입니다. 반년 안에 먼저 잡으면 미리 잡은 것으로 칩니다. 검색 숫자만 실제 결과입니다.</div>
                </section>
                <section data-anim="rise" style="{CARD};display:flex;flex-direction:column">
                  <div style="{HEAD}">연동: 쇼핑몰로 보내는 신호 (웹훅)</div>
                  <div style="padding:12px 20px 0;{SUB}">신호가 생기면 쇼핑몰이 지정한 주소로 아래 모양의 데이터를 보냅니다. 쇼핑몰은 태그 ID 로 자기 상품을 찾아 배치나 발주 검토에 씁니다.</div>
                  <div style="margin:12px 20px 20px;padding:14px 16px;background:var(--color-canvas);border-radius:8px;white-space:pre-wrap;font-family:var(--font-mono);font-size:12px;line-height:1.6">{{{{ sigHook }}}}</div>
                </section>
              </sc-if>
"""


def _js(data: dict) -> str:
    """화면 계산부에 넣을 SIG 상수와 화면용 값 계산 코드."""
    return "const SIG = " + json.dumps(data, ensure_ascii=False) + ";\n"


def _ret() -> str:
    """return 객체에 넣을 화면용 값. 기존 INK, MUTED 변수를 그대로 쓴다."""
    stages = json.dumps(STAGES, ensure_ascii=False)
    return (
        "sigTiles: [{ label: '이번 주 신호', value: SIG.signals.length + '개', sub: '예시 데이터' }, "
        "{ label: '처음 보는 표현', value: SIG.newTerms.length + '개', sub: '최근 6주 사이 등장' }, "
        "{ label: '검색의 선행 포착', value: '3 / 30', sub: '판매 반응 30건 중 (실제 결과)' }, "
        "{ label: '유튜브 과거 자료', value: '141 / 594', sub: '블록 수집 중' }],\n"
        "      sigFlow: [['1. 외부 신호 포착', '유튜브, 블로그, 커뮤니티', 1], ['2. 관련 상품 찾기', '태그 사전 (품목 26, 속성 286)', 1], "
        "['3. 쇼핑몰 반응 확인', '순위 변화', 0], ['4. 지속 판정', '일주일 뒤에도 버티는가', 0], ['5. 행동 제안', '배치, 발주, 마케팅', 0]]"
        ".map(([t, s, isNew]) => ({ t, s, who: isNew ? '새로 만드는 앞단' : '기존 시스템', bg: isNew ? 'var(--color-surface-strong)' : 'var(--color-surface-card)' })),\n"
        f"      sigCards: SIG.signals.map(x => ({{ ...x, meta: '처음 늘기 시작 ' + x.first, likeW: x.reaction.like + '%', wornW: x.reaction.worn + '%', dislikeW: x.reaction.dislike + '%', "
        "reactText: `호평 ${x.reaction.like}%, 착용 경험 ${x.reaction.worn}%, 불만 ${x.reaction.dislike}%`, "
        "tags: x.tags.map(v => ({ v })), prods: x.products, "
        f"stages: {stages}.map((t, j) => ({{ t, bg: j < x.stage ? 'var(--color-surface-strong)' : j === x.stage ? INK : 'transparent', fg: j === x.stage ? 'var(--color-canvas)' : j < x.stage ? INK : MUTED }})) }})),\n"
        "      sigNew: SIG.newTerms, sigEval: SIG.eval,\n"
        "      sigHook: JSON.stringify({ type: 'trend_signal', detected_at: SIG.signals[0].first, label: SIG.signals[0].name, tags: SIG.signals[0].tags, "
        "change_7d: SIG.signals[0].change, reaction: SIG.signals[0].reaction, evidence: SIG.signals[0].quotes.map(q => q.src) }, null, 2),\n      "
    )


ACT_TEMPLATE = f"""
              <sc-if value="{{{{ pn.isActions }}}}" hint-placeholder-val="{{{{ false }}}}">
                <span style="font-size:26px;font-weight:400;letter-spacing:-0.325px">이번 주 할 일</span>
                <span style="{SUB}">이번 주 신호를 셀러의 상품과 재고에 맞춰 다음 행동을 고릅니다. 셀러 상품, 재고, 판매는 실제 자료가 없어 만든 가상 데이터입니다.</span>
                <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px">
                  <sc-for list="{{{{ actTiles }}}}" as="t" hint-placeholder-count="4"><div data-anim="rise" data-anim-i="{{{{ $index }}}}" style="{CARD};padding:16px 18px;display:flex;flex-direction:column;gap:4px"><span style="font-size:12px;color:var(--color-body)">{{{{ t.label }}}}</span><span style="font-size:26px;font-variant-numeric:tabular-nums">{{{{ t.value }}}}</span></div></sc-for>
                </div>
                <sc-for list="{{{{ actCards }}}}" as="a" hint-placeholder-count="6"><section data-anim="rise" data-anim-i="{{{{ $index }}}}" style="{CARD};display:flex;flex-direction:column">
                  <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;{HEAD}"><span>{{{{ a.type }}}}</span><span style="{CHIP};background:var(--color-ink);color:var(--color-canvas)">{{{{ a.action }}}}</span><span style="font-size:13px;font-weight:600">{{{{ a.qtyText }}}}</span><span style="flex:1"></span><span style="font-size:12px;font-weight:400;color:var(--color-muted)">신호: {{{{ a.signal }}}}</span></div>
                  <div style="padding:12px 20px;font-size:14px;line-height:1.7;{ROWB}">{{{{ a.reason }}}}</div>
                  <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:12px;padding:12px 20px 16px">
                    <sc-for list="{{{{ a.kv }}}}" as="k" hint-placeholder-count="5"><div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">{{{{ k.k }}}}</span><span style="font-size:15px;font-variant-numeric:tabular-nums">{{{{ k.v }}}}</span><span style="font-size:11px;color:var(--color-muted)">{{{{ k.s }}}}</span></div></sc-for>
                  </div>
                  <sc-if value="{{{{ a.hasRefs }}}}" hint-placeholder-val="{{{{ false }}}}">
                    <div style="padding:8px 20px;font-size:12px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);border-top:1px solid var(--color-hairline);{ROWB}">참고할 시장 상품 (이번 주 순위)</div>
                    <sc-for list="{{{{ a.refs }}}}" as="r" hint-placeholder-count="3"><div style="display:grid;grid-template-columns:48px 56px 120px minmax(0,1fr);gap:12px;padding:9px 20px;font-size:13px;{ROWB}"><span style="color:var(--color-muted)">{{{{ r.rank }}}}</span><span style="font-weight:600">{{{{ r.move }}}}</span><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{{{{ r.brand }}}}</span><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{{{{ r.name }}}}</span></div></sc-for>
                  </sc-if>
                </section></sc-for>
              </sc-if>
"""


def actions_data() -> list[dict]:
    """이번 주 할 일 카드 자료. 규칙은 trend_poc.actions, 셀러는 가상 데이터다."""
    import math
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(ROOT / "scripts"))
    from trend_poc.actions import ONBOARD, SOURCE, plan
    from build_actions import CATALOG, DATA as FRONT, market_refs, read_const
    src = FRONT.read_text(encoding="utf-8")
    track, P = read_const(src, "TRACK"), read_const(src, "P")
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    out = []
    for r in plan(track, catalog["items"]):
        tr = track[r["type"]]
        weeks = [w[5:].replace("-", "/") for w in tr.get("weeks", [])[-4:]]
        share = r.get("top_brand_share") or 0
        kv = [{"k": "TOP100 안 상품 수", "v": " → ".join(str(x) for x in tr.get("tops", [])[-4:]),
               "s": f"{weeks[0]} ~ {weeks[-1]}" if weeks else ""},
              {"k": "후보로 잡힌 주", "v": f"{tr.get('streak', 0)}주 연속", "s": tr.get("direction", "")},
              {"k": "이번 주 오른 브랜드", "v": f"{(tr.get('brands') or [0])[-1]}곳",
               "s": f"최다 {r['top_brand']} {share:.0%}" if r.get("top_brand") else ""}]
        if r["carried"]:
            st = r["stock"]
            cover = "충분" if math.isinf(st["cover_days"]) else f"{st['cover_days']:.0f}일 치"
            kv += [{"k": "내 재고 (가상)", "v": f"{st['stock']:,}장", "s": cover},
                   {"k": "최근 7일 판매", "v": f"{st['sold_7d']:,}장", "s": f"리드타임 {st['lead_time_days']}일"}]
        else:
            kv += [{"k": "내 상품 (가상)", "v": "취급 안 함", "s": ""}]
        refs = []
        if r["action"] in (ONBOARD, SOURCE):
            for x in market_refs(P.get(r["type"], []), r.get("target") if r["action"] == ONBOARD else None):
                refs.append({"rank": f"{x['rank']}위", "move": "신규" if x["prev"] is None else f"▲{x['rise']}",
                             "brand": x["brand"], "name": x["name"]})
        out.append({"type": r["type"], "action": r["action"], "signal": r["signal"], "reason": r["reason"],
                    "qtyText": f"약 {r['qty']:,}장" if r.get("qty") else "", "kv": kv,
                    "refs": refs, "hasRefs": bool(refs)})
    return out


EDITS = [
    # 메뉴: 새 흐름 5단계 + 보고
    ("const actDefs = [['trend',",
     "const actDefs = [['signals', '신호', '초기 신호', 0], ['actions', '할 일', '이번 주 할 일', 0], ['trend',"),
    ("const I = { trend: 'trend',", "const I = { signals: 'spark', actions: 'flag', trend: 'trend',"),
    ("const D = { trend: '이번 주 개요와 유형, 상품 트리',",
     "const D = { signals: '판매 전에 바깥에서 먼저 주목받는 특징과 표현', actions: '신호를 재고에 맞춰 고른 다음 행동 (가상 셀러)', "
     "trend: '이번 주 개요와 유형, 상품 트리',"),
    ("return [{ label: '탐지', children: ['list', 'alerts'].map(kid) }, { label: '검증', children: ['trend', 'bench', 'ledger'].map(kid) }, { label: '보고', children: ['weekly', 'settings'].map(kid) }];",
     "A.signals.label = '1 초기 신호'; A.trend.label = '2 유형과 상품'; A.list.label = '3 급상승 상품'; A.ledger.label = '4 검증 기록'; A.actions.label = '5 이번 주 할 일'; "
     "return [{ label: '흐름', children: ['signals', 'trend', 'list', 'ledger', 'actions'].map(kid) }, { label: '보고', children: ['weekly', 'alerts', 'settings'].map(kid) }];"),
    ("bmOpen: [0, 1, 2],", "bmOpen: [0, 1],"),
    ("if (['bench', 'ledger', 'alerts', 'weekly', 'settings'].includes(k)) this.openTab(k); },",
     "if (['signals', 'actions', 'bench', 'ledger', 'alerts', 'weekly', 'settings'].includes(k)) this.openTab(k); },"),
    ("if (['bench', 'ledger', 'alerts', 'weekly', 'settings', 'retro'].includes(k)) this.openTab(k); } }; }),",
     "if (['signals', 'actions', 'bench', 'ledger', 'alerts', 'weekly', 'settings', 'retro'].includes(k)) this.openTab(k); } }; }),"),
    # 탭 제목, 화면 판별, 오른쪽 도움말, 왼쪽 패널 제목
    ("{ retro: '그때 뭐가 떴나',", "{ signals: '초기 신호', actions: '이번 주 할 일', retro: '그때 뭐가 떴나',"),
    ("isSettings: k === 'settings',", "isSettings: k === 'settings', isSignals: k === 'signals', isActions: k === 'actions',"),
    ("help: { ledger: '판정이 일주일 뒤에 맞았는지",
     "help: { signals: '바깥에서 먼저 늘기 시작한 특징과 표현입니다. 카드마다 근거 원문과 함께 볼 상품, 지금 몇 단계까지 왔는지 보세요. 지금은 예시 데이터입니다.', "
     "actions: '리오더와 소싱은 되돌리기 어렵고 리드타임이 있어 여러 주 이어진 신호에만 제안합니다. 셀러 데이터는 가상입니다.', "
     "ledger: '판정이 일주일 뒤에 맞았는지"),
    ("sideTitle: { trend: '탐색',", "sideTitle: { signals: '이번 주 신호', actions: '이번 주 할 일', trend: '탐색',"),
    # 첫 화면: 초기 신호, 오른쪽 칸 닫힘, 시작 안내 창 없음
    ("act: 'trend', side: W >= 860, insp: W >= 1240,", "act: 'signals', side: W >= 860, insp: false,"),
    ("tabs: [{ id: 'ov', kind: 'overview' }], active: 'ov',", "tabs: [{ id: 'sig', kind: 'signals' }, { id: 'ov', kind: 'overview' }], active: 'sig',"),
    ("guide: !saved.guideSeen,", "guide: false,"),
]


def add_signals_tab(src: str) -> tuple[str, int]:
    """메뉴, 화면 판별, 데이터, 화면 구역을 끼워 넣는다. 바꾼 곳 수를 돌려준다."""
    data = json.loads(DATA.read_text(encoding="utf-8"))
    acts = actions_data()
    n = 0
    for old, new in EDITS:
        if src.count(old) != 1:
            raise SystemExit(f"흐름 메뉴 패치 기준점을 못 찾았다 (원본이 바뀌었나): {old[:60]}")
        src = src.replace(old, new)
        n += 1
    anchor = "    const sideRowsMap = {\n"
    if src.count(anchor) != 1:
        raise SystemExit("흐름 메뉴 패치: sideRowsMap 기준점을 못 찾았다")
    src = src.replace(anchor, "    " + _js(data) + "    const ACT = " + json.dumps(acts, ensure_ascii=False) + ";\n" + anchor +
                      "      signals: SIG.signals.map(x => ({ tag: x.kind, tagBg: 'var(--color-surface-strong)', tagFg: 'var(--color-body)', "
                      "label: x.name, sub: x.change + ', ' + x.first + ' 부터', go: () => this.openTab('signals') })),\n"
                      "      actions: ACT.map(x => ({ tag: x.action, tagBg: INK, tagFg: 'var(--color-canvas)', "
                      "label: x.type, sub: '신호: ' + x.signal, go: () => this.openTab('actions') })),\n")
    anchor = "      ledgerTiles: ["
    if src.count(anchor) != 1:
        raise SystemExit("흐름 메뉴 패치: ledgerTiles 기준점을 못 찾았다")
    act_ret = ("actTiles: (() => { const c = {}; ACT.forEach(x => { c[x.action] = (c[x.action] || 0) + 1; }); "
               "return Object.entries(c).map(([label, v]) => ({ label, value: v + '개' })); })(),\n      actCards: ACT,\n      ")
    src = src.replace(anchor, "      " + _ret() + act_ret + "ledgerTiles: [")
    anchor = '              <sc-if value="{{ pn.isLedger }}" hint-placeholder-val="{{ false }}">'
    if src.count(anchor) != 1:
        raise SystemExit("흐름 메뉴 패치: 검증 기록 화면 기준점을 못 찾았다")
    src = src.replace(anchor, TEMPLATE.rstrip("\n") + "\n" + ACT_TEMPLATE.rstrip("\n") + "\n\n" + anchor)
    return src, n + 3
