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
  데이터   data/mock/signals.json. 수집 자료가 쌓이면 같은 모양으로 바꾼다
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

SEG = """<div style="display:flex;gap:4px;flex-wrap:wrap;padding:4px;border:1px solid var(--color-hairline);border-radius:999px;background:var(--color-surface-card);align-self:flex-start"><sc-for list="{{{{ {lst} }}}}" as="v" hint-placeholder-count="6"><button onClick="{{{{ v.go }}}}" style="border:0;cursor:pointer;font:inherit;font-size:13px;padding:6px 14px;border-radius:999px;background:{{{{ v.bg }}}};color:{{{{ v.fg }}}}">{{{{ v.label }}}}</button></sc-for></div>"""
CHEV = ('<span style="display:inline-flex;transition:transform 200ms ease;transform:rotate({{{{ {v}.rot }}}})">'
        '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"></path></svg></span>')
RING = ('<div style="position:relative;width:{sz}px;height:{sz}px;flex:none"><svg width="{sz}" height="{sz}" viewBox="0 0 42 42" style="transform:rotate(-90deg)">'
        '<circle cx="21" cy="21" r="17" fill="none" stroke="var(--color-hairline-soft)" stroke-width="5"></circle>'
        '<circle cx="21" cy="21" r="17" fill="none" stroke="var(--color-ink)" stroke-width="5" stroke-linecap="round" pathLength="100" stroke-dasharray="{{{{ {dash} }}}}"></circle></svg>'
        '<span style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:{fs}px;font-weight:600;font-variant-numeric:tabular-nums">{{{{ {lab} }}}}</span></div>')

