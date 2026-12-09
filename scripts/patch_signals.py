"""모니터(v9)의 메뉴를 새 흐름 5단계로 묶고 '초기 신호', '이번 주 할 일' 화면을 넣는다.

patch_design.py 가 부른다.

원본 디자인 파일(design/Trend Monitor v9.dc.html)은 Claude Design 이 만든 것이라 손대지 않고,
배포판을 만들 때 기존 화면(주간 요약, 검증 기록)과 같은 방식으로 붙인다.

  메뉴     '흐름' 묶음 = 1 초기 신호, 2 유형과 상품, 3 급상승 상품, 4 검증 기록, 5 이번 주 할 일.
           '보고' 묶음 = 주간 요약, 알림, 기준 설정. '지금 유행(2차)'은 초기 신호와 겹쳐 메뉴에서 뺀다
           (명령 창으로는 연다). 새 아이콘 spark, flag 는 build_web.sh 가 부품 복사본에 더한다
  첫 화면   초기 신호로 연다. 오른쪽 속성 칸은 닫힌 채로. 처음 한 번은 4단계 시작 안내를 띄운다
           (patch_onboard.py, 2026-11-26 처음 와서 뭘 할지 모르겠다는 의견)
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

# 아래 조각은 모두 원본 v9 에 이미 있는 것을 그대로 옮겼다.
#   JR      기간 선택의 '빠른 선택' JellyRadio (부품, 젤리 효과)
#   HEAD    '유형 점수' 카드 머리 + ? 도움말 (data-q, data-tip)
#   TH, ROW '유형 점수' 표의 머리줄과 펼치는 줄 (button, aria-expanded, style-hover, ▾/▴, data-anim rise)
#   RING    유형 카드의 점수 고리 (data-anim fade, data-count)
#   BAR     점수 막대 (data-anim bar), SPARK 5주 꺾은선 (data-anim draw)
JR = ('<div style="margin:0 -7px;overflow:hidden;align-self:stretch"><x-import component="JellyRadio" from="./JellyRadio.jsx" '
      'items="{{{{ {v}.items }}}}" value="{{{{ {v}.value }}}}" on-change="{{{{ {v}.change }}}}" chip-color="var(--color-surface-strong)" '
      'active-color="var(--color-ink)" text-color="var(--color-ink)" active-text-color="var(--color-canvas)" size="sm" gap="{{{{ 4 }}}}" '
      'radius="{{{{ 14 }}}}" swell="{{{{ 0.12 }}}}" barge="{{{{ 3 }}}}" aria-label="{label}" hint-size="100%,40px"></x-import></div>')
Q = ('<span data-q="1" tabindex="0" role="button" aria-label="도움말" data-tip="{tip}" style="display:inline-flex;align-items:center;'
     'justify-content:center;width:18px;height:18px;border-radius:9px;border:1px solid var(--color-hairline-strong);font-size:11px;'
     'font-weight:600;color:var(--color-muted);cursor:help;flex:none">?</span>')
SEC = f'section data-anim="rise" style="{CARD};display:flex;flex-direction:column"'
HEAD = '<div style="display:flex;align-items:center;gap:8px;padding:14px 20px 12px;flex-wrap:wrap"><span style="font-size:17px;font-weight:600">{t}</span>{q}</div>'
TH = ('<div style="display:grid;grid-template-columns:{g};gap:10px;padding:8px 20px;border-top:1px solid var(--color-hairline);'
      'border-bottom:1px solid var(--color-hairline-soft);font-size:11px;color:var(--color-muted)">{cells}</div>')
ROWO = ('<div style="display:flex;flex-direction:column;border-bottom:1px solid var(--color-hairline-soft);background:{{{{ {v}.bg }}}};transition:background 120ms ease">'
        '<button onClick="{{{{ {v}.toggle }}}}" aria-expanded="{{{{ {v}.exp }}}}" style="display:grid;grid-template-columns:{g};gap:10px;align-items:center;'
        'padding:9px 20px;border:0;background:transparent;cursor:pointer;text-align:left;font-family:var(--font-sans);color:var(--color-ink)" '
        'style-hover="background:var(--color-canvas-soft)">')
ROWC = '<span style="font-size:11px;color:var(--color-muted)">{{{{ {v}.caret }}}}</span></button>'
OPEN = '<sc-if value="{{{{ {v}.exp }}}}" hint-placeholder-val="{{{{ false }}}}"><div data-anim="rise" style="padding:4px 20px 16px;display:flex;flex-direction:column;gap:10px">'
PLAIN = ('<div data-tip="{tip}" style="display:grid;grid-template-columns:{g};gap:10px;align-items:center;padding:9px 20px;'
         'border-bottom:1px solid var(--color-hairline-soft);font-size:13px">')
RING = ('<div style="position:relative;width:{sz}px;height:{sz}px;flex:none"><svg width="{sz}" height="{sz}" viewBox="0 0 42 42" style="transform:rotate(-90deg)">'
        '<circle cx="21" cy="21" r="17" fill="none" stroke="var(--color-hairline-soft)" stroke-width="4"></circle>'
        '<circle cx="21" cy="21" r="17" fill="none" stroke="var(--color-ink)" stroke-width="4" stroke-linecap="round" pathLength="100" data-anim="fade" stroke-dasharray="{{{{ {dash} }}}}"></circle></svg>'
        '<span data-count="{{{{ {n} }}}}" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:{fs}px;font-weight:600;font-variant-numeric:tabular-nums">{{{{ {n} }}}}</span></div>')
BAR = ('<span style="flex:1;height:{h}px;border-radius:{r}px;background:var(--color-hairline-soft);overflow:hidden"><span data-anim="bar" '
       'style="display:block;height:100%;transform-origin:left;border-radius:{r}px;width:{{{{ {w} }}}};background:{c}"></span></span>')
SPARK = ('<svg width="72" height="28" viewBox="0 0 120 28" preserveAspectRatio="none" style="flex:none;overflow:visible"><path d="{{{{ {d} }}}}" '
         'pathLength="1" data-anim="draw" fill="none" stroke="var(--color-ink)" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"></path></svg>')
PARTS = ('<sc-for list="{{{{ {v}.parts }}}}" as="p" hint-placeholder-count="3"><div data-tip="{{{{ p.desc }}}}" style="display:grid;grid-template-columns:40px minmax(0,1fr) 44px;'
         'gap:10px;align-items:center;font-size:13px"><span style="font-weight:600">{{{{ p.label }}}}</span><span style="height:8px;border-radius:4px;background:var(--color-hairline-soft);overflow:hidden">'
         '<span data-anim="bar" style="display:block;height:100%;transform-origin:left;background:var(--color-ink);width:{{{{ p.w }}}}"></span></span>'
         '<span style="text-align:right;font-variant-numeric:tabular-nums">{{{{ p.v }}}}</span></div></sc-for>')
KV = ('<div style="display:grid;grid-template-columns:auto minmax(0,1fr);gap:4px 12px;font-size:12px;color:var(--color-body);padding-top:8px;'
      'border-top:1px solid var(--color-hairline-soft)">{body}</div>')
PILL = 'border:1px solid var(--color-hairline);border-radius:8px;padding:3px 10px;font-size:12px;background:var(--color-surface-card)'

G_SIG = 'minmax(120px,1.4fr) minmax(90px,1fr) 128px 60px 56px 14px'
G_ASP = 'minmax(56px,80px) minmax(0,1fr) minmax(0,1fr) minmax(90px,1fr) 14px'
G_WEAR = 'minmax(120px,1.2fr) 64px minmax(120px,1fr) 44px'
G_NEW = 'minmax(110px,1fr) 64px 72px minmax(150px,2fr) minmax(90px,1fr)'
G_EVAL = 'minmax(90px,1fr) 100px 72px 56px minmax(130px,1.5fr)'
G_ACT = 'minmax(64px,100px) minmax(120px,160px) 56px minmax(0,1fr) 14px'


def _th(g, *cells):
    return TH.format(g=g, cells="".join(f"<span>{c}</span>" for c in cells))


TEMPLATE = f"""
              <sc-if value="{{{{ pn.isSignals }}}}" hint-placeholder-val="{{{{ false }}}}">
                <div style="display:flex;flex-direction:column;gap:6px"><span style="display:flex;align-items:center;gap:8px"><span style="font-size:26px;font-weight:400;letter-spacing:-0.325px">초기 신호</span>{Q.format(tip='언급, 반응과 인용은 설명용 예시입니다. 검색 선행 평가는 실제 결과입니다.')}</span><span style="{SUB}">설명용 예시 (유튜브, 블로그 10/27~11/24) / 검색 선행 평가는 실측</span></div>
                {JR.format(v='sigJr', label='초기 신호 보기')}

                <sc-if value="{{{{ sigVSum }}}}" hint-placeholder-val="{{{{ true }}}}">
                  <x-import component="MagicBento" from="./MagicBento.jsx" items="{{{{ sigBento }}}}" columns="{{{{ 4 }}}}" row-height="{{{{ 150 }}}}" gap="{{{{ 12 }}}}" radius="{{{{ 12 }}}}" hint-size="100%,480px"></x-import>
                </sc-if>

                <sc-if value="{{{{ sigVList }}}}" hint-placeholder-val="{{{{ false }}}}">
                  <{SEC}>
                    {HEAD.format(t='이번 주 신호', q=Q.format(tip='줄을 누르면 반응 비율, 근거 원문, 함께 볼 상품, 지금 몇 단계인지 펼쳐집니다. 따로 쓴 사람이 재공유보다 많아야 여러 사람이 각자 찾기 시작한 것입니다.'))}
                    {_th(G_SIG, '신호', '호평', '언급, 5주', '<span style="display:block;text-align:right">증가</span>', '<span style="display:block;text-align:right">작성자</span>', '')}
                    <sc-for list="{{{{ sigRows }}}}" as="r" hint-placeholder-count="4">
                      {ROWO.format(v='r', g=G_SIG)}
                        <span style="display:flex;align-items:center;gap:8px;min-width:0"><span style="font-size:14px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{{{{ r.name }}}}</span><span style="{CHIP}">{{{{ r.kind }}}}</span></span>
                        <span style="display:flex;align-items:center;gap:8px;min-width:0"><span data-count="{{{{ r.likeNum }}}}" style="font-size:18px;font-variant-numeric:tabular-nums;width:26px;text-align:right;flex:none">{{{{ r.likeNum }}}}</span>{BAR.format(h=6, r=3, w='r.likeW', c='var(--color-ink)')}</span>
                        <span data-tip="블로그 언급, 최근 5주" style="display:flex;align-items:center;gap:6px">{SPARK.format(d='r.spark')}<span style="font-size:12px;color:var(--color-body);font-variant-numeric:tabular-nums;white-space:nowrap">{{{{ r.sparkTxt }}}}</span></span>
                        <span style="font-size:13px;font-weight:600;text-align:right;font-variant-numeric:tabular-nums">{{{{ r.change }}}}</span>
                        <span data-tip="따로 쓴 사람 {{{{ r.authors }}}}명, 재공유 {{{{ r.reshares }}}}건" style="font-size:13px;text-align:right;font-variant-numeric:tabular-nums">{{{{ r.authors }}}}</span>
                      {ROWC.format(v='r')}
                      {OPEN.format(v='r')}
                          {PARTS.format(v='r')}
                          <sc-for list="{{{{ r.quotes }}}}" as="q" hint-placeholder-count="2"><div style="display:grid;grid-template-columns:minmax(0,1fr) auto;gap:12px;font-size:13px"><span>{{{{ q.pre }}}}<span style="background:var(--color-surface-strong);border-radius:4px;padding:0 3px;font-weight:600">{{{{ q.hit }}}}</span>{{{{ q.post }}}}</span><span style="{SUB}">{{{{ q.src }}}}</span></div></sc-for>
                          {KV.format(body='<span>따로 쓴 사람</span><span style="font-variant-numeric:tabular-nums;color:var(--color-ink)">{{ r.authors }}명</span><span>재공유</span><span style="font-variant-numeric:tabular-nums;color:var(--color-ink)">{{ r.reshares }}건</span><span>블로그, 유튜브</span><span style="font-variant-numeric:tabular-nums;color:var(--color-ink)">{{ r.blog }}, {{ r.youtube }}</span><span>처음 늘기 시작</span><span style="font-variant-numeric:tabular-nums;color:var(--color-ink)">{{ r.first }}</span>')}
                          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center"><sc-for list="{{{{ r.products }}}}" as="p" hint-placeholder-count="3"><span data-anim="pop" data-anim-i="{{{{ $index }}}}" style="{PILL}">{{{{ p.n }}}}</span></sc-for><span style="flex:1"></span><sc-for list="{{{{ r.stages }}}}" as="st" hint-placeholder-count="5"><span style="padding:2px 9px;border-radius:999px;font-size:11px;border:1px solid var(--color-hairline);background:{{{{ st.bg }}}};color:{{{{ st.fg }}}}">{{{{ st.t }}}}</span></sc-for></div>
                        </div></sc-if>
                      </div>
                    </sc-for>
                  </section>
                </sc-if>

                <sc-if value="{{{{ sigVAsp }}}}" hint-placeholder-val="{{{{ false }}}}">
                  {JR.format(v='aspJr', label='특징 고르기')}
                  <section data-anim="rise" style="{CARD};padding:22px;display:flex;flex-direction:column;gap:14px">
                    <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap"><span style="font-size:28px;font-weight:400;letter-spacing:-0.5px">{{{{ asp.feature }}}}</span><span style="{CHIP}">특징</span>{Q.format(tip='같은 특징이라도 좋게 쓴 글과 불편하다고 쓴 글을 나눠 셉니다. 한국어 감성 분석 모델로 문장마다 판단합니다.')}</div>
                    <div style="display:flex;flex-wrap:wrap;gap:20px;align-items:center;border-top:1px solid var(--color-hairline-soft);padding-top:14px">
                      <div style="display:flex;flex-direction:column;gap:2px;flex:none"><span style="font-size:12px;color:var(--color-muted)">언급, 최근 7일</span><span style="display:flex;align-items:baseline;gap:4px;white-space:nowrap"><span data-count="{{{{ asp.total }}}}" style="font-size:40px;line-height:1;letter-spacing:-1px;font-variant-numeric:tabular-nums">{{{{ asp.total }}}}</span><span style="font-size:13px;color:var(--color-muted)">건</span></span></div>
                      <div style="display:flex;align-items:center;gap:12px;flex:none">{RING.format(sz=52, dash='asp.posDash', n='asp.posNum', fs=15)}<div style="display:flex;flex-direction:column;gap:3px;font-size:12px;color:var(--color-body)"><span>좋게 본 글 <span style="font-variant-numeric:tabular-nums;color:var(--color-ink)">{{{{ asp.pos }}}}</span></span><span>불편한 글 <span style="font-variant-numeric:tabular-nums;color:var(--color-ink)">{{{{ asp.neg }}}}</span></span></div></div>
                      <div style="flex:1 1 260px;min-width:0;display:flex;flex-direction:column;gap:4px"><span style="font-size:12px;color:var(--color-muted)">찾은 공통점</span><span style="font-size:14px;line-height:1.6;text-wrap:pretty">{{{{ asp.insight }}}}</span></div>
                    </div>
                  </section>
                  <{SEC}>
                    {HEAD.format(t='품목마다 좋게 본 점과 불편한 점', q=Q.format(tip='줄을 누르면 실제 문장과 좋음, 불편함 건수를 막대로 봅니다.'))}
                    {_th(G_ASP, '품목', '좋게 본 점', '불편한 점', '좋게 본 비율', '')}
                    <sc-for list="{{{{ asp.items }}}}" as="it" hint-placeholder-count="3">
                      {ROWO.format(v='it', g=G_ASP)}
                        <span style="font-size:14px;font-weight:600">{{{{ it.item }}}}</span>
                        <span style="font-size:13px">{{{{ it.pos }}}}</span>
                        <span style="font-size:13px;color:var(--color-body)">{{{{ it.neg }}}}</span>
                        <span style="display:flex;align-items:center;gap:8px"><span data-count="{{{{ it.posNum }}}}" style="font-size:13px;font-variant-numeric:tabular-nums;width:24px;text-align:right;flex:none">{{{{ it.posNum }}}}</span>{BAR.format(h=6, r=3, w='it.posW', c='var(--color-ink)')}</span>
                      {ROWC.format(v='it')}
                      {OPEN.format(v='it')}
                          <span style="font-size:14px">"{{{{ it.quote }}}}"</span>
                          {PARTS.format(v='it')}
                        </div></sc-if>
                      </div>
                    </sc-for>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding:12px 20px 16px"><span style="{SUB}">이 특징을 가진 상품</span><sc-for list="{{{{ asp.products }}}}" as="p" hint-placeholder-count="3"><span data-anim="pop" data-anim-i="{{{{ $index }}}}" style="{PILL}">{{{{ p.n }}}} <span style="color:var(--color-muted)">{{{{ p.c }}}}</span></span></sc-for></div>
                  </section>
                </sc-if>

                <sc-if value="{{{{ sigVWear }}}}" hint-placeholder-val="{{{{ false }}}}">
                  <{SEC}>
                    {HEAD.format(t='입는 방식', q=Q.format(tip='코디를 추천한 글보다 본인이 실제로 입었다고 쓴 글이 많고, 그런 사람이 여럿일 때 입는 방식이 바뀌는 신호로 봅니다. 줄에 올리면 원문이 보입니다.'))}
                    {_th(G_WEAR, '방식', '6주', '실제로 입은 글 / 추천 글', '<span style="display:block;text-align:right">사람</span>')}
                    <sc-for list="{{{{ sigWear }}}}" as="w" hint-placeholder-count="3">{PLAIN.format(tip='{{ w.quote }}', g=G_WEAR)}<span style="font-size:14px;font-weight:600">{{{{ w.way }}}}</span><span style="font-family:var(--font-mono);font-size:12px">{{{{ w.trend }}}}</span><span style="display:flex;align-items:center;gap:8px">{BAR.format(h=8, r=4, w='w.wornW', c='var(--color-ink)')}<span style="font-family:var(--font-mono);font-size:12px;white-space:nowrap">{{{{ w.worn }}}} / {{{{ w.rec }}}}</span></span><span data-count="{{{{ w.authors }}}}" style="text-align:right;font-variant-numeric:tabular-nums">{{{{ w.authors }}}}</span></div></sc-for>
                    <div style="height:8px"></div>
                  </section>
                </sc-if>

                <sc-if value="{{{{ sigVNew }}}}" hint-placeholder-val="{{{{ false }}}}">
                  <{SEC}>
                    {HEAD.format(t='처음 보는 표현', q=Q.format(tip='태그 사전에 없는 말이 늘기 시작하면 처음 나온 문장 하나와 함께 남깁니다. 어느 태그와 이어질지는 후보입니다.'))}
                    {_th(G_NEW, '표현', '처음 본 날', '6주', '처음 본 문장', '연결 후보 태그')}
                    <sc-for list="{{{{ sigNew }}}}" as="n" hint-placeholder-count="3">{PLAIN.format(tip='{{ n.s }}', g=G_NEW)}<span style="font-size:14px;font-weight:600">{{{{ n.t }}}}</span><span style="font-family:var(--font-mono);font-size:12px">{{{{ n.first }}}}</span><span style="font-family:var(--font-mono);font-size:12px">{{{{ n.trend }}}}</span><span>{{{{ n.s }}}}</span><span><span style="{CHIP}">{{{{ n.link }}}}</span></span></div></sc-for>
                    <div style="height:8px"></div>
                  </section>
                </sc-if>

                <sc-if value="{{{{ sigVEval }}}}" hint-placeholder-val="{{{{ false }}}}">
                  <{SEC}>
                    {HEAD.format(t='검증: 판매 반응보다 먼저 잡았나', q=Q.format(tip='판매 반응은 쇼핑 클릭 지수로 정한 팔리기 시작한 날 30건입니다. 반년 안에 먼저 잡으면 미리 잡은 것으로 칩니다.'))}
                    {_th(G_EVAL, '소스', '30건 중 미리 잡음', '앞선 날수', '헛경보', '상태')}
                    <sc-for list="{{{{ sigEval }}}}" as="e" hint-placeholder-count="4">{PLAIN.format(tip='{{ e.status }}', g=G_EVAL)}<span style="font-size:14px;font-weight:600">{{{{ e.src }}}}</span><span style="font-variant-numeric:tabular-nums">{{{{ e.caught }}}}</span><span style="font-variant-numeric:tabular-nums">{{{{ e.lead }}}}</span><span style="font-variant-numeric:tabular-nums">{{{{ e.fa }}}}</span><span style="color:var(--color-muted)">{{{{ e.status }}}}</span></div></sc-for>
                    <div style="height:8px"></div>
                  </section>
                  <{SEC}>
                    {HEAD.format(t='연동: 쇼핑몰로 보내는 신호', q=Q.format(tip='신호가 생기면 쇼핑몰이 지정한 주소로 아래 모양의 데이터를 보냅니다(웹훅). 쇼핑몰은 태그 ID 로 자기 상품을 찾아 배치나 발주 검토에 씁니다.'))}
                    <div style="margin:0 20px 20px;padding:14px 16px;background:var(--color-canvas);border-radius:8px;white-space:pre-wrap;font-family:var(--font-mono);font-size:12px;line-height:1.6">{{{{ sigHook }}}}</div>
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
        "      ...(() => { const V = [['sum', '요약'], ['list', '신호'], ['asp', '특징과 감성'], ['wear', '입는 방식'], ['new', '처음 보는 표현'], ['eval', '검증과 연동']], v = s.sigView || 'sum'; "
        "return { sigJr: { items: V.map(x => x[1]), value: (V.find(x => x[0] === v) || V[0])[1], change: lab => { const k = (V.find(x => x[1] === lab) || V[0])[0]; this.setState({ sigView: k }); } }, "
        "sigVSum: v === 'sum', sigVList: v === 'list', sigVAsp: v === 'asp', sigVWear: v === 'wear', sigVNew: v === 'new', sigVEval: v === 'eval' }; })(),\n"
        "      sigRows: SIG.signals.map(x => { const bs = x.series.blog, mx = Math.max(1, ...bs), mn = Math.min(...bs), n = Math.max(1, bs.length - 1); "
        "const spark = bs.map((v, i) => (i ? 'L' : 'M') + (i * 120 / n).toFixed(1) + ' ' + (26 - (v - mn) / Math.max(1, mx - mn) * 24).toFixed(1)).join(' '); "
        "const r = x.reaction, T = Math.max(1, r.like + r.worn + r.dislike), pc = v => Math.round(v / T * 100), exp = s.sigOpen === x.name; "
        "return { ...x, spark, sparkTxt: bs[0] + ' → ' + bs[bs.length - 1], likeNum: pc(r.like), likeW: pc(r.like) + '%', "
        "parts: [['호평', r.like, '좋다, 예쁘다처럼 좋게 쓴 글'], ['착용', r.worn, '샀다, 입었다처럼 실제로 입은 글'], ['불만', r.dislike, '춥다, 불편하다처럼 불만을 쓴 글']].map(([label, v, desc]) => ({ label, desc, v: pc(v) + '%', w: pc(v) + '%' })), "
        "exp, caret: exp ? '▴' : '▾', bg: exp ? 'var(--color-canvas-soft)' : 'transparent', toggle: () => this.setState({ sigOpen: exp ? null : x.name }), "
        f"stages: {stages}.map((t, j) => ({{ t, bg: j < x.stage ? 'var(--color-surface-strong)' : j === x.stage ? INK : 'transparent', fg: j === x.stage ? 'var(--color-canvas)' : j < x.stage ? INK : MUTED }})) }}; }}),\n"
        "      ...(() => { const A = SIG.aspects || [], f = s.sigAsp || (A[0] || {}).feature, a = A.find(x => x.feature === f) || A[0] || { items: [], products: [] }; "
        "const pp = Math.round(a.pos / Math.max(1, a.pos + a.neg) * 100); "
        "return { aspJr: { items: A.map(x => x.feature), value: a.feature, change: lab => this.setState({ sigAsp: lab, aspOpen: null }) }, "
        "asp: { ...a, posNum: pp, posDash: pp + ' 100', items: a.items.map(it => { const t = Math.max(1, it.posN + it.negN), q = Math.round(it.posN / t * 100), exp = s.aspOpen === it.item; "
        "return { ...it, posNum: q, posW: q + '%', exp, caret: exp ? '▴' : '▾', bg: exp ? 'var(--color-canvas-soft)' : 'transparent', toggle: () => this.setState({ aspOpen: exp ? null : it.item }), "
        "parts: [{ label: '좋음', desc: it.pos, v: it.posN, w: q + '%' }, { label: '불편', desc: it.neg, v: it.negN, w: (100 - q) + '%' }] }; }) } }; })(),\n"
        "      sigWear: (SIG.wear || []).map(w => ({ ...w, wornW: Math.round(w.worn / Math.max(1, w.worn + w.rec) * 100) + '%' })),\n"
        "      sigHook: JSON.stringify({ type: 'trend_signal', detected_at: SIG.signals[0].first, label: SIG.signals[0].name, tags: SIG.signals[0].tags, "
        "change_7d: SIG.signals[0].change, reaction: SIG.signals[0].reaction, evidence: SIG.signals[0].quotes.map(q => q.src) }, null, 2),\n      "
    )


