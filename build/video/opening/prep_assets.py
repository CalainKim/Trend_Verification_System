"""오프닝 모션 재료: 화면 5장, 떠오를 조각, 옷 사진 카드. 좌표는 1500x1050 기준(원본은 3배)."""
import json, sys
from pathlib import Path
from PIL import Image
SH = Path(sys.argv[1]); MEDIA = Path(sys.argv[2]); OUT = Path("assets")
SCREENS = ["sum", "list", "ov", "ledger", "act"]
CROPS = {  # 화면 번호, 이름, (x0, y0, x1, y1)
    0: [("hero", (408, 258, 913, 570)), ("rate", (927, 258, 1431, 408)), ("lead", (408, 583, 654, 732))],
    1: [("q0", (418, 348, 1422, 390)), ("q1", (418, 480, 1422, 508)), ("q2", (418, 509, 1422, 537)), ("q3", (418, 538, 1422, 566))],
    3: [("st1", (400, 205, 731, 312)), ("st2", (747, 205, 1077, 312)), ("st3", (1093, 205, 1423, 312))],
    4: [(f"ac{i}", (x, 204, x + 159, 292)) for i, x in enumerate([408, 581, 754, 927, 1100, 1272])],
}
meta = {"pieces": []}
for i, n in enumerate(SCREENS):
    im = Image.open(SH / f"raw_{n}.png").convert("RGB")
    im.resize((3000, 2100), Image.LANCZOS).save(OUT / f"s{i}.jpg", quality=90)
    for name, (x0, y0, x1, y1) in CROPS.get(i, []):
        im.crop((x0 * 3, y0 * 3, x1 * 3, y1 * 3)).save(OUT / f"{name}.png")
        meta["pieces"].append({"name": name, "screen": i, "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0})
for name, src in [("tee", "seol-856.png"), ("shirt", "seol-859.png"), ("pants", "seol-862.png")]:
    Image.open(MEDIA / src).convert("RGB").crop((100, 0, 900, 1000)).save(OUT / f"{name}.jpg", quality=92)
json.dump(meta, open(OUT / "pieces.json", "w"), ensure_ascii=False, indent=1)
open(OUT / "pieces.js", "w").write("window.PIECES=" + json.dumps(meta, ensure_ascii=False) + ";\n")
print(len(meta["pieces"]), "pieces")