TEMPLATE = f"""
              <sc-if value="{{{{ pn.isSignals }}}}" hint-placeholder-val="{{{{ false }}}}">
                <span style="font-size:26px;font-weight:400;letter-spacing:-0.325px">초기 신호</span>
                <span style="{SUB}">쇼핑몰 판매가 오르기 전에 바깥에서 먼저 주목받기 시작한 특징과 표현입니다.</span>
                {SEG.format(lst='sigViews')}

                <sc-if value="{{{{ sigVSum }}}}" hint-placeholder-val="{{{{ true }}}}">
                  <x-import component="MagicBento" from="./MagicBento.jsx" items="{{{{ sigBento }}}}" columns="{{{{ 4 }}}}" row-height="{{{{ 150 }}}}" gap="{{{{ 12 }}}}" radius="{{{{ 12 }}}}" hint-size="100%,480px"></x-import>
                </sc-if>

                <sc-if value="{{{{ sigVList }}}}" hint-placeholder-val="{{{{ false }}}}">
                  <section data-anim="rise" style="{CARD};display:flex;flex-direction:column;overflow:hidden">
                    <div style="display:grid;grid-template-columns:minmax(0,1.5fr) 150px 70px 44px 20px;gap:14px;padding:8px 20px;font-size:11px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);{ROWB}"><span>신호</span><span>언급, 최근 5주</span><span>증가</span><span>호평</span><span></span></div>
                    <sc-for list="{{{{ sigRows }}}}" as="c" hint-placeholder-count="4"><div>
                      <div onClick="{{{{ c.toggle }}}}" style="display:grid;grid-template-columns:minmax(0,1.5fr) 150px 70px 44px 20px;gap:14px;align-items:center;padding:12px 20px;cursor:pointer;background:{{{{ c.rowBg }}}};{ROWB}">
                        <span style="display:flex;align-items:center;gap:8px;min-width:0"><span style="font-size:14px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{{{{ c.name }}}}</span><span style="{CHIP}">{{{{ c.kind }}}}</span></span>
                        <svg viewBox="0 0 300 100" preserveAspectRatio="none" style="width:150px;height:30px;overflow:visible"><path d="{{{{ c.area }}}}" fill="var(--color-surface-strong)"></path><path d="{{{{ c.blogPath }}}}" fill="none" stroke="var(--color-ink)" stroke-width="2" vector-effect="non-scaling-stroke"></path></svg>
                        <span style="font-family:var(--font-mono);font-size:13px;font-weight:600">{{{{ c.change }}}}</span>
                        {RING.format(sz=36, dash='c.likeDash', lab='c.likeNum', fs=10)}
                        {CHEV.format(v='c')}
                      </div>
                      <sc-if value="{{{{ c.open }}}}" hint-placeholder-val="{{{{ false }}}}"><div style="display:flex;flex-direction:column;background:var(--color-canvas-soft);{ROWB}">
                        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:12px;padding:14px 20px">
                          <div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">따로 쓴 사람</span><span style="font-size:18px;font-variant-numeric:tabular-nums">{{{{ c.authors }}}}명</span></div>
                          <div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">재공유</span><span style="font-size:18px;font-variant-numeric:tabular-nums">{{{{ c.reshares }}}}건</span></div>
                          <div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">블로그, 유튜브</span><span style="font-size:18px;font-variant-numeric:tabular-nums">{{{{ c.blog }}}}, {{{{ c.youtube }}}}</span></div>
                          <div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">반응</span><span style="font-size:13px">호평 {{{{ c.likePct }}}}, 착용 {{{{ c.wornPct }}}}, 불만 {{{{ c.dislikePct }}}}</span></div>
                        </div>
                        <sc-for list="{{{{ c.quotes }}}}" as="q" hint-placeholder-count="2"><div style="display:grid;grid-template-columns:minmax(0,1fr) auto;gap:14px;padding:8px 20px;font-size:13px;border-top:1px solid var(--color-hairline-soft)"><span>{{{{ q.pre }}}}<span style="background:var(--color-surface-strong);border-radius:4px;padding:0 3px;font-weight:600">{{{{ q.hit }}}}</span>{{{{ q.post }}}}</span><span style="{SUB}">{{{{ q.src }}}}</span></div></sc-for>
                        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding:10px 20px 14px;border-top:1px solid var(--color-hairline-soft)"><sc-for list="{{{{ c.prods }}}}" as="p" hint-placeholder-count="3"><span style="border:1px solid var(--color-hairline);border-radius:8px;padding:3px 10px;font-size:12px;background:var(--color-surface-card)">{{{{ p.n }}}}</span></sc-for><span style="flex:1"></span><sc-for list="{{{{ c.stages }}}}" as="st" hint-placeholder-count="5"><span style="padding:2px 9px;border-radius:999px;font-size:11px;border:1px solid var(--color-hairline);background:{{{{ st.bg }}}};color:{{{{ st.fg }}}}">{{{{ st.t }}}}</span></sc-for></div>
                      </div></sc-if>
                    </div></sc-for>
                  </section>
                </sc-if>

                <sc-if value="{{{{ sigVAsp }}}}" hint-placeholder-val="{{{{ false }}}}">
                  {SEG.format(lst='aspChips')}
                  <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px">
                    <div style="{CARD};padding:16px 18px;display:flex;flex-direction:column;gap:4px"><span style="font-size:12px;color:var(--color-body)">'{{{{ asp.feature }}}}' 언급</span><span style="font-size:26px;font-variant-numeric:tabular-nums">{{{{ asp.total }}}}건</span><span style="font-size:11px;color:var(--color-muted)">최근 7일, 여러 품목 합계</span></div>
                    <div style="{CARD};padding:16px 18px;display:flex;align-items:center;gap:14px">{RING.format(sz=64, dash='asp.posDash', lab='asp.posPct', fs=13)}<div style="display:flex;flex-direction:column;gap:3px;font-size:12px"><span style="{SUB}">좋게 본 글</span><span>좋다 <b style="font-family:var(--font-mono)">{{{{ asp.pos }}}}</b></span><span>불편하다 <b style="font-family:var(--font-mono)">{{{{ asp.neg }}}}</b></span></div></div>
                    <div style="{CARD};padding:16px 18px;display:flex;flex-direction:column;gap:4px;grid-column:span 2"><span style="font-size:12px;color:var(--color-body)">찾은 공통점</span><span style="font-size:15px;line-height:1.6">{{{{ asp.insight }}}}</span></div>
                  </div>
                  <section data-anim="rise" style="{CARD};display:flex;flex-direction:column;overflow:hidden">
                    <div style="{HEAD}">품목마다 좋게 본 점과 불편한 점</div>
                    <div style="display:grid;grid-template-columns:70px minmax(0,1fr) minmax(0,1fr) 120px;gap:14px;padding:8px 20px;font-size:11px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);{ROWB}"><span>품목</span><span>좋게 본 점</span><span>불편한 점</span><span>비율</span></div>
                    <sc-for list="{{{{ asp.items }}}}" as="it" hint-placeholder-count="3"><div style="display:flex;flex-direction:column;gap:6px;padding:12px 20px;{ROWB}">
                      <div style="display:grid;grid-template-columns:70px minmax(0,1fr) minmax(0,1fr) 120px;gap:14px;align-items:center;font-size:13px"><span style="font-weight:600">{{{{ it.item }}}}</span><span>{{{{ it.pos }}}} <b style="font-family:var(--font-mono)">{{{{ it.posN }}}}</b></span><span style="color:var(--color-body)">{{{{ it.neg }}}} <b style="font-family:var(--font-mono)">{{{{ it.negN }}}}</b></span><span style="display:flex;height:8px;border-radius:999px;overflow:hidden;background:var(--color-surface-strong)"><span style="width:{{{{ it.posW }}}};background:var(--color-ink)"></span></span></div>
                      <span style="{SUB}">"{{{{ it.quote }}}}"</span>
                    </div></sc-for>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding:12px 20px 16px"><span style="{SUB}">이 특징을 가진 상품</span><sc-for list="{{{{ asp.products }}}}" as="p" hint-placeholder-count="3"><span style="border:1px solid var(--color-hairline);border-radius:8px;padding:3px 10px;font-size:12px">{{{{ p.n }}}} <span style="color:var(--color-muted)">{{{{ p.c }}}}</span></span></sc-for></div>
                  </section>
                </sc-if>

                <sc-if value="{{{{ sigVWear }}}}" hint-placeholder-val="{{{{ false }}}}">
                  <section data-anim="rise" style="{CARD};display:flex;flex-direction:column;overflow:hidden">
                    <div style="{HEAD}">입는 방식</div>
                    <div style="display:grid;grid-template-columns:minmax(140px,1.2fr) 80px minmax(140px,1fr) 64px minmax(160px,1.6fr);gap:14px;padding:8px 20px;font-size:11px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);{ROWB}"><span>방식</span><span>최근 6주</span><span>실제로 입은 글 / 추천 글</span><span>사람</span><span>원문</span></div>
                    <sc-for list="{{{{ sigWear }}}}" as="w" hint-placeholder-count="3"><div style="display:grid;grid-template-columns:minmax(140px,1.2fr) 80px minmax(140px,1fr) 64px minmax(160px,1.6fr);gap:14px;align-items:center;padding:12px 20px;font-size:13px;{ROWB}"><span style="font-weight:600">{{{{ w.way }}}}</span><span style="font-family:var(--font-mono);font-size:12px">{{{{ w.trend }}}}</span><span style="display:flex;align-items:center;gap:8px"><span style="flex:1;display:flex;height:8px;border-radius:999px;overflow:hidden;background:var(--color-surface-strong)"><span style="width:{{{{ w.wornW }}}};background:var(--color-ink)"></span></span><span style="font-family:var(--font-mono);font-size:12px">{{{{ w.worn }}}} / {{{{ w.rec }}}}</span></span><span style="font-family:var(--font-mono);font-size:12px">{{{{ w.authors }}}}명</span><span style="color:var(--color-body)">{{{{ w.quote }}}}</span></div></sc-for>
                    <div style="padding:12px 20px 16px;{SUB}">코디를 추천한 글보다 본인이 실제로 입었다고 쓴 글이 많고, 그런 사람이 여럿일 때 입는 방식이 바뀌는 신호로 봅니다.</div>
                  </section>
                </sc-if>

                <sc-if value="{{{{ sigVNew }}}}" hint-placeholder-val="{{{{ false }}}}">
                  <section data-anim="rise" style="{CARD};display:flex;flex-direction:column;overflow:hidden">
                    <div style="{HEAD}">처음 보는 표현</div>
                    <div style="display:grid;grid-template-columns:minmax(120px,1fr) 70px 80px minmax(160px,2fr) minmax(100px,1fr);gap:12px;padding:8px 20px;font-size:11px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);{ROWB}"><span>표현</span><span>처음 본 날</span><span>최근 6주</span><span>처음 본 문장</span><span>연결 후보 태그</span></div>
                    <sc-for list="{{{{ sigNew }}}}" as="n" hint-placeholder-count="3"><div style="display:grid;grid-template-columns:minmax(120px,1fr) 70px 80px minmax(160px,2fr) minmax(100px,1fr);gap:12px;padding:10px 20px;font-size:13px;{ROWB}"><span style="font-weight:600">{{{{ n.t }}}}</span><span style="font-family:var(--font-mono);font-size:12px">{{{{ n.first }}}}</span><span style="font-family:var(--font-mono);font-size:12px">{{{{ n.trend }}}}</span><span>{{{{ n.s }}}}</span><span><span style="{CHIP}">{{{{ n.link }}}}</span></span></div></sc-for>
                  </section>
                </sc-if>

                <sc-if value="{{{{ sigVEval }}}}" hint-placeholder-val="{{{{ false }}}}">
                  <section data-anim="rise" style="{CARD};display:flex;flex-direction:column;overflow:hidden">
                    <div style="{HEAD}">검증: 판매 반응보다 먼저 잡았나</div>
                    <div style="display:grid;grid-template-columns:minmax(100px,1fr) 110px 90px 70px minmax(140px,1.5fr);gap:12px;padding:8px 20px;font-size:11px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);{ROWB}"><span>소스</span><span>30건 중 미리 잡음</span><span>앞선 날수</span><span>헛경보</span><span>상태</span></div>
                    <sc-for list="{{{{ sigEval }}}}" as="e" hint-placeholder-count="4"><div style="display:grid;grid-template-columns:minmax(100px,1fr) 110px 90px 70px minmax(140px,1.5fr);gap:12px;padding:10px 20px;font-size:13px;{ROWB}"><span style="font-weight:600">{{{{ e.src }}}}</span><span style="font-variant-numeric:tabular-nums">{{{{ e.caught }}}}</span><span style="font-variant-numeric:tabular-nums">{{{{ e.lead }}}}</span><span style="font-variant-numeric:tabular-nums">{{{{ e.fa }}}}</span><span style="color:var(--color-muted)">{{{{ e.status }}}}</span></div></sc-for>
                    <div style="padding:12px 20px 16px;{SUB}">판매 반응은 쇼핑 클릭 지수로 정한 "팔리기 시작한 날" 30건입니다. 반년 안에 먼저 잡으면 미리 잡은 것으로 칩니다.</div>
                  </section>
                  <section data-anim="rise" style="{CARD};display:flex;flex-direction:column">
                    <div style="{HEAD}">연동: 쇼핑몰로 보내는 신호 (웹훅)</div>
                    <div style="padding:12px 20px 0;{SUB}">신호가 생기면 쇼핑몰이 지정한 주소로 아래 모양의 데이터를 보냅니다. 쇼핑몰은 태그 ID 로 자기 상품을 찾아 배치나 발주 검토에 씁니다.</div>
                    <div style="margin:12px 20px 20px;padding:14px 16px;background:var(--color-canvas);border-radius:8px;white-space:pre-wrap;font-family:var(--font-mono);font-size:12px;line-height:1.6">{{{{ sigHook }}}}</div>
                  </section>
                </sc-if>
              </sc-if>
"""