ACT_TEMPLATE = f"""
              <sc-if value="{{{{ pn.isActions }}}}" hint-placeholder-val="{{{{ false }}}}">
                <div style="display:flex;flex-direction:column;gap:6px"><span style="display:flex;align-items:center;gap:8px"><span style="font-size:26px;font-weight:400;letter-spacing:-0.325px">이번 주 할 일</span>{Q.format(tip='이번 주 신호를 셀러의 상품과 재고에 맞춰 다음 행동을 고릅니다. 리오더와 소싱은 되돌리기 어려워 여러 주 이어진 신호에만 제안합니다.')}</span><span style="{SUB}">셀러 상품, 재고, 판매는 가상 데이터</span></div>
                <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:12px">
                  <sc-for list="{{{{ actTiles }}}}" as="t" hint-placeholder-count="4"><div data-anim="rise" data-anim-i="{{{{ $index }}}}" style="{CARD};padding:14px 16px;display:flex;flex-direction:column;gap:4px"><span style="font-size:12px;color:var(--color-body)">{{{{ t.label }}}}</span><span style="display:flex;align-items:baseline;gap:3px"><span data-count="{{{{ t.n }}}}" style="font-size:24px;font-variant-numeric:tabular-nums">{{{{ t.n }}}}</span><span style="font-size:13px;color:var(--color-muted)">개</span></span></div></sc-for>
                </div>
                <{SEC}>
                  {HEAD.format(t='상품별 다음 행동', q=Q.format(tip='줄을 누르면 근거 수치와 이번 주 오른 같은 유형 상품이 펼쳐집니다.'))}
                  {_th(G_ACT, '유형', '행동', '신호', '이유', '')}
                  <sc-for list="{{{{ actRows }}}}" as="a" hint-placeholder-count="6">
                    {ROWO.format(v='a', g=G_ACT)}
                      <span style="font-size:14px;font-weight:600">{{{{ a.type }}}}</span>
                      <span style="display:flex;align-items:center;gap:6px;min-width:0"><span style="{CHIP};background:var(--color-ink);color:var(--color-canvas);white-space:nowrap">{{{{ a.action }}}}</span><span style="font-size:12px;font-weight:600;white-space:nowrap">{{{{ a.qtyText }}}}</span></span>
                      <span style="font-size:13px;color:var(--color-body)">{{{{ a.signal }}}}</span>
                      <span style="font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--color-body)">{{{{ a.reason }}}}</span>
                    {ROWC.format(v='a')}
                    {OPEN.format(v='a')}
                        <span style="font-size:14px;line-height:1.7;text-wrap:pretty">{{{{ a.reason }}}}</span>
                        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:12px"><sc-for list="{{{{ a.kv }}}}" as="k" hint-placeholder-count="5"><div style="display:flex;flex-direction:column;gap:2px"><span style="{SUB}">{{{{ k.k }}}}</span><span style="font-size:15px;font-variant-numeric:tabular-nums">{{{{ k.v }}}}</span><span style="font-size:11px;color:var(--color-muted)">{{{{ k.s }}}}</span></div></sc-for></div>
                        <sc-if value="{{{{ a.hasRefs }}}}" hint-placeholder-val="{{{{ false }}}}"><div style="display:flex;flex-direction:column;gap:4px;padding-top:8px;border-top:1px solid var(--color-hairline-soft)"><sc-for list="{{{{ a.refs }}}}" as="r" hint-placeholder-count="3"><div style="display:grid;grid-template-columns:48px 56px 120px minmax(0,1fr);gap:12px;font-size:13px"><span style="color:var(--color-muted)">{{{{ r.rank }}}}</span><span style="font-weight:600">{{{{ r.move }}}}</span><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{{{{ r.brand }}}}</span><span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{{{{ r.name }}}}</span></div></sc-for></div></sc-if>
                      </div></sc-if>
                    </div>
                  </sc-for>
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
]


def add_signals_tab(src: str, live: bool = False) -> tuple[str, int]:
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
                      "label: x.name, sub: x.change + ', ' + x.first + ' 부터', go: () => { this.setState({ sigView: 'list', sigOpen: x.name }); this.openTab('signals'); } })),\n"
                      "      actions: ACT.map(x => ({ tag: x.action, tagBg: INK, tagFg: 'var(--color-canvas)', "
                      "label: x.type, sub: '신호: ' + x.signal, go: () => { this.setState({ actOpen: x.type }); this.openTab('actions'); } })),\n")
    anchor = "      ledgerTiles: ["
    if src.count(anchor) != 1:
        raise SystemExit("흐름 메뉴 패치: ledgerTiles 기준점을 못 찾았다")
    act_ret = ("actTiles: (() => { const c = {}; ACT.forEach(x => { c[x.action] = (c[x.action] || 0) + 1; }); "
               "return Object.entries(c).map(([label, n]) => ({ label, n })); })(),\n"
               "      actRows: ACT.map(x => { const exp = s.actOpen === x.type; return { ...x, exp, caret: exp ? '▴' : '▾', bg: exp ? 'var(--color-canvas-soft)' : 'transparent', toggle: () => this.setState({ actOpen: exp ? null : x.type }) }; }),\n      ")
    from patch_onboard import RET as ONB_RET, add_onboarding
    live_ret = """receiveIssues: rows => {
        if (JSON.stringify(this.state.monitorRows || []) !== JSON.stringify(rows)) this.setState({monitorRows:rows});
      },
      receiveAnalyses: rows => { if (JSON.stringify(this.state.monitorAnalyses || []) !== JSON.stringify(rows)) this.setState({monitorAnalyses:rows}); },
      monitorGoAnalysis: () => { this.setState({act:'ledger'}); this.openTab('ledger'); },
      monitorGoProducts: () => { this.setState({act:'actions'}); this.openTab('actions'); },
      monitorGoExplore: () => { this.setState({act:'signals'}); this.openTab('signals'); },
      monitorGoCatalog: () => { this.setState({act:'trend'}); this.openTab('catalog'); },
      monitorGoHistory: () => { this.setState({act:'ledger'}); this.openTab('ledger'); },
      monitorShowList: !s.side,
      monitorRankToolbar: panes.some(p => !p.isSignals && !p.isActions && !p.isLedger && !p.isCatalog) ? 'block' : 'none', """ if live else ""
    src = src.replace(anchor, "      " + live_ret + _ret() + act_ret + ONB_RET + "ledgerTiles: [")
    anchor = '              <sc-if value="{{ pn.isLedger }}" hint-placeholder-val="{{ false }}">'
    if src.count(anchor) != 1:
        raise SystemExit("흐름 메뉴 패치: 검증 기록 화면 기준점을 못 찾았다")
    template = TEMPLATE
    if live:
        src = src.replace("id: 'sig', kind: 'signals'", "id: 'signals:', kind: 'signals'")
        src = src.replace("active: 'sig'", "active: 'signals:'")
        template = '''
              <sc-if value="{{ pn.isSignals }}" hint-placeholder-val="{{ true }}">
                <x-import component="MonitorAddon" from="./MonitorAddon.jsx" mode="signals"
                    on-list="{{ receiveIssues }}" on-analysis="{{ monitorGoAnalysis }}" on-catalog="{{ monitorGoCatalog }}"
                    show-list="{{ monitorShowList }}"
                    hint-size="100%,660px"></x-import>
              </sc-if>'''
        src = src.replace("[['sum', '요약'], ['list', '신호']", "[['list', '신호']",1)
        src = src.replace("v = s.sigView || 'sum'", "v = s.sigView && s.sigView !== 'sum' ? s.sigView : 'list'",1)
        start = src.index('      signals: SIG.signals.map(')
        end = src.index('      actions: ACT.map(',start)
        src = src[:start] + """      signals: (s.monitorRows || []).map(x => ({tag:({person:'인물',item:'품목',brand:'브랜드',product:'상품'})[x.kind]||'특징',
        tagBg:'var(--color-surface-strong)',tagFg:'var(--color-body)',label:x.label,sub:(x.searchWatch?'검색 관찰 · ':x.rankable?'상승 후보 · ':'')+x.now+'건',
        go:()=>{ this.openTab('signals'); window.dispatchEvent(new CustomEvent('monitor-select',{detail:x.id})); } })),
