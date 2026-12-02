"""소프트콘 포스터 시안 5개를 자기주도프로젝트 템플릿 위에 만든다.

템플릿의 배경, 소제목 그룹(아이콘 포함), 팀 정보 칸은 그대로 쓰고, 소제목은 위아래로만 옮긴다.
글꼴은 템플릿과 같은 G마켓 산스 TTF 만 쓴다.
"""
import copy, sys
from pathlib import Path
from pptx import Presentation
from pptx.util import Cm, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

HERE = Path(__file__).parent
TPL = Path(sys.argv[1])
OUT = HERE / "out"; OUT.mkdir(exist_ok=True)
IMG = HERE / "img"; DG = HERE / "dg"

INK = RGBColor(0x2A, 0x1B, 0x2E); BODY = RGBColor(0x4D, 0x43, 0x52); MUTED = RGBColor(0x7A, 0x6F, 0x7E)
PURPLE = RGBColor(0x93, 0x38, 0x95); DEEP = RGBColor(0x67, 0x14, 0x66); WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FB, FM, FL = "G마켓 산스 TTF Bold", "G마켓 산스 TTF Medium", "G마켓 산스 TTF Light"

LX, RX, CW = 7.0, 44.0, 33.0      # 왼쪽, 오른쪽 칸 x 와 너비 (cm)
TOP, LBOT, RBOT = 19.6, 110.5, 99.6
HEAD_H, GAP = 2.8, 0.9

TITLE = "트렌드 신호 포착 및 검증 시스템"
SUBTITLE = "무신사 산업체 연계  |  쇼핑몰 판매가 오르기 전에, 바깥에서 먼저 뜨는 옷을 찾는다"

