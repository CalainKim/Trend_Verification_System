"""SOFTCON 동영상용 PPT. 자기주도프로젝트 동영상 템플릿 위에 포스터 그림을 얹고 노트에 대본을 넣는다.
python make_video_ppt.py <템플릿.pptx> <포스터 폴더> <출력.pptx>
"""
import copy, sys
from pathlib import Path
from PIL import Image
from pptx import Presentation
from pptx.util import Cm, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

TPL, PO, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
TMP = OUT.parent / "_crops"; TMP.mkdir(exist_ok=True)
FM, FB = "G마켓 산스 TTF Medium", "G마켓 산스 TTF Bold"
INNER = (1.5, 3.2, 30.9, 13.6)  # 흰 판 안쪽 x, y, w, h (cm)


def crop(src, y0, y1, name):
    im = Image.open(PO / src); p = TMP / name
    im.crop((0, y0, im.width, y1)).save(p); return p


def face(run, f):
    run.font.name = f
    rPr = run._r.get_or_add_rPr()
    for tag in ("latin", "ea", "cs"):
        q = "{http://schemas.openxmlformats.org/drawingml/2006/main}" + tag
        el = rPr.find(q)
        if el is None: el = rPr.makeelement(q, {}); rPr.append(el)
        el.set("typeface", f)


def set_text(shape, txt):
    tf = shape.text_frame; r0 = tf.paragraphs[0].runs[0]
    for p in tf.paragraphs[1:]: p._p.getparent().remove(p._p)
    for r in tf.paragraphs[0].runs[1:]: r._r.getparent().remove(r._r)
    r0.text = txt; return r0


def place(sl, path, box):
    x, y, w, h = box; iw, ih = Image.open(path).size
    s = min(w / iw, h / ih); pw, ph = iw * s, ih * s
    sl.shapes.add_picture(str(path), Cm(x + (w - pw) / 2), Cm(y + (h - ph) / 2), Cm(pw), Cm(ph))


def holder(sl, box, lines):
    x, y, w, h = box
    r = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Cm(x), Cm(y), Cm(w), Cm(h))
    r.adjustments[0] = 0.04
    r.fill.solid(); r.fill.fore_color.rgb = RGBColor(0xF4, 0xEC, 0xF5)
    r.line.color.rgb = RGBColor(0x93, 0x38, 0x95); r.line.width = Pt(1.5); r.line.dash_style = 4
    tf = r.text_frame; tf.word_wrap = True; tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    for i, (t, size, f) in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph(); p.alignment = PP_ALIGN.CENTER
        run = p.add_run(); run.text = t; run.font.size = Pt(size)
        run.font.color.rgb = RGBColor(0x5A, 0x1F, 0x5C); face(run, f)


prs = Presentation(TPL)
cover, page = prs.slides[0], prs.slides[1]
title_xml = next(s for s in page.shapes if s.has_text_frame)._element

# 표지
for s in cover.shapes:
    if not s.has_text_frame: continue
    t = s.text_frame.text.strip()
    if t == "제목을 입력해주세요.": set_text(s, "트렌드 시그널 검증 시스템")
    elif t == "팀명입력": set_text(s, "트렌드세터"); s.text_frame.word_wrap = False; s.width = Cm(9)
    elif t == "팀원입력": set_text(s, "김도은, 이응도"); s.text_frame.word_wrap = False; s.width = Cm(9)
    elif t == "교수명": set_text(s, "윤대균 교수"); s.text_frame.word_wrap = False; s.width = Cm(9)
    elif t == "멘토입력": set_text(s, "차정현 실장 (무신사)"); s.text_frame.word_wrap = False; s.width = Cm(9)


def new_page(title, notes):
    sl = prs.slides.add_slide(page.slide_layout)
    el = copy.deepcopy(title_xml); sl.shapes._spTree.append(el)
    tb = sl.shapes[-1]; set_text(tb, title); tb.text_frame.word_wrap = False; tb.width = Cm(26)
    sl.notes_slide.notes_text_frame.text = notes
    return sl


x, y, w, h = INNER
a0_prob = crop("areas/a0.png", 300, 975, "prob.png")
a3_arch = crop("areas/a3.png", 0, 690, "arch.png")
a3_onto = crop("areas/a3.png", 770, 2120, "onto.png")
a3_model = crop("areas/a3.png", 2325, 2790, "model.png")