def _js(data: dict) -> str:
    """화면 계산부에 넣을 SIG 상수와 화면용 값 계산 코드."""
    return "const SIG = " + json.dumps(data, ensure_ascii=False) + ";\n"


BENTO_JS = r"""sigBento: (() => { const E = React.createElement, L = (t) => E('span', { style: { fontSize: 12, fontWeight: 600, color: 'var(--color-muted)' } }, t), N = (t, sz) => E('span', { style: { fontFamily: 'var(--font-mono)', fontSize: sz || 30, lineHeight: 1, fontVariantNumeric: 'tabular-nums' } }, t);
        const pc = v => parseInt(String(v).replace(/[^0-9-]/g, ''), 10) || 0, Wk = SIG.weeks || [];
        const ss = SIG.signals.slice().sort((a, b) => pc(b.change) - pc(a.change)), top = ss[0];
        const sum = top.series.youtube.map((v, i) => v + top.series.blog[i]), mx = Math.max(1, ...sum);
        const pts = sum.map((v, i) => [i * 300 / Math.max(1, sum.length - 1), 92 - v / mx * 84]);
        const path = pts.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ');
        const R = SIG.signals.reduce((a, x) => ({ like: a.like + x.reaction.like, worn: a.worn + x.reaction.worn, dislike: a.dislike + x.reaction.dislike }), { like: 0, worn: 0, dislike: 0 }), RT = Math.max(1, R.like + R.worn + R.dislike);
        const pct = v => Math.round(v / RT * 100);
        const ring = (p, label, sub) => E('div', { key: 'ring', style: { position: 'relative', width: 72, height: 72, flex: 'none' } }, E('svg', { width: 72, height: 72, viewBox: '0 0 42 42', style: { transform: 'rotate(-90deg)' } }, E('circle', { cx: 21, cy: 21, r: 17, fill: 'none', stroke: 'var(--color-hairline-soft)', strokeWidth: 4 }), E('circle', { className: 'mb-draw', cx: 21, cy: 21, r: 17, fill: 'none', stroke: 'var(--color-ink)', strokeWidth: 4, strokeLinecap: 'round', pathLength: 100, strokeDasharray: p + ' 100' })), E('span', { style: { position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', lineHeight: 1.1 } }, E('span', { style: { fontFamily: 'var(--font-mono)', fontSize: 14, fontWeight: 600 } }, label), sub ? E('span', { style: { fontSize: 10, color: 'var(--color-muted)' } }, sub) : null));
        const row = (l, v, k) => E('div', { key: k || l, style: { display: 'flex', justifyContent: 'space-between', fontSize: 12, gap: 8 } }, E('span', null, l), N(v, 13));
        const smx = Math.max(1, ...SIG.sources.map(x => x.v)), cmx = Math.max(1, ...ss.map(x => pc(x.change)));
        const CK = E('svg', { width: 11, height: 11, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 3, strokeLinecap: 'round', strokeLinejoin: 'round' }, E('path', { d: 'M5 12.5l4.5 4.5L19 7.5' }));
        return [
          { id: 'stop', colSpan: 2, rowSpan: 2, title: top.name, content: [L('가장 빠르게 늘어난 신호'), E('div', { key: 'h', style: { display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap' } }, E('span', { style: { fontSize: 28, fontWeight: 400, letterSpacing: '-0.6px' } }, top.name), N(top.change, 22)),
            E('div', { key: 's', style: { position: 'relative', flex: 1, minHeight: 0, margin: '14px 10px 18px' } }, E('svg', { viewBox: '0 0 300 100', preserveAspectRatio: 'none', style: { position: 'absolute', inset: 0, width: '100%', height: '100%', overflow: 'visible' } }, E('path', { d: path + ' L300 100 L0 100 Z', fill: 'var(--color-surface-strong)' }), E('path', { className: 'mb-draw', pathLength: 1, d: path, fill: 'none', stroke: 'var(--color-ink)', strokeWidth: 2, vectorEffect: 'non-scaling-stroke' })),
              pts.map((p, k) => E('span', { key: 'v' + k, style: { position: 'absolute', left: (p[0] / 3) + '%', top: p[1] + '%', transform: 'translate(-50%, -150%)', fontFamily: 'var(--font-mono)', fontSize: 12, fontWeight: k === pts.length - 1 ? 700 : 500, color: k === pts.length - 1 ? 'var(--color-ink)' : 'var(--color-body)', textShadow: '0 0 3px var(--color-surface-card), 0 0 3px var(--color-surface-card)' } }, sum[k])),
              pts.map((p, k) => E('span', { key: 'd' + k, style: { position: 'absolute', left: (p[0] / 3) + '%', top: p[1] + '%', width: 7, height: 7, margin: '-3.5px 0 0 -3.5px', borderRadius: 4, background: 'var(--color-ink)', boxShadow: '0 0 0 2px var(--color-surface-card)' } })),
              Wk.map((w, k) => E('span', { key: 'w' + k, style: { position: 'absolute', left: (k * 100 / Math.max(1, Wk.length - 1)) + '%', bottom: -16, transform: 'translateX(-50%)', fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--color-muted)' } }, w))),
            E('span', { key: 'f', style: { fontSize: 13, color: 'var(--color-body)' } }, '유튜브와 블로그 언급 ', E('b', { style: { fontFamily: 'var(--font-mono)', color: 'var(--color-ink)' } }, sum[0] + ' → ' + sum[sum.length - 1]), ', 처음 늘기 시작 ' + top.first)] },
          { id: 'srank', colSpan: 2, title: '신호별 증가율', content: [L('신호별 증가율, 최근 7일'), E('div', { key: 'b', style: { display: 'grid', gridTemplateColumns: 'repeat(' + ss.length + ', minmax(0,1fr))', gap: 10, alignItems: 'end', flex: 1, minHeight: 0 } }, ss.map((x, i) => E('div', { key: x.name, 'data-tip': x.name + ' ' + x.change, style: { display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4, height: '100%', justifyContent: 'flex-end' } },
            E('span', { style: { fontFamily: 'var(--font-mono)', fontSize: 11 } }, x.change), E('span', { style: { width: '70%', height: Math.max(6, pc(x.change) / cmx * 70) + '%', borderRadius: 3, background: i === 0 ? 'var(--color-ink)' : 'var(--color-hairline-strong)' } }), E('span', { style: { fontSize: 10, color: 'var(--color-body)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: '100%' } }, x.name))))] },
          { id: 'sreact', title: '반응', content: [L('반응 비율'), E('div', { key: 'r', style: { display: 'flex', alignItems: 'center', gap: 12, flex: 1 } }, ring(pct(R.like), pct(R.like) + '%', '호평'), E('div', { style: { display: 'flex', flexDirection: 'column', gap: 4, flex: 1 } }, row('호평', pct(R.like) + '%'), row('착용', pct(R.worn) + '%'), row('불만', pct(R.dislike) + '%')))] },
          { id: 'snew', title: '처음 보는 표현', content: [L('처음 보는 표현'), N(SIG.newTerms.length + '개'), E('span', { key: 'x', style: { fontSize: 12, color: 'var(--color-body)' } }, (SIG.newTerms[0] || {}).t + ' 외, 최근 6주')] },
          { id: 'seval', title: '검증', content: [L('검색의 선행 포착'), E('div', { key: 'e', style: { display: 'flex', alignItems: 'center', gap: 12, flex: 1 } }, ring(10, '3/30'), E('div', { style: { display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, color: 'var(--color-body)' } }, E('span', null, '판매 반응 30건 중'), E('span', null, '유튜브는 수집 중')))] },
          { id: 'ssrc', title: '소스별 언급', content: [L('소스별 언급, 최근 7일'), ...SIG.sources.map(x => E('div', { key: x.n, style: { display: 'grid', gridTemplateColumns: '52px 1fr 34px', alignItems: 'center', gap: 8, fontSize: 12 } }, E('span', null, x.n), E('span', { style: { height: 6, borderRadius: 3, background: 'var(--color-surface-strong)', position: 'relative', overflow: 'hidden' } }, E('i', { style: { position: 'absolute', inset: 0, width: Math.round(x.v / smx * 100) + '%', background: 'var(--color-ink)', borderRadius: 3 } })), N(x.v ? x.v : '준비', 12)))] },
          { id: 'sflow', colSpan: 2, title: '흐름', content: [L('신호에서 행동까지'), E('div', { key: 'f', className: 'mb-flow', style: { '--n': 5 } }, E('span', { className: 'mb-rail' }, E('i')), ['외부 신호 포착', '관련 상품 찾기', '쇼핑몰 반응', '지속 판정', '행동 제안'].map((t, i) => E('div', { key: t, className: 'mb-step', style: { '--i': i } }, E('span', { className: 'mb-st' }, E('span', { className: 'mb-pend' }), E('span', { className: 'mb-spin' }), E('span', { className: 'mb-done' }, CK)), E('span', null, t)))),
            E('span', { key: 'm', className: 'mb-flowmsg' }, '앞의 둘은 새로 만드는 단계, 뒤의 셋은 기존 시스템')] },
        ]; })(),
      """


