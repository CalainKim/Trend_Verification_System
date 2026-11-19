"""이번 주 신호를 셀러의 상품과 재고에 맞춰 다음 행동을 제안한다.

2026-11-19 무신사 담당자 피드백: 판정만 내고 행동을 제안하지 않으면 MD 가 쓸 곳이
없다. 내가 팔지 않는 상품의 신호라면 소싱할지, 입점시킬지, 지켜볼지도 답해야 한다.

이 모듈이 정하는 한 문장:
  MD 가 매주 기획 회의 전에, 이번 주 신호 가운데 노출을 늘릴 것, 리오더할 것,
  새로 들일 것, 재고를 털 것을 고른다.

판정과 행동의 연결:
  리오더와 소싱은 되돌리기 어렵고 리드타임이 있다. 반짝 오른 신호에 반응하면
  물건이 도착할 즈음 수요가 꺼져 재고가 남는다. 그래서 여러 주 이어진 신호에만
  리오더와 소싱을 제안하고, 한 브랜드에 쏠린 신호는 판촉일 수 있어 지켜본다.

입력
  track   유형 하나의 주별 추적 (export_frontend 의 TRACK 한 칸)
  items   셀러가 가진 그 유형의 상품들 (가상 데이터, data/mock/seller_catalog.json)
"""
from __future__ import annotations

import math

# 신호 이름
EXPAND = "확대"        # 후보로 계속 잡히고 TOP100 안 상품 수가 늘고 있다
STEADY = "유지"        # 후보로 3주 넘게 잡히고 규모는 비슷하다
SHRINK = "축소"        # 후보지만 규모가 줄고 있다
WEAK = "약함"          # 후보가 아니다 (관찰, 신호 없음)
ONE_BRAND = "브랜드 쏠림"  # 한 브랜드 상품만 몰려 올랐다

# 행동 이름. 화면에 이 순서로 놓는다 (급한 것 먼저)
REORDER = "리오더 검토"
BOOST = "노출 확대"
ONBOARD = "브랜드 입점 검토"
SOURCE = "유사 상품 소싱 검토"
CLEAR = "재고 소진 검토"
KEEP = "현재 유지"
HOLD = "추가 발주 보류"
WATCH = "관망"
ORDER = [REORDER, BOOST, ONBOARD, SOURCE, CLEAR, KEEP, HOLD, WATCH]

# 문턱. 숫자를 바꾸면 tests/test_actions.py 의 기대값도 같이 본다
STEADY_MIN_STREAK = 3      # 유지로 보려면 후보로 잡힌 주가 이만큼 이어져야 한다
ONBOARD_SHARE = 0.35       # 오른 상품 가운데 한 브랜드 몫이 이 이상이면 그 브랜드를 들인다
CLEAR_DAYS = 45            # 재고가 이 날수보다 많이 남고 신호가 약하면 털 것을 권한다


def signal(track: dict) -> str:
    """유형 하나의 최근 주 판정과 방향으로 신호 이름을 정한다."""
    verdict = (track.get("verdicts") or [None])[-1]
    direction = track.get("direction")
    streak = track.get("streak") or 0
    if verdict == "브랜드 단독":
        return ONE_BRAND
    if verdict != "트렌드 후보":
        return WEAK
    if direction == "확대":
        return EXPAND
    if direction == "축소":
        return SHRINK
    return STEADY if streak >= STEADY_MIN_STREAK else WEAK


def stock_summary(items: list[dict]) -> dict:
    """셀러 상품들의 재고와 판매를 합쳐 며칠 치 재고가 남았는지 계산한다."""
    stock = sum(i["stock"] for i in items)
    sold = sum(i["sold_7d"] for i in items)
    daily = sold / 7
    lead = max((i.get("lead_time_days", 14) for i in items), default=14)
    cover = math.inf if daily == 0 else stock / daily
    return {"skus": len(items), "stock": stock, "sold_7d": sold, "daily": daily,
            "lead_time_days": lead, "cover_days": cover}


def _qty(daily: float, days: float, stock: int) -> int:
    """days 일 동안 팔 물량에서 지금 재고를 뺀 리오더 수량. 0 보다 작으면 0."""
    return max(0, math.ceil(daily * days - stock))


