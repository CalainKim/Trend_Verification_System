"""신호가 커머스 반응일보다 먼저 왔는지 채점한다. 개요 4-(2), 4-(3).

어떤 신호든(검색, 유튜브, 블로그) 키워드별 신호 시작 주 목록만 주면 같은 방식으로 잰다.

  미리 잡음     커머스 반응일 t 에 대해, 같은 키워드의 신호가 t 이전 HORIZON 주 안에
               있으면 미리 잡은 것이다. 그중 가장 이른 신호와의 차이가 앞선 날수다
  놓침         그런 신호가 없으면 놓친 것이다 (늦게 온 신호는 놓친 것으로 센다)
  헛경보       신호 s 뒤 HORIZON 주 안에 같은 키워드의 커머스 반응일이 없으면 헛경보다
  채점 구간     커머스 반응일을 잴 수 있는 구간에서만 센다. 신호 뒤 HORIZON 주가 자료
               끝을 넘거나 자료 이상 구간에 걸치면 "맞았는지 알 수 없음"이라 뺀다
  우연 기준     아무 키워드, 아무 주나 골랐을 때 HORIZON 주 안에 반응일이 올 확률.
               헛경보가 적다고 말하려면 신호의 적중률이 이것보다 높아야 한다
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

HORIZON = 26   # 주. 반년 안에 커머스 반응이 오면 "미리 잡았다"고 본다


@dataclass
class Score:
    """채점 결과."""
    n_truth: int = 0
    n_caught: int = 0
    leads_days: list[int] = field(default_factory=list)
    n_signal: int = 0
    n_signal_hit: int = 0
    chance: float = 0.0
    caught: list[tuple[str, date, date]] = field(default_factory=list)   # (키워드, 커머스, 신호)
    missed: list[tuple[str, date]] = field(default_factory=list)
    false_alarms: list[tuple[str, date]] = field(default_factory=list)

    @property
    def recall(self) -> float:
        """커머스 반응 가운데 미리 잡은 비율."""
        return self.n_caught / self.n_truth if self.n_truth else 0.0

    @property
    def precision(self) -> float:
        """신호 가운데 실제로 커머스 반응이 뒤따른 비율. 1 에서 빼면 헛경보 비율."""
        return self.n_signal_hit / self.n_signal if self.n_signal else 0.0


def score(signal: dict[str, list[date]], truth: dict[str, list[date]],
          weeks: dict[str, list[date]], blocked: set[date] = frozenset(),
          horizon: int = HORIZON) -> Score:
    """신호와 정답(커머스 반응일)을 키워드별로 맞춰 채점한다.

    weeks   키워드별로 커머스 반응일을 잴 수 있었던 주 목록 (채점 구간)
    blocked 커머스 쪽 자료 이상 구간
    """
    h = timedelta(weeks=horizon)
    s = Score()
    for k, ts in truth.items():
        for t in ts:
            s.n_truth += 1
            early = [x for x in signal.get(k, []) if t - h <= x <= t]
            if early:
                first = min(early)
                s.n_caught += 1
                s.leads_days.append((t - first).days)
                s.caught.append((k, t, first))
            else:
                s.missed.append((k, t))

    def judgeable(k: str, start: date) -> bool:
        ws = weeks.get(k, [])
        if not ws or start < ws[0] or start + h > ws[-1]:
            return False
        d = start
        while d <= start + h:
            if d in blocked:
                return False
            d += timedelta(weeks=1)
        return True

    hit_weeks = total_weeks = 0
    for k in weeks:
        ts = truth.get(k, [])
        for w in weeks[k]:
            if judgeable(k, w):
                total_weeks += 1
                hit_weeks += any(w <= t <= w + h for t in ts)
        for x in signal.get(k, []):
            if not judgeable(k, x):
                continue
            s.n_signal += 1
            if any(x <= t <= x + h for t in ts):
                s.n_signal_hit += 1
            else:
                s.false_alarms.append((k, x))
    s.chance = hit_weeks / total_weeks if total_weeks else 0.0
    return s