MOTION = OUT.parent / "서비스소개_모션_1분.mp4"
POSTER = OUT.parent / "motion_poster.jpg"

P = []  # (제목, 노트, 그리기 함수). 모션 1분 + PT 3분 10초, 합계 약 4분 08초
P.append((None,
          "[영상 | 0:08~1:08, 60초]\n서비스 소개 모션그래픽. 말하지 않는다.\n\n"
          "[설정] 영상을 누르고 재생 탭 → 시작: '자동 실행'. 녹음할 때 이 쪽은 영상이 끝날 때까지 기다렸다가 넘긴다.",
          lambda sl: sl.shapes.add_movie(str(MOTION), 0, 0, prs.slide_width, prs.slide_height,
                                         poster_frame_image=str(POSTER), mime_type="video/mp4")))
P.append(("문제 정의",
          "[김도은 | 1:08~1:40]\n저희 사용자는 무엇을 언제 준비할지 정해야 하는 쇼핑몰 MD와 셀러입니다. 지금은 판매 순위가 오른 뒤에야 유행을 알고, "
          "검색량도 늦어서 판매가 오른 30건 중 미리 잡은 것은 3건뿐입니다. 게다가 같은 무늬도 영상과 상품명에서 부르는 이름이 달라 글자로는 찾을 수 없습니다.",
          lambda sl: place(sl, PO / "areas/a0.png", INNER)))
P.append(("바깥 신호부터 검증까지, 5단계",
          "[김도은 | 1:40~1:57]\n그래서 바깥 신호 포착, 관련 상품 찾기, 쇼핑몰 반응 확인, 지속 판정, 행동 제안의 다섯 단계로 신호를 잡고 검증합니다.",
          lambda sl: place(sl, PO / "dg/flow.png", INNER)))
P.append(("작품 구성",
          "[이응도 | 1:57~2:22]\n작품 구성입니다. 유튜브, 블로그, 커뮤니티의 바깥 글과 쇼핑몰 순위를 매일 자동으로 수집합니다. "
          "분석 서버는 의류 사전으로 표현을 태그로 바꾸고, 원문을 판독하고, 지속 여부를 판정해 SQLite에 쌓습니다. "
          "결과는 웹 모니터와 쇼핑몰 웹훅으로 전달됩니다.",
          lambda sl: place(sl, a3_arch, INNER)))
P.append(("의류 온톨로지 사전",
          "[이응도 | 2:22~2:43]\n핵심은 의류 온톨로지 사전입니다. 품목 26개와 속성값 286개를 연결해, 데님처럼 여러 품목에 쓰이는 속성과 "
          "링거 디자인처럼 특정 품목에만 붙는 속성을 구분합니다. 그래서 이름이 달라도 같은 특징으로 묶고, 엉뚱한 상품은 걸러 냅니다.",
          lambda sl: place(sl, a3_onto, INNER)))
P.append(("원문 판독과 판정 모델, 사용 기술",
          "[이응도 | 2:43~2:58]\n원문은 KLUE-BERT와 Kanana 두 모델이 판독해 둘 다 긍정으로 본 것만 남기고, "
          "지속 판정은 Claude가 순위, 리뷰, 할인 등 여덟 가지 근거로 내립니다.",
          lambda sl: place(sl, a3_model, INNER)))
P.append(("결과: 판매보다 먼저, 헛경보는 적게",
          "[이응도 | 2:58~3:22]\n검색이 판매보다 먼저 오른 상품은 30개 중 3개였고, 그때는 최대 168일 먼저 알 수 있었습니다. "
          "하지만 검색만 보면 10번 중 9번이 헛경보라, 유튜브와 블로그 글을 함께 봐야 합니다. "
          "오른 상품이 다음 주에도 버틸지는 AI가 77.9%를 맞혀, 무조건 내려간다고 찍을 때보다 11.6%p 높았습니다.",
          lambda sl: result_slide(sl)))


