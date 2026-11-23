"""주 단위 쇼핑 클릭 지수에서 "팔리기 시작한 날"(커머스 반응일)을 찾는다.

개요 4-(1)의 기준점이다. 2026-11-23 규칙 C 로 정했다.

  규칙 C   최근 4주 평균이 작년 같은 시기(앞뒤 4주)의 4주 평균 최고치보다 2배 이상인
           상태가 4주 이상 이어지면, 그 이어짐이 시작된 주를 커머스 반응일로 본다.

왜 이렇게 하나
  작년 같은 시기와 비교  기모, 하프집업처럼 해마다 같은 철에 솟는 계절을 거른다.
                       같은 주 하나와 비교하면 철이 몇 주 일찍 와도 2배가 되어
                       (기모 2022-09, 하프집업 2021-09) 앞뒤 4주의 최고치와 비교한다
  4주 이어짐           와플처럼 들쭉날쭉한 것을 거른다
  그 주 값도 3주 이상   한 주만 크게 튀어도 그 값이 4주 평균에 4주 동안 남아 "4주 이어짐"을
                       통과한다. 그래서 이어진 기간 안에서 그 주 값 자체가 작년 대비 2배를
                       넘은 주가 3주 이상 있어야 한다 (시험이 찾은 허점)
  4주 평균             와플처럼 들쭉날쭉한 잡음을 누른다

자료 이상 구간 빼기
  평소에는 작년보다 2배 뛴 키워드가 전체의 1.4% 쯤이다. 2020-03 부터 2020-10 까지는
  15~21% 가 같은 때 솟았다가 같은 때 뚝 떨어졌다(오버사이즈, 자카드, 코튼, 와이드, 셔링 등).
  서로 관계없는 키워드가 같은 날 시작해 같은 날 끝나는 것은 유행이 아니라 네이버 쪽 자료
  처리의 변화로 본다. 그래서 동시에 뛴 키워드가 ANOMALY_SHARE 를 넘는 주는 "자료 이상
  구간"으로 두고, 그 주와 1년 뒤 그 주를 "작년"으로 삼는 주에서는 반응일을 잡지 않는다.
  (처음에는 작년 대비 배수의 중간값으로 시장 전체 움직임을 빼려 했으나, 영향받은 키워드가
  절반이 안 돼 중간값이 1.16 까지밖에 안 움직여 걸러지지 않았다)

세부 (결과를 보고 조정한다)
  작년 값 하한 1       작년이 0 에 가까우면 작은 움직임도 2배가 된다
  최근 값 하한 15      값은 키워드마다 9년 최댓값을 100 으로 둔 상대값이다. 5 로 두니
                       셔링 2022-04 같은 아주 작은 움직임까지 잡혔다
  (2026-11-23 첫판은 같은 주 비교, 3주, 하한 5 였다. 190개 중 계절과 잡음이 많았다)
  다시 잡기 8주        한 번 잡힌 뒤 조건이 8주 넘게 꺼져야 다음 시작을 새로 잡는다
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

WINDOW = 4        # 평균 낼 주 수
LAG = 52          # 작년 같은 주
RATIO = 2.0       # 작년 대비 배수
PERSIST = 4       # 이어져야 하는 주 수
FLOOR_PREV = 1.0  # 작년 평균 하한
MIN_LEVEL = 15.0  # 최근 평균 하한
RESET = 8         # 다시 잡기까지 꺼져 있어야 하는 주 수
SHIFT = 4         # 작년 같은 시기로 볼 앞뒤 주 수
RAW_WEEKS = 3     # 이어진 기간 안에서 그 주 값이 조건을 넘어야 하는 주 수
ANOMALY_SHARE = 0.10  # 동시에 2배 뛴 키워드 비율이 이 이상이면 자료 이상 구간 (평소 1.4%)


@dataclass
class Onset:
    """커머스 반응 한 번."""
    keyword: str
    week: date        # 이어짐이 시작된 주 (커머스 반응일)
    ratio: float      # 그 주의 작년 대비 배수
    level: float      # 그 주의 최근 4주 평균
    weeks_on: int     # 조건이 이어진 주 수


def fill_weeks(points: dict[date, float]) -> list[tuple[date, float]]:
    """빠진 주를 0 으로 채워 첫 주부터 마지막 주까지 빈틈없는 목록으로 만든다.

    네이버는 클릭이 거의 없던 주를 아예 빼고 준다. 빼고 두면 "52주 전"이 엉뚱한
    주를 가리킨다.
    """
    if not points:
        return []
    start, end = min(points), max(points)
    out, d = [], start
    while d <= end:
        out.append((d, float(points.get(d, 0.0))))
        d += timedelta(days=7)
    return out


def flags(series: list[tuple[date, float]],
          anomaly: set[date] | None = None) -> list[tuple[date, bool, float, float, bool]]:
    """주마다 (주, 4주 평균 조건, 작년 대비 배수, 최근 평균, 그 주 값 조건)을 돌려준다. 작년 자료가 없는 주는 뺀다."""
    vals = [v for _, v in series]
    avg = [None] * len(vals)       # 그 주까지의 4주 평균
    for i in range(WINDOW - 1, len(vals)):
        avg[i] = sum(vals[i - WINDOW + 1: i + 1]) / WINDOW
    out = []
    for i in range(LAG + SHIFT + WINDOW - 1, len(series)):
        now = avg[i]
        # 작년 같은 시기 앞뒤 SHIFT 주의 4주 평균 가운데 가장 높은 값. 앞쪽(i-LAG+SHIFT)도
        # 지금보다 과거라 미래 자료가 섞이지 않는다
        prev = max(avg[i - LAG - SHIFT: i - LAG + SHIFT + 1])
        base = max(prev, FLOOR_PREV)
        ratio = now / base
        raw_ok = vals[i] >= RATIO * base and vals[i] >= MIN_LEVEL
        ok = ratio >= RATIO and now >= MIN_LEVEL
        if anomaly:
            # 이번 주, 또는 비교에 쓴 작년 같은 시기가 자료 이상 구간이면 잡지 않는다
            span = [series[k][0] for k in range(i - LAG - SHIFT - WINDOW + 1, i - LAG + SHIFT + 1)]
            if series[i][0] in anomaly or any(d in anomaly for d in span):
                ok = raw_ok = False
        out.append((series[i][0], ok, ratio, now, raw_ok))
    return out


def anomaly_weeks(points_by_keyword: dict[str, dict[date, float]]) -> set[date]:
    """동시에 작년보다 2배 뛴 키워드 비율이 ANOMALY_SHARE 이상인 주(자료 이상 구간)."""
    hit: dict[date, list[int]] = {}
    for pts in points_by_keyword.values():
        for w, ok, _, _, _ in flags(fill_weeks(pts)):
            c = hit.setdefault(w, [0, 0])
            c[0] += ok
            c[1] += 1
    return {w for w, (a, n) in hit.items() if n >= 20 and a / n >= ANOMALY_SHARE}


def onsets(keyword: str, points: dict[date, float],
           anomaly: set[date] | None = None) -> list[Onset]:
    """키워드 하나의 커머스 반응일 목록. anomaly 를 주면 자료 이상 구간을 뺀다."""
    fl = flags(fill_weeks(points), anomaly)
    found: list[Onset] = []
    i, off_since_last = 0, RESET   # 처음에는 바로 잡을 수 있게
    while i < len(fl):
        if not fl[i][1]:
            off_since_last += 1
            i += 1
            continue
        j = i
        while j < len(fl) and fl[j][1]:
            j += 1
        run = j - i
        raw = sum(1 for f in fl[i:j] if f[4])
        ok = run >= PERSIST and raw >= RAW_WEEKS
        if ok and off_since_last >= RESET:
            w, _, ratio, level, _ = fl[i]
            found.append(Onset(keyword, w, round(ratio, 2), round(level, 1), run))
        if ok:
            off_since_last = 0
        i = j
    return found