def recommend(type_name: str, track: dict, items: list[dict]) -> dict:
    """유형 하나에 대해 행동 하나와 그 이유를 낸다."""
    sig = signal(track)
    share = track.get("top_brand_share") or 0.0
    brand = track.get("top_brand")
    out = {"type": type_name, "signal": sig, "carried": bool(items),
           "top_brand": brand, "top_brand_share": share}

    if not items:
        if sig in (EXPAND, STEADY) and brand and share >= ONBOARD_SHARE:
            out.update(action=ONBOARD, target=brand,
                       reason=f"이 유형 신호가 {track.get('streak', 0)}주째 이어지는데 취급 상품이 없습니다. "
                              f"오른 상품의 {share:.0%}가 '{brand}' 한 브랜드라 그 브랜드를 들이는 쪽이 빠릅니다.")
        elif sig in (EXPAND, STEADY):
            out.update(action=SOURCE,
                       reason=f"이 유형 신호가 {track.get('streak', 0)}주째 이어지고 여러 브랜드로 퍼져 있는데 취급 상품이 없습니다. "
                              f"한 브랜드보다 비슷한 상품을 직접 들이는 쪽이 맞습니다.")
        elif sig == ONE_BRAND:
            out.update(action=WATCH,
                       reason="한 브랜드 상품만 올랐습니다. 그 브랜드의 판촉일 수 있어 아직 들일 이유가 약합니다.")
        else:
            out.update(action=WATCH, reason="취급하지 않고 신호도 약합니다. 지켜봅니다.")
        return out

    s = stock_summary(items)
    out["stock"] = s
    cover, daily, lead = s["cover_days"], s["daily"], s["lead_time_days"]
    days = "충분" if math.isinf(cover) else f"{cover:.0f}일"

    if sig == EXPAND:
        if cover < lead + 14:
            q = _qty(daily * 1.3, lead + 21, s["stock"])
            out.update(action=REORDER, qty=q,
                       reason=f"신호가 커지는데 재고가 {days} 치입니다. 리드타임 {lead}일을 생각하면 "
                              f"도착 전에 바닥납니다. 판매가 30% 늘 것을 감안해 약 {q}장을 검토합니다.")
        else:
            out.update(action=BOOST,
                       reason=f"신호가 커지고 재고도 {days} 치로 넉넉합니다. 기획전, 상단 노출로 수요를 받습니다.")
    elif sig == STEADY:
        if cover < lead + 7:
            q = _qty(daily, lead + 14, s["stock"])
            out.update(action=REORDER, qty=q,
                       reason=f"{track.get('streak', 0)}주째 꾸준한데 재고가 {days} 치라 리드타임 {lead}일 안에 "
                              f"끊길 수 있습니다. 지금 판매 속도로 약 {q}장을 검토합니다.")
        else:
            out.update(action=KEEP,
                       reason=f"{track.get('streak', 0)}주째 꾸준하고 재고도 {days} 치입니다. 지금 운영을 유지합니다.")
    elif sig == ONE_BRAND:
        out.update(action=HOLD,
                   reason="한 브랜드 상품만 올랐습니다. 판촉이 끝나면 꺼질 수 있어 추가 발주는 미룹니다.")
    else:  # 축소, 약함
        if cover > CLEAR_DAYS:
            out.update(action=CLEAR,
                       reason=f"신호가 약해지는데 재고가 {days} 치 남았습니다. 묶음 구성이나 할인으로 먼저 줄입니다.")
        else:
            out.update(action=HOLD,
                       reason=f"신호가 약해지고 있습니다. 재고({days} 치)는 두고 추가 발주는 미룹니다.")
    return out


def plan(track: dict, catalog: list[dict], skip: tuple[str, ...] = ("기타",)) -> list[dict]:
    """모든 유형에 대해 행동을 내고 급한 순서로 정렬한다."""
    by_type: dict[str, list[dict]] = {}
    for item in catalog:
        by_type.setdefault(item["type"], []).append(item)
    rows = [recommend(t, tr, by_type.get(t, [])) for t, tr in track.items() if t not in skip]
    return sorted(rows, key=lambda r: (ORDER.index(r["action"]), -(r.get("top_brand_share") or 0)))