# ── 칸별 문장 (보고서 문체, 가운뎃점 없음) ─────────────────────────────
MOTIVE = [
    ("b", "문제 인식"),
    ("t", "쇼핑몰은 판매 순위가 오른 뒤에야 유행을 안다. 그때는 이미 늦어 재고, 기획전, 마케팅이 수요를 따라가지 못한다."),
    ("t", "유행은 판매보다 먼저 유튜브, 블로그, 커뮤니티에서 말로 시작된다. 이 말을 먼저 잡으면 쇼핑몰은 몇 주 앞서 준비할 수 있다."),
    ("b", "목적"),
    ("t", "바깥에서 먼저 뜨는 신호를 판매 상승 전에 포착하고, 그 신호가 가리키는 상품을 찾아 쇼핑몰에 바로 전달한다."),
    ("d", "이미 팔던 상품이 다시 주목받는 경우"),
    ("d", "새로운 디자인이나 별명이 처음 등장하는 경우"),
    ("b", "어떻게 증명하나"),
    ("t", "신호를 잡은 날과 실제로 팔리기 시작한 날을 비교해 며칠 먼저 알렸는지 재고, 헛경보와 놓친 비율을 함께 잰다."),
]
MOTIVE_SHORT = [
    ("t", "쇼핑몰은 판매 순위가 오른 뒤에야 유행을 안다. 유행은 판매보다 먼저 유튜브, 블로그, 커뮤니티에서 말로 시작된다."),
    ("t", "이 시스템은 바깥 신호를 판매 상승 전에 포착하고, 같은 특징의 상품을 찾아 쇼핑몰이 미리 준비하게 한다. 효과는 신호를 잡은 날과 실제로 팔리기 시작한 날의 차이로 증명한다."),
]
TECH = [
    ("d", "의류 태그 사전: 옷을 품목, 핏, 소재, 색 같은 태그로 나눠 게시물과 상품을 같은 말로 잇는다 (품목 26개, 속성값 286개)"),
    ("d", "외부 신호 수집: 유튜브 Data API, 네이버 블로그 검색 API. 원문은 남기지 않고 낱말 빈도와 글 지문만 저장한다"),
    ("d", "팔리기 시작한 날 (규칙 C): 4주 평균이 작년 같은 시기의 2배 이상으로 4주 넘게 이어진 첫 주. 한 주짜리 급등과 이상 주는 뺀다"),
    ("d", "한국어 감성 분석: 같은 특징이라도 좋게 쓴 글과 불편하다고 쓴 글을 나눈다"),
    ("d", "지속 판정 AI (Claude): 쇼핑몰 순위 상승이 일주일 뒤에도 버틸지 판정한다. 미래 정보는 세 겹으로 막는다"),
]
SCREENS = {
    "sum": ("초기 신호 요약", "가장 빨리 늘어난 신호, 신호별 증가율, 반응 비율, 소스별 언급을 한 화면에 모았다."),
    "list": ("신호 목록", "줄을 누르면 호평, 착용, 불만 비율과 근거 원문, 함께 볼 상품, 지금 몇 단계인지 펼쳐진다. 따로 쓴 사람과 재공유를 나눠 센다."),
    "asp": ("특징과 감성", "'얇다' 같은 특징을 패딩, 조끼, 코트에서 각각 좋게 본 점과 불편한 점으로 나눈다. 상품명으로는 놓칠 공통점을 찾는다."),
    "wear": ("입는 방식", "코디를 추천한 글과 실제로 입었다고 쓴 글을 나눠, 입는 방식이 바뀌는지 본다."),
    "act": ("이번 주 할 일", "신호를 셀러의 상품과 재고에 맞춰 리오더, 노출 확대, 소싱 검토 같은 다음 행동을 고른다."),
    "ov": ("유형과 상품 (기존 시스템)", "쇼핑몰 순위에서 오른 유형과 점수 추이로 바깥 신호가 판매로 이어졌는지 확인한다."),
    "ledger": ("검증 기록 (기존 시스템)", "지난주에 오른 상품이 일주일 뒤에도 남았는지 쌓아 판정을 채점한다."),
    "onb2": ("시작 안내", "처음 온 사람은 이번 주 실제 신호 하나를 따라가며 쓰는 법을 익힌다."),
}
RESULT_TXT = [
    ("t", "검색 신호는 30건 중 3건을 미리 잡았고 앞선 날수 중간값은 42일이었다. 다만 헛경보가 89%로, 검색은 대체로 판매와 함께 움직였다. 그래서 더 이른 소셜 신호(유튜브, 블로그, 커뮤니티)를 앞단에 붙였다."),
    ("t", "기존 지속 판정은 정답을 가린 139건 중 95건에 답해 77.9%를 맞혔다. 모두 '내려간다'로 찍는 기저율 66.3%보다 11.6%p 높다."),
]
USE = [
    ("d", "신호가 잡히면 태그 ID와 함께 쇼핑몰로 바로 보낸다(웹훅). 쇼핑몰은 내부 구조를 바꾸지 않고 자기 상품을 태그로 찾는다."),
    ("d", "MD는 판매 순위보다 몇 주 먼저 후보를 보고 메인 배치, 미리 발주, 마케팅을 준비한다."),
    ("d", "다음 단계: 커뮤니티 수집과 실제 판매 자료로 선행일수를 다시 잰다."),
]
NOTE = "화면의 신호 수치는 예시 데이터다. 검증 수치는 실제 결과다."


