#!/bin/bash
# 인스타 예약 게시용 타이머: 15분마다 post.py --go (승인된 편만, 시각이 된 것만 올림).
# 맥이 잠자면 늦게 올라가요. 늘 켜진 맥미니에 까는 게 좋아요. 끄기: ./install_timer.sh off
set -e
L=~/Library/LaunchAgents/com.reels-poster.plist
if [ "$1" = "off" ]; then launchctl unload "$L" 2>/dev/null; rm -f "$L"; echo "타이머 껐어요"; exit 0; fi
PY=$(command -v python3); S="$(cd "$(dirname "$0")" && pwd)/scripts/post.py"
mkdir -p ~/Desktop/릴스/_게시
cat > "$L" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.reels-poster</string>
<key>ProgramArguments</key><array><string>$PY</string><string>$S</string><string>--go</string></array>
<key>StartInterval</key><integer>900</integer>
<key>StandardOutPath</key><string>$HOME/Desktop/릴스/_게시/timer.log</string>
<key>StandardErrorPath</key><string>$HOME/Desktop/릴스/_게시/timer.log</string>
</dict></plist>
P
launchctl unload "$L" 2>/dev/null || true; launchctl load "$L"; echo "타이머 켰어요 (15분마다)"
