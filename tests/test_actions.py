"""행동 제안 규칙 시험. 신호와 재고 조합마다 기대한 행동이 나오는지 본다."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from trend_poc.actions import (BOOST, CLEAR, EXPAND, HOLD, KEEP, ONBOARD, ONE_BRAND,
                               REORDER, SHRINK, SOURCE, STEADY, WATCH, WEAK, plan,
                               recommend, signal, stock_summary)


def tr(verdict="트렌드 후보", direction="유지", streak=6, share=0.1, brand="브랜드X"):
    """시험용 TRACK 한 칸."""
    return {"verdicts": ["관찰", verdict], "direction": direction, "streak": streak,
            "top_brand": brand, "top_brand_share": share}


def item(stock, sold_7d, lead=14, t="후드"):
    """시험용 셀러 상품 하나."""
    return {"sku": "x", "name": "x", "type": t, "stock": stock, "sold_7d": sold_7d,
            "lead_time_days": lead}


def test_signal_names():
    assert signal(tr(direction="확대")) == EXPAND
    assert signal(tr(direction="유지", streak=3)) == STEADY
    assert signal(tr(direction="유지", streak=2)) == WEAK      # 짧게 잡힌 후보는 유지로 보지 않는다
    assert signal(tr(direction="축소")) == SHRINK
    assert signal(tr(verdict="관찰")) == WEAK
    assert signal(tr(verdict="신호 없음")) == WEAK
    assert signal(tr(verdict="브랜드 단독")) == ONE_BRAND
    assert signal({}) == WEAK


def test_stock_cover_days():
    s = stock_summary([item(70, 28), item(0, 0)])
    assert s["daily"] == 4 and s["cover_days"] == 17.5
    assert math.isinf(stock_summary([item(10, 0)])["cover_days"])


def test_expanding_and_low_stock_reorders_with_buffer():
    r = recommend("탑", tr(direction="확대"), [item(20, 14, lead=14)])   # 하루 2장, 10일 치
    assert r["action"] == REORDER
    assert r["qty"] == math.ceil(2 * 1.3 * 35 - 20)


def test_expanding_and_enough_stock_boosts_exposure():
    assert recommend("탑", tr(direction="확대"), [item(200, 14)])["action"] == BOOST


def test_steady_reorders_only_when_short():
    assert recommend("후드", tr(), [item(20, 14, lead=21)])["action"] == REORDER
    assert recommend("후드", tr(), [item(200, 14, lead=21)])["action"] == KEEP


def test_weak_signal_clears_big_stock_or_holds():
    assert recommend("니트", tr(verdict="신호 없음"), [item(300, 7)])["action"] == CLEAR
    assert recommend("니트", tr(direction="축소"), [item(20, 7)])["action"] == HOLD


def test_one_brand_signal_never_triggers_orders():
    assert recommend("이너", tr(verdict="브랜드 단독"), [item(5, 14)])["action"] == HOLD
    assert recommend("이너", tr(verdict="브랜드 단독", share=1.0), [])["action"] == WATCH


def test_not_carried_onboards_dominant_brand_or_sources():
    r = recommend("탑", tr(direction="확대", share=0.4, brand="아모멘토"), [])
    assert r["action"] == ONBOARD and r["target"] == "아모멘토"
    assert recommend("티셔츠", tr(share=0.1), [])["action"] == SOURCE
    assert recommend("티셔츠", tr(verdict="관찰"), [])["action"] == WATCH


def test_plan_sorts_urgent_first_and_skips_misc():
    track = {"후드": tr(), "기타": tr(direction="확대"), "탑": tr(direction="확대", share=0.5)}
    rows = plan(track, [item(10, 14, lead=21, t="후드")])
    assert [r["type"] for r in rows] == ["후드", "탑"]
    assert rows[0]["action"] == REORDER
