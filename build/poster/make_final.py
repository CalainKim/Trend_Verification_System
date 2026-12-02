"""클로드 디자인 3a 시안을 자기주도프로젝트 템플릿 PPTX 로 옮긴다.

템플릿의 배경, 소제목 그룹, 팀 정보 칸, URL, QR 칸은 템플릿 것을 그대로 쓰고
소제목 그룹은 시안과 같은 높이로 위아래만 옮긴다. 각 칸의 내용은 시안을 3배 해상도로
찍은 그림(p3a_full.png)에서 잘라 같은 자리에 넣는다. 1cm = 20px (시안 기준).
"""
import json, sys
from pathlib import Path
from PIL import Image
from pptx import Presentation
from pptx.util import Cm, Pt
from pptx.dml.color import RGBColor

HERE = Path(__file__).parent
TPL, INFO, SHOT, OUT = Path(sys.argv[1]), json.loads(sys.argv[2]), HERE / sys.argv[3], HERE / sys.argv[4]
FM, FB = "G마켓 산스 TTF Medium", "G마켓 산스 TTF Bold"
NAMES = {"url": "오픈소스 URL", "mot": "개발동기 및 목적", "dev": "개발내용", "tech": "주요기술", "res": "결과 및 분석", "use": "활용방안 및 기대효과"}

prs = Presentation(TPL); sl = prs.slides[0]


def ea(run, face):
    rPr = run._r.get_or_add_rPr()
    for tag in ("latin", "ea", "cs"):
        q = "{http://schemas.openxmlformats.org/drawingml/2006/main}" + tag
        el = rPr.find(q)
        if el is None:
            el = rPr.makeelement(q, {}); rPr.append(el)
        el.set("typeface", face)


def set_text(shape, txt):
    tf = shape.text_frame; r0 = tf.paragraphs[0].runs[0]
    for p in tf.paragraphs[1:]: p._p.getparent().remove(p._p)
    for r in tf.paragraphs[0].runs[1:]: r._r.getparent().remove(r._r)
    r0.text = txt
    return r0


qr_box = None
for s in list(sl.shapes):
    if not s.has_text_frame: continue
    t = s.text_frame.text.strip()
    if t == "내용 입력하는 부분 입니다.":
        s._element.getparent().remove(s._element)
    elif t == "제목을 입력해주세요.":
        r0 = set_text(s, INFO.get("title", "트렌드 신호 포착 및 검증 시스템"))
        s.text_frame.word_wrap = False; s.width = Cm(62); s.top = Cm(2.9)
        r0.font.size = Pt(88)
        sub = INFO.get("subtitle", ": 판매보다 먼저, 바깥에서 뜨는 옷을 찾는 초기 신호 서비스")
        p = s.text_frame.add_paragraph(); r = p.add_run()
        r.text = sub
        r.font.size = Pt(36); r.font.color.rgb = RGBColor(255, 255, 255)
        r.font.name = FM; ea(r, FM)
    elif t == "팀명입력": set_text(s, INFO.get("team", " ")); s.text_frame.word_wrap = False; s.width = Cm(14)
    elif t == "팀원입력": set_text(s, "김도은, 이응도"); s.text_frame.word_wrap = False; s.width = Cm(14)
    elif t == "교수명": set_text(s, "윤대균 교수"); s.text_frame.word_wrap = False; s.width = Cm(14)
    elif t == "멘토입력": set_text(s, "차정현 실장 (무신사)"); s.text_frame.word_wrap = False; s.width = Cm(14)
    elif t.startswith("https://"): s._element.getparent().remove(s._element)  # 웹훅 안내 그림으로 대체
    elif "QR코드" in t:
        qr_box = (s.left, s.top, s.width, s.height); s._element.getparent().remove(s._element)
if qr_box and not INFO.get("url", {}).get("region"):
    sl.shapes.add_picture(str(HERE / "img" / "qr.png"), *qr_box)

# 소제목 그룹 위아래 이동 (x 는 그대로)
groups = {}
for s in sl.shapes:
    if s.shape_type == 6:
        txt = " ".join(x.text_frame.text for x in s.shapes if x.has_text_frame).strip()
        groups[txt] = s
for h in INFO["heads"]:
    g = groups[NAMES[h["k"]]]
    g.top = g.top + (Cm(h["y"] / 20) - g.top)
    if abs(h["x"] / 20 - g.left / 360000) > 3:  # 다른 단으로 옮긴 소제목 (활용방안을 왼쪽 단으로)
        g.left = g.left + (Cm(h["x"] / 20) - g.left)

# 칸 내용 그림
full = Image.open(SHOT).convert("RGB"); k = full.width / 1682
(HERE / "areas").mkdir(exist_ok=True)
for i, a in enumerate(INFO["areas"]):
    box = (round(a["x"] * k), round(a["y"] * k), round((a["x"] + 660) * k), round((a["y"] + a["h"] + 10) * k))
    p = HERE / "areas" / f"a{i}.png"; full.crop(box).save(p, optimize=True)
    sl.shapes.add_picture(str(p), Cm(a["x"] / 20), Cm(a["y"] / 20), Cm(33), Cm((a["h"] + 10) / 20))

u = INFO.get("url")
if u and u.get("region"):  # 시안에서 직접 꾸민 URL 영역을 통째로 쓴다: 템플릿 URL 소제목 그룹은 뺀다
    g = groups.get("오픈소스 URL")
    if g is not None: g._element.getparent().remove(g._element)
if u:
    box = (round(u["x"] * k), round(u["y"] * k), round((u["x"] + u["w"]) * k), round((u["y"] + u["h"]) * k))
    p = HERE / "areas" / "url.png"; full.crop(box).save(p, optimize=True)
    sl.shapes.add_picture(str(p), Cm(u["x"] / 20), Cm(u.get("py", u["y"]) / 20), Cm(u["w"] / 20), Cm(u["h"] / 20))
prs.save(OUT); print("저장", OUT.name)