def text_h(paras, size, width=CW):
    """대략의 높이(cm). 렌더 결과와 맞춰 본 값(한 글자 폭 = 글자 크기, 줄 높이 1.62배)."""
    per = max(1, int(width / (size * 0.0353)))
    h = 0
    for kind, s in paras:
        sz = size * (1.1 if kind == "b" else 1)
        n = len(s) + (3 if kind == "d" else 0)
        h += (-(-n // per)) * sz * 0.0353 * 1.62 + (10 if kind == "b" else 8) * 0.0353
    return h


def add_text(slide, x, y, w, paras, size=25, color=BODY):
    tb = slide.shapes.add_textbox(Cm(x), Cm(y), Cm(w), Cm(text_h(paras, size, w)))
    tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = Cm(0.1); tf.margin_top = tf.margin_bottom = Cm(0)
    first = True
    for kind, s in paras:
        p = tf.paragraphs[0] if first else tf.add_paragraph(); first = False
        p.line_spacing = 1.35
        p.space_after = Pt(8 if kind != "b" else 4)
        if kind == "b": p.space_before = Pt(6)
        r = p.add_run(); r.text = ("•  " + s) if kind == "d" else s
        r.font.size = Pt(size * (1.1 if kind == "b" else 1))
        r.font.name = FB if kind == "b" else FM
        r.font.color.rgb = PURPLE if kind == "b" else color
        _ea(r, FB if kind == "b" else FM)
    return text_h(paras, size, w)


def _ea(run, face):
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:latin", "a:ea", "a:cs"):
        el = rPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}" + tag.split(":")[1])
        if el is None:
            el = rPr.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}" + tag.split(":")[1], {})
            rPr.append(el)
        el.set("typeface", face)


def add_img(slide, path, x, y, w=None, h=None):
    from PIL import Image
    im = Image.open(path); ar = im.height / im.width
    if w is None: w = h / ar
    if h is None: h = w * ar
    slide.shapes.add_picture(str(path), Cm(x), Cm(y), Cm(w), Cm(h))
    return h


def caption(slide, x, y, w, key, num=None, size=21):
    t, s = SCREENS[key]
    head = (f"{num}  " if num else "") + t
    return add_text(slide, x, y, w, [("b", head), ("t", s)], size=size)


# ── 시안 정의: 칸마다 블록 목록 ─────────────────────────────────────────
# 블록: ("text", paras, size) / ("img", path, width) / ("shot", key, num, layout)
#       layout "full" 그림 위 설명 아래, "side" 그림 왼쪽 설명 오른쪽
V = {}
V["A_흐름"] = dict(desc="개요 흐름 그대로. 문제 인식 그림 → 5단계 흐름 → 화면 3개 → 구조 → 결과 → 연동",
    left=[("motive", [("img", DG / "problem.png", CW), ("text", MOTIVE, 24)]),
          ("dev", [("img", DG / "flow.png", CW), ("shot", "sum", "1", "full"), ("shot", "asp", "2", "side"), ("shot", "act", "5", "side"), ("text", [("t", NOTE)], 18)])],
    right=[("tech", [("img", DG / "arch.png", CW), ("text", TECH[:3], 22)]),
           ("result", [("img", DG / "result.png", CW)]),
           ("use", [("img", DG / "hook.png", CW), ("text", USE[:2], 22)])])
V["B_화면"] = dict(desc="실제 화면을 크게. 왼쪽 개발 내용에 화면 4개를 번호와 함께 세로로",
    left=[("motive", [("text", MOTIVE_SHORT, 25), ("img", DG / "problem.png", CW)]),
          ("dev", [("shot", "list", "1", "full"), ("shot", "asp", "2", "full"), ("shot", "wear", "3", "full"), ("text", [("t", NOTE)], 18)])],
    right=[("tech", [("img", DG / "flow.png", CW), ("img", DG / "arch.png", CW)]),
           ("result", [("shot", "act", "5", "full"), ("img", DG / "result.png", CW)]),
           ("use", [("text", USE, 23)])])
V["C_구조"] = dict(desc="시스템 구조를 앞세움. 주요 기술 칸을 길게 쓰고 기술 설명을 자세히",
    left=[("motive", [("text", MOTIVE, 25)]),
          ("dev", [("img", DG / "flow.png", CW), ("shot", "sum", None, "side"), ("shot", "list", "1", "side"), ("shot", "asp", "2", "side"), ("shot", "ov", "3", "side"), ("shot", "act", "5", "side"), ("text", [("t", NOTE)], 18)])],
    right=[("tech", [("img", DG / "arch.png", CW), ("text", TECH, 23)]),
           ("result", [("img", DG / "result.png", CW)]),
           ("use", [("img", DG / "hook.png", CW)])])
