"""처음 들어온 사람에게 4단계 시작 안내를 띄운다. patch_signals.add_signals_tab 이 부른다.

원본 v9 의 '도움말' 창 틀(가운데 창, pop 효과)은 그대로 두고, 안의 기능 설명 표를 원본의
Stepper 부품(검증 기록에서 쓰는 단계 넘기기)으로 바꾼다. 기능을 나열하지 않고 이번 주 실제 신호
하나를 따라가며 "무엇을 하는 서비스인지, 다음에 뭘 누르면 되는지"를 보여 준다.

  1 이 서비스는     한 문장과 5단계 흐름 (왼쪽 메뉴 순서와 같다)
  2 이번 주 신호    가장 빨리 는 신호 카드 (유형 카드 모양)
  3 왜 뜨는지       그 특징을 좋게 본 점과 불편한 점 (브랜드 분포 막대 모양)
  4 그래서 할 일    함께 볼 상품과 행동 → '초기 신호 보러 가기'

한 번 닫으면 다시 뜨지 않는다(tc-onboard-1). 왼쪽 아래 ? 와 명령 창의 '처음 안내 다시 보기'로 다시 연다.
옛 도움말을 닫은 기록(guideSeen)과 따로 둬서, 이전에 들어왔던 사람에게도 새 안내가 한 번 뜬다.
"""
from __future__ import annotations

KEY = "tc-onboard-1"

# 원본 도움말 창의 바깥 틀은 두고 안쪽만 바꾼다
OLD_START = '<div data-anim="pop" role="dialog" aria-label="도움말"'
OLD_END = "      </div>\n    </div>\n  </sc-if>"

ROW = 'display:grid;grid-template-columns:96px minmax(0,1fr);gap:12px;font-size:13px;line-height:1.55'
CARD = "background:var(--color-surface-card);border:1px solid var(--color-hairline);border-radius:12px"
SUB = "font-size:12px;color:var(--color-muted)"
CHIP = ("display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11px;"
        "background:var(--color-surface-strong);color:var(--color-body)")
PILL = "border:1px solid var(--color-hairline);border-radius:8px;padding:3px 10px;font-size:12px;background:var(--color-surface-card)"
LEAD = "font-size:17px;line-height:1.5;letter-spacing:-0.1px;text-wrap:pretty"

