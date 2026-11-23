"""앞선 날수, 놓침, 헛경보 채점 시험."""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from early_signal.evaluate import score  # noqa: E402

W0 = date(2020, 1, 6)


def wk(n):
    """W0 에서 n 주 뒤."""
    return W0 + timedelta(weeks=n)


WEEKS = {"a": [wk(i) for i in range(200)], "b": [wk(i) for i in range(200)]}


def test_early_signal_is_caught_with_lead_days():
    s = score({"a": [wk(40)]}, {"a": [wk(50)]}, WEEKS, horizon=26)
    assert s.n_caught == 1 and s.leads_days == [70]
    assert s.precision == 1.0


def test_late_signal_counts_as_missed_and_false_alarm():
    s = score({"a": [wk(55)]}, {"a": [wk(50)]}, WEEKS, horizon=26)
    assert s.recall == 0 and s.missed == [("a", wk(50))]
    assert s.n_signal == 1 and s.n_signal_hit == 0


def test_signal_too_close_to_data_end_is_not_judged():
    s = score({"a": [wk(190)]}, {"a": []}, WEEKS, horizon=26)
    assert s.n_signal == 0


def test_signal_overlapping_blocked_window_is_not_judged():
    s = score({"a": [wk(40)]}, {"a": []}, WEEKS, blocked={wk(50)}, horizon=26)
    assert s.n_signal == 0


def test_chance_rate_counts_weeks_followed_by_onset():
    s = score({}, {"a": [wk(100)], "b": []}, WEEKS, horizon=26)
    # a 에서 74~100주 시작 27주만 반응이 뒤따른다. 채점 가능한 주는 키워드마다 174주
    assert abs(s.chance - 27 / 348) < 1e-9
