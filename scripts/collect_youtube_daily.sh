#!/usr/bin/env bash
# 유튜브 업로드 수를 하루 한도까지 받는다. launchd 가 매일 17:30 에 부른다.
#
#   수동 실행   bash scripts/collect_youtube_daily.sh
#   로그        tail -f data/youtube.log
#
# 검색 한도는 하루 100번이고 미국 서부 자정(한국 16~17시)에 초기화된다. 그래서
# 초기화 직후에 돈다. 받은 블록은 DB 에 남고 다시 받지 않으므로 몇 번을 돌려도 된다.
# 받은 자료는 스냅샷 CSV 로 내보낸다. 22시 일일 수집(collect_and_push.sh)이
# data/snapshots 를 커밋해 올릴 때 같이 올라간다.
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
PY=./.venv/bin/python
LOG="$REPO/data/youtube.log"
say() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }

say "시작"
$PY scripts/collect_youtube_history.py --limit 100 2>&1 | tail -3 | sed 's/^/    /' >> "$LOG"
$PY scripts/export_snapshots.py youtube 2>&1 | tail -1 | sed 's/^/    /' >> "$LOG"
say "끝"