def result_slide(sl):
    """원형 그래프 4개와 문단만. 그래프는 PowerPoint 기본 차트라 PPT에서 바로 고칠 수 있다."""
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.oxml.ns import qn
    PIES = [(10.0, "30개 중 3개", "검색이 판매보다\n먼저 오른 상품", "933895"),
            (89.0, "89%", "검색이 올랐지만\n판매로 안 이어진 경우", "933895"),
            (77.9, "77.9%", "다음 주에도 버틸지\nAI가 맞힌 비율", "671466"),
            (66.3, "66.3%", "무조건 \"내려간다\"고\n찍었을 때 맞는 비율", "A99BAE")]
    d, top = 4.6, y + 0.3
    gap = (w - 4 * d) / 4
    for i, (v, big, cap, col) in enumerate(PIES):
        cx0 = x + gap / 2 + i * (d + gap)
        cd = CategoryChartData(); cd.categories = ["a", "b"]; cd.add_series("s", (v, 100 - v))
        ch = sl.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Cm(cx0), Cm(top), Cm(d), Cm(d), cd).chart
        ch.has_legend = False; ch.has_title = False
        pl = ch.plots[0]
        for k, c in enumerate([col, "EEE6EF"]):
            pt = pl.series[0].points[k]; pt.format.fill.solid(); pt.format.fill.fore_color.rgb = RGBColor.from_string(c)
            pt.format.line.fill.background()
        dn = pl._element; hs = dn.find(qn("c:holeSize"))
        if hs is None: hs = dn.makeelement(qn("c:holeSize"), {}); dn.append(hs)
        hs.set("val", "68")
        tb = sl.shapes.add_textbox(Cm(cx0), Cm(top + d / 2 - .8), Cm(d), Cm(1.6)); tf = tb.text_frame
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE; p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
        r = p.add_run(); r.text = big; r.font.size = Pt(13 if len(big) > 6 else 17); r.font.color.rgb = RGBColor.from_string(col if col != "A99BAE" else "6D6372"); face(r, FB)
        cb = sl.shapes.add_textbox(Cm(cx0 - .6), Cm(top + d + .15), Cm(d + 1.2), Cm(1.3)); ctf = cb.text_frame; ctf.word_wrap = True
        for j, line in enumerate(cap.split("\n")):
            p = ctf.paragraphs[0] if j == 0 else ctf.add_paragraph(); p.alignment = PP_ALIGN.CENTER
            r = p.add_run(); r.text = line; r.font.size = Pt(12); r.font.color.rgb = RGBColor(0x2A, 0x1B, 0x2E); face(r, FM)
    PARAS = [("검색이 판매보다 먼저 오를까?",
              "판매가 오르기 시작한 상품 30개를 되짚어 보니, 네이버 검색이 먼저 오른 것은 3개였습니다. 이 3개는 판매보다 21일에서 168일(가운데값 42일) 먼저 알 수 있었습니다. "
              "하지만 검색이 오른 경우 10번 중 9번은 판매로 이어지지 않았습니다. 그래서 검색만으로는 부족하고, 그보다 먼저 말이 나오는 유튜브와 블로그 글을 함께 봐야 합니다."),
             ("오른 상품이 다음 주에도 버틸까?",
              "지난 급등 상품의 결과를 가린 채 AI에게 다음 주에도 순위를 지킬지 맞혀 보게 했습니다. AI는 답한 95건 중 74건(77.9%)을 맞혔습니다. "
              "급등 상품은 대부분 곧 내려가서 무조건 \"내려간다\"고 찍어도 66.3%는 맞는데, AI는 그보다 11.6%p 더 잘 맞혔습니다.")]
    pw = (w - 1.2) / 2
    for i, (q, body) in enumerate(PARAS):
        tb = sl.shapes.add_textbox(Cm(x + i * (pw + 1.2)), Cm(top + d + 1.9), Cm(pw), Cm(h - d - 2.4)); tf = tb.text_frame; tf.word_wrap = True
        p = tf.paragraphs[0]; r = p.add_run(); r.text = q; r.font.size = Pt(16); r.font.color.rgb = RGBColor(0x93, 0x38, 0x95); face(r, FB)
        p = tf.add_paragraph(); p.space_before = Pt(6); p.line_spacing = 1.3
        r = p.add_run(); r.text = body; r.font.size = Pt(14); r.font.color.rgb = RGBColor(0x2A, 0x1B, 0x2E); face(r, FM)