""" + src[end:]
        src = src.replace("signals: '이번 주 신호'", "signals: '선택 기간 이슈'")
    src = src.replace(anchor, template.rstrip("\n") + "\n" + ACT_TEMPLATE.rstrip("\n") + "\n\n" + anchor)
    if live:
        src = src.replace("isSettings: k === 'settings',", "isCatalog: k === 'catalog', isSettings: k === 'settings',",1)
        src = src.replace("{ signals: '초기 신호',", "{ catalog: '온톨로지 상품 지도', signals: '초기 신호',",1)
        catalog_anchor = '<sc-if value="{{ pn.isOv }}" hint-placeholder-val="{{ true }}">'
        if src.count(catalog_anchor)!=1: raise SystemExit('상품 지도 진입 기준점을 찾지 못했습니다')
        src = src.replace(catalog_anchor, '''<sc-if value="{{ pn.isCatalog }}" hint-placeholder-val="{{ false }}">
                <x-import component="MonitorAddon" from="./MonitorAddon.jsx" mode="catalog"
                    on-explore="{{ monitorGoExplore }}" hint-size="100%,900px"></x-import>
              </sc-if>
              ''' + catalog_anchor + '''
                <x-import component="MonitorAddon" from="./MonitorAddon.jsx" mode="catalog-entry"
                    on-catalog="{{ monitorGoCatalog }}" hint-size="100%,60px"></x-import>''',1)
        # Keep the original action table and rank ledger; add separate issue panels.
        action_anchor = '<sc-if value="{{ pn.isActions }}" hint-placeholder-val="{{ false }}">'
        src = src.replace(action_anchor, action_anchor + '''
                <x-import component="MonitorAddon" from="./MonitorAddon.jsx" mode="actions" on-analyses="{{ receiveAnalyses }}"
                    on-explore="{{ monitorGoExplore }}" on-history="{{ monitorGoHistory }}" on-analysis="{{ monitorGoAnalysis }}"
                    hint-size="100%,420px"></x-import>''', 1)
        src = src.replace(anchor, anchor + '''
                <x-import component="MonitorAddon" from="./MonitorAddon.jsx" mode="history" show-list="{{ monitorShowList }}" on-analyses="{{ receiveAnalyses }}"
                    on-analysis="{{ monitorGoAnalysis }}" on-products="{{ monitorGoProducts }}"
                    on-explore="{{ monitorGoExplore }}" hint-size="100%,680px"></x-import>''', 1)
        method = '''  openMonitorProduct = product => {
    window.dispatchEvent(new CustomEvent('monitor-product',{detail:{name:product.name,brand:product.brand||''}}));
    if (!product.brand) { this.setState({act:'ledger'}); this.openTab('ledger'); }
  };
'''
        src = src.replace('  async runDeep(p, det) {', method + '  async runDeep(p, det) {\n    return this.openMonitorProduct(p);', 1)
        src = src.replace('  async runTypeDeep(t) {', '  async runTypeDeep(t) {\n    return this.openMonitorProduct(t);', 1)
        src = src.replace('  async runBench(t) {', '  async runBench(t) {\n    return this.openMonitorProduct(t);', 1)
        src = src.replace('상품 심층 검증', '브랜드와 속성 분석')
        src = src.replace('이 상품의 순위, 검색, 필터 점검, 같은 속성 상품을 모델에 넘겨 진짜 신호인지 판단합니다. 연결 전 데이터는 추측하지 않고 부족한 데이터로 적습니다.',
                          '상품에서 확인된 브랜드나 속성을 고른 뒤 4번 검증 기록에서 해당 이슈를 분석합니다.')
        src = src.replace('심층 검증 시작: 모델이 이 상품을 단계별로 검증하고 리포트를 씁니다', '브랜드나 속성을 선택해 4번 검증 기록에서 분석')
        src = src.replace('<sc-if value="{{ pn.deep.showTimeline }}"', '''<x-import component="MonitorAddon" from="./MonitorAddon.jsx" mode="product"
                    product-name="{{ pn.p.name }}" on-analysis="{{ monitorGoAnalysis }}"
                    on-explore="{{ monitorGoExplore }}" hint-size="100%,0px"></x-import>
                  <sc-if value="{{ pn.deep.showTimeline }}"''', 1)
        # The commerce calendar belongs to commerce panes, including split view.
        src = src.replace('<div style="position:relative;flex:none">', '<div style="position:relative;flex:none;display:{{ monitorRankToolbar }}">', 1)
        src = src.replace("range: { from: '2026-10-25', to: '2026-11-01' }", "range: { from: WEEK.baseISO, to: WEEK.holdISO }")
        src = src.replace("calMonth: '2026-10'", "calMonth: WEEK.holdISO.slice(0,7)")
        src = src.replace("const LIVE = { from: '2026-10-25', to: '2026-11-01' }, DATA = new Set(['2026-10-05', '2026-10-12', '2026-10-19', '2026-10-25', '2026-10-26', '2026-11-01', '2026-11-02']), MAX = '2026-11-02';", "const LIVE = { from: WEEK.baseISO, to: WEEK.holdISO }, DATA = new Set([WEEK.baseISO,WEEK.detectISO,WEEK.holdISO]), MAX = WEEK.holdISO;")
    if live:
        src = src.replace("ledger: '사람 피드백'", "ledger: '분석 목록'")
        src = src.replace('심층 검증 결과와 판정 피드백 기록', '저장된 이슈 분석과 근거별 검토 경로')
        src = src.replace("'아직 피드백이 없습니다'", "'아직 저장된 분석이 없습니다'")
        old = "ledger: fbRows.map(r => ({ tag: r.fb, tagBg: r.fb === '맞음' ? OK : BAD, tagFg: '#ffffff', label: r.name, sub: '모델 ' + r.verdict, go: r.open }))"
        new = """ledger: (s.monitorAnalyses || []).map(r => ({tag:({CONFIRM:'확정',HOLD:'보류',REJECT:'기각'})[r.verdict]||({running:'분석 중',prepared:'대기',failed:'실패',cancelled:'취소'})[r.status]||'기록',tagBg:'var(--color-surface-strong)',tagFg:INK,label:r.label,sub:(r.start||'')+' ~ '+(r.end||''),go:()=>{if(r.id==='history-error')return;this.openTab('ledger');window.dispatchEvent(new CustomEvent('monitor-open-run',{detail:r}));}}))"""
        if old not in src: raise SystemExit('분석 목록 패치 기준점을 찾지 못했습니다')
        src = src.replace(old,new)
        # Keep the real rank ledger as a folded reference, remove feedback UI.
        start=src.index(anchor)+len(anchor)
        end=src.index('<sc-if value="{{ pn.isWeekly }}"',start)
        block=src[start:end]
        addon_end=block.index('</x-import>')+len('</x-import>')
        rank_start=block.index('<div',block.index('<x-import component="Stepper"'))
        rank_end=block.index('</div><div style="display:flex;flex-direction:column;border:1px solid var(--color-hairline-soft)',rank_start)+len('</div>')
        src=src[:start]+block[:addon_end]+'<details style="margin-top:24px"><summary style="cursor:pointer;font-size:12px;color:var(--color-muted);padding:12px 0">상품 순위 검증 기록</summary>'+block[rank_start:rank_end]+'</details></sc-if>\n'+src[end:]
        # Existing action table remains available below the selected analysis result.
        start=src.index(action_anchor)+len(action_anchor)
        end=src.index(anchor,start)
        block=src[start:end]
        addon_end=block.index('</x-import>')+len('</x-import>')
        close=block.rfind('</sc-if>')
        src=src[:start]+block[:addon_end]+'<details style="margin-top:24px"><summary style="cursor:pointer;font-size:12px;color:var(--color-muted);padding:12px 0">기존 상품별 할 일</summary>'+block[addon_end:close]+'</details>'+block[close:]+src[end:]
    src = add_onboarding(src,auto_open=not live)
    return src, n + 4