def _ret() -> str:
    """return 객체에 넣을 화면용 값. 기존 INK, MUTED 변수와 MagicBento 를 그대로 쓴다."""
    stages = json.dumps(STAGES, ensure_ascii=False)
    card = (
        "sigCards: SIG.signals.map(x => { const ys = x.series.youtube, bs = x.series.blog, mx = Math.max(1, ...ys, ...bs), n = Math.max(1, bs.length - 1); "
        "const P = a => a.map((v, i) => (i ? 'L' : 'M') + (i * 300 / n).toFixed(1) + ' ' + (92 - v / mx * 84).toFixed(1)).join(' '); "
        "const r = x.reaction, T = Math.max(1, r.like + r.worn + r.dislike); "
        "return { ...x, meta: '처음 늘기 시작 ' + x.first, blogPath: P(bs), ytPath: P(ys), area: P(bs) + ' L300 100 L0 100 Z', "
        "wk: (SIG.weeks || []).map((t, i, a) => ({ t, x: (i * 100 / Math.max(1, a.length - 1)) + '%' })), "
        "likePct: Math.round(r.like / T * 100) + '%', wornPct: Math.round(r.worn / T * 100) + '%', dislikePct: Math.round(r.dislike / T * 100) + '%', "
        "likeDash: Math.round(r.like / T * 100) + ' 100', wornDash: Math.round((r.like + r.worn) / T * 100) + ' 100', "
        "tags: x.tags.map(v => ({ v })), prods: x.products, "
        f"stages: {stages}.map((t, j) => ({{ t, bg: j < x.stage ? 'var(--color-surface-strong)' : j === x.stage ? INK : 'transparent', fg: j === x.stage ? 'var(--color-canvas)' : j < x.stage ? INK : MUTED }})) }}; }}),\n"
    )
    return (
        BENTO_JS + card +
        "      sigNew: SIG.newTerms, sigEval: SIG.eval,\n"
        "      ...(() => { const v = s.sigView || 'sum', V = [['sum', '요약'], ['list', '신호'], ['asp', '특징과 감성'], ['wear', '입는 방식'], ['new', '처음 보는 표현'], ['eval', '검증과 연동']]; "
        "return { sigViews: V.map(([k, label]) => ({ label, bg: v === k ? INK : 'transparent', fg: v === k ? 'var(--color-canvas)' : 'var(--color-body)', go: () => this.setState({ sigView: k }) })), "
        "sigVSum: v === 'sum', sigVList: v === 'list', sigVAsp: v === 'asp', sigVWear: v === 'wear', sigVNew: v === 'new', sigVEval: v === 'eval' }; })(),\n"
        "      ...(() => { const op = s.sigOpen === undefined ? SIG.signals[0].name : s.sigOpen; "
        "return { sigRows: SIG.signals.map(x => { const bs = x.series.blog, mx = Math.max(1, ...bs), n = Math.max(1, bs.length - 1); "
        "const P = bs.map((v, i) => (i ? 'L' : 'M') + (i * 300 / n).toFixed(1) + ' ' + (92 - v / mx * 84).toFixed(1)).join(' '); "
        "const r = x.reaction, T = Math.max(1, r.like + r.worn + r.dislike), lp = Math.round(r.like / T * 100), on = op === x.name; "
        "return { ...x, blogPath: P, area: P + ' L300 100 L0 100 Z', likeDash: lp + ' 100', likeNum: lp, likePct: lp + '%', wornPct: Math.round(r.worn / T * 100) + '%', dislikePct: Math.round(r.dislike / T * 100) + '%', "
        "prods: x.products, open: on, rot: on ? '180deg' : '0deg', rowBg: on ? 'var(--color-canvas-soft)' : 'transparent', toggle: () => this.setState({ sigOpen: on ? null : x.name }), "
        f"stages: {stages}.map((t, j) => ({{ t, bg: j < x.stage ? 'var(--color-surface-strong)' : j === x.stage ? INK : 'transparent', fg: j === x.stage ? 'var(--color-canvas)' : j < x.stage ? INK : MUTED }})) }}; }}) }}; }})(),\n"
        "      ...(() => { const A = SIG.aspects || [], f = s.sigAsp || (A[0] || {}).feature, a = A.find(x => x.feature === f) || A[0] || { items: [], products: [] }; "
        "const pp = Math.round(a.pos / Math.max(1, a.pos + a.neg) * 100); "
        "return { aspChips: A.map(x => ({ label: x.feature, bg: x.feature === a.feature ? INK : 'transparent', fg: x.feature === a.feature ? 'var(--color-canvas)' : 'var(--color-body)', go: () => this.setState({ sigAsp: x.feature }) })), "
        "asp: { ...a, posPct: pp + '%', posDash: pp + ' 100', items: a.items.map(it => ({ ...it, posW: Math.round(it.posN / Math.max(1, it.posN + it.negN) * 100) + '%' })) } }; })(),\n"
        "      sigWear: (SIG.wear || []).map(w => ({ ...w, wornW: Math.round(w.worn / Math.max(1, w.worn + w.rec) * 100) + '%' })),\n"
        "      sigHook: JSON.stringify({ type: 'trend_signal', detected_at: SIG.signals[0].first, label: SIG.signals[0].name, tags: SIG.signals[0].tags, "
        "change_7d: SIG.signals[0].change, reaction: SIG.signals[0].reaction, evidence: SIG.signals[0].quotes.map(q => q.src) }, null, 2),\n      "
    )