V["D_사례"] = dict(desc="한 신호를 끝까지 따라감. '목을 감싸는 디자인'이 신호 → 감성 → 할 일로 이어지는 이야기",
    left=[("motive", [("img", DG / "problem.png", CW), ("text", MOTIVE_SHORT, 24)]),
          ("dev", [("text", [("b", "'목을 감싸는 디자인'을 따라가 보면"), ("t", "블로그와 유튜브에서 언급이 5주 만에 16건에서 69건으로 늘었다. 따로 쓴 사람이 168명이라 같은 글의 재공유가 아니다.")], 23),
                   ("shot", "onb2", "1", "side"), ("shot", "list", "2", "full"), ("shot", "asp", "3", "full"), ("text", [("t", NOTE)], 18)])],
    right=[("tech", [("img", DG / "flow.png", CW), ("text", TECH, 21)]),
           ("result", [("img", DG / "result.png", CW), ("shot", "act", "4", "full")]),
           ("use", [("img", DG / "hook.png", CW)])])
V["E_검증"] = dict(desc="'초기임을 어떻게 증명하나'를 앞세움. 결과 및 분석을 크게, 검증 기록 화면과 함께",
    left=[("motive", [("img", DG / "problem.png", CW), ("text", MOTIVE, 23)]),
          ("dev", [("img", DG / "flow.png", CW), ("shot", "sum", "1", "full"), ("shot", "act", "5", "side"), ("text", [("t", NOTE)], 18)])],
    right=[("tech", [("text", TECH, 22)]),
           ("result", [("img", DG / "result.png", CW), ("text", RESULT_TXT, 22), ("shot", "ledger", "4", "full")]),
           ("use", [("text", USE, 22)])])

HEAD_NAMES = {"motive": "개발동기 및 목적", "dev": "개발내용", "tech": "주요기술", "result": "결과 및 분석", "use": "활용방안 및 기대효과"}


def _ar(path):
    from PIL import Image
    im = Image.open(path); return im.height / im.width


def block_h(b, sc=1.0):
    if b[0] == "text": return text_h(b[1], b[2])
    if b[0] == "img": return b[2] * sc * _ar(b[1])
    ar = _ar(IMG / f"{b[1]}.png"); t, s = SCREENS[b[1]]
    if b[3] == "full": return CW * sc * ar + 0.4 + text_h([("b", t), ("t", s)], 21)
    iw = CW * 0.56 * sc; return max(iw * ar, text_h([("b", t), ("t", s)], 21, CW - iw - 0.8))


def draw_block(slide, b, x, y, sc=1.0):
    if b[0] == "text": return add_text(slide, x, y, CW, b[1], b[2])
    if b[0] == "img":
        w = b[2] * sc; return add_img(slide, b[1], x + (CW - w) / 2, y, w=w)
    key, num, lay = b[1], b[2], b[3]
    if lay == "full":
        w = CW * sc; h = add_img(slide, IMG / f"{key}.png", x + (CW - w) / 2, y, w=w)
        caption(slide, x, y + h + 0.4, CW, key, num)
        return block_h(b, sc)
    iw = CW * 0.56 * sc
    add_img(slide, IMG / f"{key}.png", x, y, w=iw)
    caption(slide, x + iw + 0.8, y, CW - iw - 0.8, key, num)
    return block_h(b, sc)


def col_h(sections, sc):
    return sum(HEAD_H + GAP + sum(block_h(b, sc) + GAP for b in bl) + 0.6 for _, bl in sections)