def hook(sl):
    place(sl, PO / "dg/hook.png", (x, y, w, 5.6))
    place(sl, PO / "areas/url.png", (x, y + 6.2, w, h - 6.2))


P.append(("웹훅: 쇼핑몰이 바로 받아 씁니다",
          "[김도은 | 3:22~3:39]\n신호는 웹훅으로도 보냅니다. 쇼핑몰이 받을 주소 하나만 등록하면, 신호가 잡히는 순간 태그와 변화량이 담긴 메시지를 받아 "
          "관련 상품을 바로 배치할 수 있습니다.", hook))
P.append(("활용 방안 및 기대효과",
          "[김도은 | 3:39~3:58]\nMD는 대시보드에서 전체 데이터와 주간 리포트를 보고, 쇼핑몰은 웹훅으로 바로 연결해 씁니다. "
          "판매가 오르기 전에 노출과 재고를 준비해 놓칠 수 있는 기회를 줄입니다.",
          lambda sl: place(sl, PO / "areas/a2.png", INNER)))


def end(sl):
    tb = sl.shapes.add_textbox(Cm(x), Cm(y + 1.2), Cm(w), Cm(3))
    p = tb.text_frame.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = "감사합니다"; r.font.size = Pt(54); r.font.color.rgb = RGBColor(0x5A, 0x1F, 0x5C); face(r, FB)
    place(sl, PO / "areas/url.png", (x + 3, y + 5, w - 6, h - 5.4))


P.append(("트렌드세터", "[김도은, 이응도 | 3:58~4:08]\n판매보다 먼저, 바깥에서 뜨는 옷을 찾는 트렌드 시그널 검증 시스템이었습니다. 감사합니다.", end))

for t, n, draw in P:
    if t is None:                                      # 영상 쪽: 제목 없이 화면 전체
        sl = prs.slides.add_slide(page.slide_layout); sl.notes_slide.notes_text_frame.text = n; draw(sl)
    else:
        draw(new_page(t, n))

cover.notes_slide.notes_text_frame.text = ("[김도은 | 0:00~0:08]\n안녕하세요, 트렌드세터 팀 김도은, 이응도입니다. "
                                           "먼저 저희 서비스를 1분 영상으로 보여 드리겠습니다.")