ACT_TEMPLATE = f"""
              <sc-if value="{{{{ pn.isActions }}}}" hint-placeholder-val="{{{{ false }}}}">
                <span style="font-size:26px;font-weight:400;letter-spacing:-0.325px">이번 주 할 일</span>
                <span style="{SUB}">이번 주 신호를 셀러의 상품과 재고에 맞춰 다음 행동을 고릅니다. 셀러 상품, 재고, 판매는 가상 데이터입니다.</span>
                <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:12px">
                  <sc-for list="{{{{ actTiles }}}}" as="t" hint-placeholder-count="4"><div data-anim="rise" data-anim-i="{{{{ $index }}}}" style="{CARD};padding:14px 16px;display:flex;flex-direction:column;gap:4px"><span style="font-size:12px;color:var(--color-body)">{{{{ t.label }}}}</span><span style="font-size:24px;font-variant-numeric:tabular-nums">{{{{ t.value }}}}</span></div></sc-for>
                </div>
                <section data-anim="rise" style="{CARD};display:flex;flex-direction:column;overflow:hidden">
                  <div style="display:grid;grid-template-columns:110px 150px 90px minmax(0,1fr) 20px;gap:14px;padding:8px 20px;font-size:11px;font-weight:600;color:var(--color-body);background:var(--color-canvas-soft);{ROWB}"><span>유형</span><span>행동</span><span>신호</span><span>이유</span><span></span></div>
                  <sc-for list="{{{{ actRows }}}}" as="a" hint-placeholder-count="6"><div>
                    <div onClick="{{{{ a.toggle }}}}" style="display:grid;grid-template-columns:110px 150px 90px minmax(0,1fr) 20px;gap:14px;align-items:center;padding:12px 20px;cursor:pointer;font-size:13px;background:{{{{ a.rowBg }}}};{ROWB}"><span style="font-weight:600">{{{{ a.type }}}}</span><span style="display:flex;align-items:center;gap:6px"><span style="{CHIP};background:var(--color-ink);color:var(--color-canvas)">{{{{ a.action }}}}</span><span style="font-size:12px;font-weight:600">{{{{ a.qtyText }}}}</span></span><span style="color:var(--color-body)">{{{{ a.signal }}}}</span><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--color-body)">{{{{ a.reason }}}}</span>{CHEV.format(v='a')}</div>
                    <sc-if value="{{{{ a.open }}}}" hint-placeholder-val="{{{{ false }}}}"><div style="display:flex;flex-direction:column;background:var(--color-canvas-soft);{ROWB}">
                      <div style="padding:12px 20px 0;font-size:14px;line-height:1.7">{{{{ a.reason }}}}</div>
                      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:12px;padding:12px 20px 14px"><sc-for list="{{{{ a.kv }}}}" as="k" hint-placeholder-count="5"><div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">{{{{ k.k }}}}</span><span style="font-size:15px;font-variant-numeric:tabular-nums">{{{{ k.v }}}}</span><span style="font-size:11px;color:var(--color-muted)">{{{{ k.s }}}}</span></div></sc-for></div>
                      <sc-if value="{{{{ a.hasRefs }}}}" hint-placeholder-val="{{{{ false }}}}"><sc-for list="{{{{ a.refs }}}}" as="r" hint-placeholder-count="3"><div style="display:grid;grid-template-columns:48px 56px 120px minmax(0,1fr);gap:12px;padding:8px 20px;font-size:13px;border-top:1px solid var(--color-hairline-soft)"><span style="color:var(--color-muted)">{{{{ r.rank }}}}</span><span style="font-weight:600">{{{{ r.move }}}}</span><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{{{{ r.brand }}}}</span><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{{{{ r.name }}}}</span></div></sc-for></sc-if>
                    </div></sc-if>
                  </div></sc-for>
                </section>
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
     "help: { signals: '바깥에서 먼저 늘기 시작한 특징과 표현입니다. 카드마다 근거 원문과 함께 볼 상품, 지금 몇 단계까지 왔는지 보세요.', "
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
               "return Object.entries(c).map(([label, v]) => ({ label, value: v + '개' })); })(),\n"
               "      actRows: ACT.map(x => { const on = s.actOpen === x.type; return { ...x, open: on, rot: on ? '180deg' : '0deg', rowBg: on ? 'var(--color-canvas-soft)' : 'transparent', toggle: () => this.setState({ actOpen: on ? null : x.type }) }; }),\n      ")
    src = src.replace(anchor, "      " + _ret() + act_ret + "ledgerTiles: [")
    anchor = '              <sc-if value="{{ pn.isLedger }}" hint-placeholder-val="{{ false }}">'
    if src.count(anchor) != 1:
        raise SystemExit("흐름 메뉴 패치: 검증 기록 화면 기준점을 못 찾았다")
    src = src.replace(anchor, TEMPLATE.rstrip("\n") + "\n" + ACT_TEMPLATE.rstrip("\n") + "\n\n" + anchor)
    return src, n + 3