def build(name, spec):
    prs = Presentation(TPL); sl = prs.slides[0]
    sh = {s.name: s for s in sl.shapes}
    # 기본 '내용 입력' 상자 지우기
    for s in list(sl.shapes):
        if s.has_text_frame and s.text_frame.text.strip() == "내용 입력하는 부분 입니다.":
            s._element.getparent().remove(s._element)
    # 제목, 팀 정보
    def set_text(shape, txt):
        tf = shape.text_frame; r0 = tf.paragraphs[0].runs[0]
        for p in tf.paragraphs[1:]: p._p.getparent().remove(p._p)
        for r in tf.paragraphs[0].runs[1:]: r._r.getparent().remove(r._r)
        r0.text = txt
    for s in sl.shapes:
        if not s.has_text_frame: continue
        t = s.text_frame.text.strip()
        if t == "제목을 입력해주세요.":
            set_text(s, TITLE); s.text_frame.word_wrap = False; s.width = Cm(62)
            for r in s.text_frame.paragraphs[0].runs: r.font.size = Pt(96)
        elif t == "팀명입력": set_text(s, " ")
        elif t == "팀원입력": set_text(s, "김도은, 이응도"); s.text_frame.word_wrap = False; s.width = Cm(13)
        elif t == "교수명": set_text(s, "윤대균 교수"); s.text_frame.word_wrap = False; s.width = Cm(13)
        elif t == "멘토입력": set_text(s, "차정현 실장 (무신사)"); s.text_frame.word_wrap = False; s.width = Cm(13)
        elif t.startswith("https://"): set_text(s, "https://trend-monitor.pages.dev")
    # 부제
    tb = sl.shapes.add_textbox(Cm(6.6), Cm(15.6), Cm(60), Cm(1.5)); p = tb.text_frame.paragraphs[0]
    r = p.add_run(); r.text = SUBTITLE; r.font.size = Pt(30); r.font.color.rgb = WHITE; r.font.name = FM; _ea(r, FM)
    # 소제목 그룹 찾기
    groups = {}
    for s in sl.shapes:
        if s.shape_type == 6:
            txt = " ".join(x.text_frame.text for x in s.shapes if x.has_text_frame).strip()
            groups[txt] = s
    key_of = {v: k for k, v in HEAD_NAMES.items()}
    G = {key_of[t]: g for t, g in groups.items() if t in key_of}
    url_g = groups.get("오픈소스 URL")
    # QR 상자를 QR 그림으로
    for s in list(sl.shapes):
        if s.has_text_frame and "QR코드" in s.text_frame.text:
            x, y, w, h = s.left, s.top, s.width, s.height
            s._element.getparent().remove(s._element)
            sl.shapes.add_picture(str(IMG / "qr.png"), x, y, w, h)
    if url_g is not None:
        for x in url_g.shapes:
            if x.has_text_frame and x.text_frame.text.strip() == "오픈소스 URL":
                x.text_frame.paragraphs[0].runs[0].text = "서비스 바로가기"; x.text_frame.word_wrap = False; x.width = Cm(16)
                for r in x.text_frame.paragraphs[0].runs[1:]: r._r.getparent().remove(r._r)
    report = []
    for side, x0, bottom in (("left", LX, LBOT), ("right", RX, RBOT)):
        secs = spec[side]; room = bottom - TOP
        sc = 1.0
        while col_h(secs, sc) > room and sc > 0.5: sc -= 0.02
        extra = max(0.0, room - col_h(secs, sc)); pad = min(extra / max(1, len(secs)), 4.0)
        y = TOP
        for key, blocks in secs:
            g = G[key]; g.top = g.top + (Cm(y) - g.top)
            y += HEAD_H + GAP
            for b in blocks:
                y += draw_block(sl, b, x0, y, sc) + GAP
            y += 0.6 + pad
        report.append(f"{side} 배율 {sc:.2f} 끝 {y - pad:.1f}/{bottom}")
    out = OUT / f"자기주도프로젝트_시안{name}.pptx"
    prs.save(out)
    return out, report


if __name__ == "__main__":
    for name, spec in V.items():
        out, rep = build(name, spec)
        print(out.name, "|", "; ".join(rep))