DIALOG = f"""<div data-anim="pop" role="dialog" aria-label="시작 안내" style="width:min(620px,92vw);max-height:88vh;overflow:auto;background:var(--color-surface-card);border-radius:12px;padding:22px 24px 18px;display:flex;flex-direction:column;gap:14px">
        <div style="display:flex;align-items:center;gap:12px"><span style="font-size:22px;font-weight:400;letter-spacing:-0.11px;flex:1">처음 오셨나요?</span><button onClick="{{{{ closeGuide }}}}" style="border:0;background:transparent;cursor:pointer;font:var(--type-nav-link);font-size:13px;color:var(--color-body);padding:4px 6px;border-radius:6px" style-hover="background:var(--color-surface-strong)">건너뛰기</button></div>
        <x-import component="Stepper" from="./Stepper.jsx" titles="{{{{ onb.titles }}}}" done-text="초기 신호 보러 가기" on-done="{{{{ onb.done }}}}" hint-size="100%,380px"><div style="display:flex;flex-direction:column;gap:14px;padding:4px 4px 0">
          <span style="{LEAD}">쇼핑몰에서 팔리기 시작하기 <b>전에</b>, 유튜브와 블로그에서 먼저 뜨는 옷을 알려 드립니다.</span>
          <span style="{SUB}">왼쪽 메뉴도 이 순서대로 놓여 있습니다.</span>
          <div style="display:flex;flex-direction:column;gap:10px"><sc-for list="{{{{ onb.flow }}}}" as="g" hint-placeholder-count="5"><div data-anim="rise" data-anim-i="{{{{ $index }}}}" style="{ROW}"><span style="font-weight:600">{{{{ g.k }}}}</span><span style="color:var(--color-body);text-wrap:pretty">{{{{ g.v }}}}</span></div></sc-for></div>
        </div><div style="display:flex;flex-direction:column;gap:14px;padding:4px 4px 0">
          <span style="{LEAD}">이번 주에는 <b>{{{{ onb.sig.name }}}}</b>이 가장 빨리 늘었습니다.</span>
          <div style="{CARD};padding:18px 20px;display:flex;flex-direction:column;gap:14px">
            <div style="display:flex;align-items:center;gap:10px"><span style="font-size:22px;font-weight:600;line-height:1.1;flex:1">{{{{ onb.sig.name }}}}</span><span style="{CHIP}">{{{{ onb.sig.kind }}}}</span><span style="font-size:22px;font-variant-numeric:tabular-nums">{{{{ onb.sig.change }}}}</span></div>
            <div style="display:flex;flex-direction:column;gap:4px"><svg width="100%" height="44" viewBox="0 0 120 28" preserveAspectRatio="none" style="overflow:visible"><path d="{{{{ onb.spark }}}}" pathLength="1" data-anim="draw" fill="none" stroke="var(--color-ink)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"></path></svg><span style="display:flex;justify-content:space-between;font-size:11px;color:var(--color-muted)"><span>블로그 언급, 최근 5주</span><span style="font-variant-numeric:tabular-nums;color:var(--color-ink)">{{{{ onb.sparkTxt }}}}</span></span></div>
            <div style="border-top:1px solid var(--color-hairline-soft);padding-top:12px;font-size:14px">"{{{{ onb.quote }}}}" <span style="{SUB}">{{{{ onb.quoteSrc }}}}</span></div>
          </div>
          <span style="{SUB}">같은 글이 여러 번 공유된 것인지, 여러 사람이 따로 쓴 것인지도 나눠 셉니다. 이번에는 {{{{ onb.sig.authors }}}}명이 따로 썼습니다.</span>
        </div><div style="display:flex;flex-direction:column;gap:14px;padding:4px 4px 0">
          <span style="{LEAD}">사람들은 이 옷의 <b>어떤 점</b>을 좋아하고, 어떤 점을 불편해할까요?</span>
          <div style="{CARD};padding:18px 20px;display:flex;flex-direction:column;gap:12px">
            <sc-for list="{{{{ onb.asp }}}}" as="b" hint-placeholder-count="3"><div style="display:flex;flex-direction:column;gap:6px"><div style="display:flex;align-items:baseline;gap:8px;font-size:13px"><span style="font-weight:600;width:44px;flex:none">{{{{ b.item }}}}</span><span style="flex:1">좋다: {{{{ b.pos }}}}</span><span style="color:var(--color-body)">불편: {{{{ b.neg }}}}</span></div><span style="height:8px;border-radius:4px;background:var(--color-hairline-soft);overflow:hidden"><span data-anim="bar" style="display:block;height:100%;border-radius:4px;transform-origin:left;width:{{{{ b.w }}}};background:var(--color-ink)"></span></span></div></sc-for>
          </div>
          <span style="{SUB}">진한 막대가 좋게 본 글의 비율입니다. 상품 이름만 봐서는 모르는 공통점을 찾습니다.</span>
        </div><div style="display:flex;flex-direction:column;gap:14px;padding:4px 4px 0">
          <span style="{LEAD}">그래서 이번 주에는 이런 상품을 <b>먼저 챙기면</b> 됩니다.</span>
          <div style="display:flex;gap:6px;flex-wrap:wrap"><sc-for list="{{{{ onb.prods }}}}" as="p" hint-placeholder-count="3"><span data-anim="pop" data-anim-i="{{{{ $index }}}}" style="{PILL}">{{{{ p.n }}}} <span style="color:var(--color-muted)">{{{{ p.c }}}}</span></span></sc-for></div>
          <div style="display:flex;flex-direction:column;gap:10px"><sc-for list="{{{{ onb.todo }}}}" as="g" hint-placeholder-count="3"><div style="{ROW}"><span style="font-weight:600">{{{{ g.k }}}}</span><span style="color:var(--color-body);text-wrap:pretty">{{{{ g.v }}}}</span></div></sc-for></div>
          <span style="{SUB}">이 안내는 왼쪽 아래 ? 를 누르면 다시 볼 수 있습니다.</span>
        </div></x-import>
      </div>
    </div>
  </sc-if>"""