lst = prs.slides._sldIdLst; sid = lst[1]
prs.part.drop_rel(sid.rId); lst.remove(sid)
# 대본: 기존 개요(docs/early-signal/OVERVIEW.md)의 5항목과 "새 앞단 + 기존 뒷단" 구조를 뼈대로 쓴다
import re as _re
NORMAL = [
    # 1 표지: 개요
    "안녕하세요, 트렌드세터 팀입니다. 저희는 SNS와 유튜브, 커뮤니티에서 패션 유행 신호를 판매보다 먼저 포착해, "
    "쇼핑몰이 미리 준비하도록 돕습니다. 먼저 1분 영상을 보시겠습니다.",
    None,
    # 3 문제 정의: 누구의 문제인가, 무엇을 찾나
    "저희의 사용자는 무엇을 언제 준비할지 정해야 하는 쇼핑몰 MD와 셀러입니다. 그런데 지금은 판매 순위가 오른 뒤에야 유행을 알게 됩니다. "
    "그래서 저희는 판매보다 먼저 나오는 바깥의 말에 주목했습니다. "
    "찾는 것은 두 가지입니다. 이미 팔던 상품이 다시 주목받는 경우, 그리고 새로운 디자인이나 별명이 처음 등장하는 경우입니다.",
    # 4 전체 구조: 새 앞단 + 기존 뒷단
    "구조는 새로 만든 앞단과 기존 시스템의 뒷단으로 나뉩니다. 앞단은 바깥에서 언급이 늘기 시작한 특징과 그 특징의 상품을 찾고, "
    "뒷단은 쇼핑몰 반응을 확인해 일주일 뒤에도 버틸지 판정한 뒤 할 일을 제안합니다.",
    # 5 작품 구성: 어떻게 찾나 (수집, 재공유와 독립 언급, 처음 보는 표현)
    "글은 유튜브 공식 API와 네이버 블로그 검색으로 매일 모읍니다. 언급이 늘었을 때는 같은 글이 여러 번 공유된 것인지, "
    "여러 사람이 각자 쓴 것인지 작성자 수와 재공유 수를 따로 셉니다. 처음 보는 표현은 그 말이 나온 짧은 문장과 글 주소만 남겨 따로 기록합니다.",
    # 6 온톨로지: 어떻게 찾나 (태그 사전)
    "게시물과 상품은 같은 태그 사전으로 잇습니다. 옷 한 벌을 셔츠, 오버핏, 반팔, 체크, 블루처럼 태그로 나누고, "
    "게시물에 '오버핏 체크 셔츠'가 늘면 그 세 특징을 가진 상품을 찾습니다. 이 의류 온톨로지 사전은 품목 26개, 속성값 286개로, "
    "'줄무늬'와 '스트라이프'처럼 이름이 다른 별명도 하나의 태그로 묶습니다.",
    # 7 판독 모델: 특징별 호불호, 추천 글과 착용 글, 지속 판정
    "같은 말이라도 '얇아서 겹쳐 입기 좋다'와 '너무 얇아서 춥다'는 뜻이 다릅니다. 그래서 KLUE-BERT와 Kanana로 글쓴이가 어떤 특징을 좋게 봤고, "
    "어떤 특징을 불편해했는지 나눕니다. 코디를 추천한 글과 실제로 입었다고 쓴 글도 구분합니다. "
    "쇼핑몰에서 오른 상품이 버틸지는 Claude가 여덟 가지 근거로 판정합니다.",
    # 8 결과: 어떻게 검증하나
    "검증은 신호를 잡은 날과 판매가 오르기 시작한 날을 비교합니다. 며칠 먼저 알렸는지와 함께 헛경보와 미탐지도 보고, "
    "과거로 돌려 볼 때는 그 시점까지의 자료만 씁니다. 검색만으로는 30건 중 3건만 먼저 잡았고 헛경보가 89%여서, "
    "바깥 신호가 필요한 근거가 됐습니다. 지속 판정은 정답을 가린 사례에서 77.9%를 맞혀, 무조건 내려간다고 찍을 때보다 11.6%p 높았습니다.",
    # 9 웹훅: 어디에 쓰나 (쇼핑몰 워크플로)
    "신호는 웹훅 이벤트로도 보냅니다. 쇼핑몰은 주소 하나만 등록하면 태그와 변화량을 받아 바로 자기 워크플로에 연결합니다.",
    # 10 활용: 어디에 쓰나 (메인 배치, 미리 발주, 마케팅)
    "그러면 쇼핑몰은 판매가 오르기 전에 해당 상품을 메인에 먼저 배치하거나, 미리 발주하고 마케팅을 준비할 수 있습니다. "
    "MD는 대시보드에서 근거 원문을 보고 판단합니다.",
    "판매보다 먼저, 바깥에서 뜨는 옷을 찾는 트렌드 시그널 검증 시스템이었습니다. 감사합니다.",
]
fmt = lambda v: f"{int(round(v)) // 60}:{int(round(v)) % 60:02d}"
def secs(txt):                                         # 1초 5음절, 숫자는 읽는 소리가 길어 1.2배, 영문은 0.5배
    n = len(_re.findall(r"[가-힣]", txt)) + 1.2 * len(_re.findall(r"[0-9]", txt)) + .5 * len(_re.findall(r"[A-Za-z]", txt))
    return n / 5 + .8
t = 0.0
for sl, nt in zip(prs.slides, NORMAL):
    if nt is None:
        sl.notes_slide.notes_text_frame.text = (f"[영상 | {fmt(t)}~{fmt(t + 60)}, 60초]\n서비스 소개 모션그래픽. 대본 없음.\n\n"
            "[설정] 영상을 누르고 재생 탭 → 시작: '자동 실행'.")
        t += 60; continue
    d = secs(nt)
    sl.notes_slide.notes_text_frame.text = f"[{fmt(t)}~{fmt(t + d)}, 약 {d:.0f}초]\n{nt}"
    t += d
print("예상 전체 길이", fmt(t))
prs.save(OUT); print("저장", OUT, len(prs.slides), "장")
