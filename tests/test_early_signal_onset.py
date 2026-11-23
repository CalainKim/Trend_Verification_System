"""커머스 반응일 규칙 C 시험. 계절, 반짝 튐, 진짜 유행을 각각 만들어 본다."""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from early_signal.onset import fill_weeks, onsets  # noqa: E402

START = date(2018, 1, 1)


def series(values):
    """주 단위 {날짜: 값}."""
    return {START + timedelta(weeks=i): v for i, v in enumerate(values)}


def seasonal(years=4, shift=0):
    """해마다 같은 철(10~16주차)에 솟는 흐름. shift 만큼 철이 일찍 온다."""
    out = []
    for y in range(years):
        s = shift if y == years - 1 else 0
        out += [80 if 10 - s <= w < 16 - s else 2 for w in range(52)]
    return out


def test_fills_missing_weeks_with_zero():
    pts = {START: 5, START + timedelta(weeks=3): 7}
    assert [v for _, v in fill_weeks(pts)] == [5, 0, 0, 7]


def test_same_season_every_year_is_not_an_onset():
    assert onsets("기모", series(seasonal())) == []


def test_season_arriving_a_few_weeks_early_is_not_an_onset():
    # 같은 주와만 비교하던 첫판에서 기모 2022-09 가 잡히던 경우
    assert onsets("기모", series(seasonal(shift=3))) == []


def test_one_week_spike_is_not_an_onset():
    vals = [10] * 120
    vals[100] = 100
    assert onsets("코르셋", series(vals)) == []


def test_small_move_below_level_is_not_an_onset():
    vals = [2] * 100 + [10] * 20       # 5배지만 최근 평균이 하한 15 아래
    assert onsets("x", series(vals)) == []


def test_sustained_rise_marks_first_week_of_run():
    vals = [5] * 100 + [60] * 20
    found = onsets("셔링", series(vals))
    assert len(found) == 1
    # 4주 평균이 2배를 넘는 첫 주: 60 이 한 주만 들어와도 (5*3+60)/4=18.75 >= 2*5
    assert found[0].week == START + timedelta(weeks=100)
    assert found[0].weeks_on >= 4


def test_weeks_in_anomaly_window_are_not_onsets():
    vals = [5] * 100 + [60] * 20
    pts = series(vals)
    bad = {START + timedelta(weeks=w) for w in range(98, 125)}
    assert onsets("오버사이즈", pts, bad) == []


def test_anomaly_detected_when_many_keywords_jump_together():
    from early_signal.onset import anomaly_weeks
    # 30개 중 10개가 같은 주에 같이 뛰면 그 주는 자료 이상이다
    jump = series([5] * 100 + [60] * 20)
    flat = series([5] * 120)
    data = {f"j{i}": jump for i in range(10)} | {f"f{i}": flat for i in range(20)}
    bad = anomaly_weeks(data)
    assert START + timedelta(weeks=105) in bad
    assert START + timedelta(weeks=80) not in bad