# 처음 한 번만, 닫으면 기록
EDITS = [
    ("guide: !saved.guideSeen,", f"guide: (() => {{ try {{ return !localStorage.getItem('{KEY}'); }} catch (e) {{ return true; }} }})(),"),
    ("  closeGuide = () => this.setState({ guide: false, guideSeen: true });",
     f"  closeGuide = () => {{ try {{ localStorage.setItem('{KEY}', '1'); }} catch (e) {{}} this.setState({{ guide: false, guideSeen: true }}); }};"),
]

RET = (
    "onb: (() => { const g = SIG.signals[0], bs = g.series.blog, mx = Math.max(...bs), mn = Math.min(...bs), n = Math.max(1, bs.length - 1); "
    "const a = (SIG.aspects || []).find(x => x.feature === g.name) || (SIG.aspects || [])[0] || { items: [] }; "
    "return { titles: ['이 서비스는', '이번 주 신호', '왜 뜨는지', '그래서 할 일'], sig: g, "
    "spark: bs.map((v, i) => (i ? 'L' : 'M') + (i * 120 / n).toFixed(1) + ' ' + (26 - (v - mn) / Math.max(1, mx - mn) * 24).toFixed(1)).join(' '), "
    "sparkTxt: bs[0] + ' → ' + bs[bs.length - 1], quote: g.quotes[0].pre + g.quotes[0].hit + g.quotes[0].post, quoteSrc: g.quotes[0].src, "
    "asp: a.items.map(it => ({ item: it.item, pos: it.pos, neg: it.neg, w: Math.round(it.posN / Math.max(1, it.posN + it.negN) * 100) + '%' })), "
    "prods: g.products, "
    "flow: [['1 초기 신호', '바깥에서 먼저 늘기 시작한 특징과 표현을 찾습니다.'], ['2 유형과 상품', '그 특징을 가진 상품을 태그로 찾습니다.'], "
    "['3 급상승 상품', '쇼핑몰 순위에서도 오르기 시작했는지 봅니다.'], ['4 검증 기록', '그 상승이 일주일 뒤에도 버텼는지 확인합니다.'], "
    "['5 이번 주 할 일', '노출, 발주, 마케팅 중 무엇을 할지 고릅니다.']].map(([k, v]) => ({ k, v })), "
    "todo: [['메인 배치', '관련 상품을 기획전이나 상단에 먼저 올립니다.'], ['재고 확인', '판매가 오르기 전에 재고와 리드타임을 봅니다.'], "
    "['자세히 보기', '왼쪽 메뉴 1 초기 신호에서 근거 원문을, 5 이번 주 할 일에서 상품별 행동을 봅니다.']].map(([k, v]) => ({ k, v })), "
    "done: () => { this.closeGuide(); this.setState({ act: 'signals', sigView: 'sum' }); this.openTab('signals'); } }; })(),\n      "
)


def add_onboarding(src: str, auto_open: bool = True) -> str:
    for old, new in EDITS:
        if src.count(old) != 1:
            raise SystemExit(f"시작 안내 패치 기준점을 못 찾았다: {old[:60]}")
        src = src.replace(old, 'guide: false,' if not auto_open and old=='guide: !saved.guideSeen,' else new)
    i = src.find(OLD_START)
    j = src.find(OLD_END, i)
    if i < 0 or j < 0 or src.count(OLD_START) != 1:
        raise SystemExit("시작 안내 패치: 원본 도움말 창을 못 찾았다")
    return src[:i] + DIALOG + src[j + len(OLD_END):]
