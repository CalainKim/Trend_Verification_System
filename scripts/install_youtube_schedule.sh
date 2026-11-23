#!/usr/bin/env bash
# 유튜브 업로드 수 수집을 매일 17:30 에 돌리도록 launchd 에 등록한다.
#
#   설치   bash scripts/install_youtube_schedule.sh
#   해제   launchctl unload ~/Library/LaunchAgents/com.trendsignal.youtube.plist
#   확인   launchctl list | grep trendsignal
#   로그   tail -f data/youtube.log
#
# 29CM 일일 수집, 구글 트렌드 수집과 별개 작업이다. 노트북이 잠들면 건너뛰고
# 깨어난 뒤 놓친 실행을 한 번 따라잡는다.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.trendsignal.youtube.plist"
mkdir -p "$HOME/Library/LaunchAgents"

cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.trendsignal.youtube</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$REPO/scripts/collect_youtube_daily.sh</string>
  </array>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>17</integer><key>Minute</key><integer>30</integer></dict>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>StandardOutPath</key><string>$REPO/data/youtube.out.log</string>
  <key>StandardErrorPath</key><string>$REPO/data/youtube.err.log</string>
</dict>
</plist>
PLISTEOF

launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "등록했다: 매일 17:30 유튜브 수집 ($PLIST)"
launchctl list | grep trendsignal || true
