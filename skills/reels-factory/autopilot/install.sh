#!/bin/bash
# 릴스 공장 무인 설치 (맥미니에서 한 번 실행)
#   bash "~/Library/Mobile Documents/com~apple~CloudDocs/릴스공장/0_맥미니설치/install.sh"
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
ICLOUD="$HOME/Library/Mobile Documents/com~apple~CloudDocs"
BASE="$ICLOUD/릴스공장"
HOME_DIR="$HOME/릴스공장"
SK="$HOME/.claude/skills"
LABEL="com.reelsfactory.autopilot"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
ok(){ printf "  \033[32m✓\033[0m %s\n" "$1"; }
no(){ printf "  \033[31m✗\033[0m %s\n" "$1"; }

echo "== 1. 필요한 프로그램 =="
if ! command -v brew >/dev/null && [ ! -x /opt/homebrew/bin/brew ]; then
  no "Homebrew 없음. 아래를 먼저 실행한 뒤 이 설치를 다시 하세요:"
  echo '     /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
  exit 1
fi
eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null || brew shellenv)"
command -v ffmpeg >/dev/null || brew install ffmpeg
command -v python3 >/dev/null || brew install python
ok "ffmpeg, python3"
if [ ! -x "$HOME_DIR/venv/bin/python3" ]; then
  mkdir -p "$HOME_DIR"; python3 -m venv "$HOME_DIR/venv"
fi
"$HOME_DIR/venv/bin/python3" -m pip install -q --upgrade pip numpy pillow opencv-python-headless faster-whisper
ok "파이썬 부품 (numpy, pillow, opencv, faster-whisper)"

echo "== 2. 편집 키트 =="
mkdir -p "$SK"
if [ -f "$HERE/skills.tgz" ]; then tar -xzf "$HERE/skills.tgz" -C "$SK"; fi
[ -f "$SK/reels-factory/scripts/autopilot.py" ] && [ -f "$SK/youtube-factory/scripts/yt_plan.py" ] && ok "reels-kit, reels-factory, youtube-factory 설치됨" || { no "키트 파일 없음 (skills.tgz)"; exit 1; }

echo "== 3. 폴더 =="
mkdir -p "$BASE/1_여기에영상넣기" "$BASE/2_레퍼런스" "$BASE/3_완성릴스" "$BASE/4_유튜브영상넣기" "$BASE/5_유튜브완성" "$BASE/6_정리하기" "$HOME_DIR/작업" "$HOME_DIR/유튜브완성"
for L in 다이어리 잔잔 헤드라인 시네마 비비드 스플릿토크 사진일기 문장노트; do mkdir -p "$BASE/1_여기에영상넣기/$L"; done
ok "iCloud Drive/릴스공장/ 1_여기에영상넣기(+룩 폴더 8개), 2_레퍼런스, 3_완성릴스, 4_유튜브영상넣기, 5_유튜브완성, 6_정리하기"
if [ -f "$HOME_DIR/config.json" ] && ! grep -q '"jobs"' "$HOME_DIR/config.json"; then
  mv "$HOME_DIR/config.json" "$HOME_DIR/config.old.json"; ok "예전 설정을 config.old.json 으로 옮기고 새 형식으로 만듦"
fi
if [ ! -f "$HOME_DIR/config.json" ]; then
  MODE=auto; { command -v claude >/dev/null || [ -x "$HOME/.local/bin/claude" ]; } && MODE=claude
  cat > "$HOME_DIR/config.json" <<EOF
{
 "refdir": "$BASE/2_레퍼런스",
 "work": "$HOME_DIR/작업",
 "mode": "$MODE",
 "whisper_model": "medium",
 "approve_first": false,
 "jobs": [
  {"kind": "reels", "inbox": "$BASE/1_여기에영상넣기", "outbox": "$BASE/3_완성릴스", "default_look": "다이어리", "quiet_minutes": 15, "min_clips": 5},
  {"kind": "youtube", "inbox": "$BASE/4_유튜브영상넣기", "outbox": "$BASE/5_유튜브완성", "shorts_look": "헤드라인", "quiet_minutes": 30, "min_clips": 1, "main_to_icloud": false, "main_dir": "$HOME_DIR/유튜브완성"},
  {"kind": "sort", "inbox": "$BASE/6_정리하기", "quiet_minutes": 10, "min_clips": 1}
 ]
}
EOF
fi
ok "설정: $HOME_DIR/config.json"

echo "== 4. 자동 실행 등록 (5분마다 + 폴더가 바뀔 때) =="
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
 <key>Label</key><string>$LABEL</string>
 <key>ProgramArguments</key><array>
  <string>$HOME_DIR/venv/bin/python3</string>
  <string>$SK/reels-factory/scripts/autopilot.py</string>
  <string>$HOME_DIR/config.json</string>
 </array>
 <key>StartInterval</key><integer>300</integer>
 <key>WatchPaths</key><array><string>$BASE/1_여기에영상넣기</string><string>$BASE/4_유튜브영상넣기</string><string>$BASE/6_정리하기</string><string>$BASE/3_완성릴스</string></array>
 <key>RunAtLoad</key><true/>
 <key>EnvironmentVariables</key><dict>
  <key>PATH</key><string>$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  <key>LANG</key><string>ko_KR.UTF-8</string>
 </dict>
 <key>StandardOutPath</key><string>$HOME_DIR/autopilot.log</string>
 <key>StandardErrorPath</key><string>$HOME_DIR/autopilot.log</string>
 <key>Nice</key><integer>5</integer>
</dict></plist>
EOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
ok "등록됨 ($LABEL)"

echo
echo "  ※ 곧 'python3 이(가) iCloud Drive의 파일에 접근하려고 합니다' 창이 뜹니다. '허용'을 눌러야 자동으로 돌아갑니다."
echo "    (안 뜨거나 '허용 안 함'을 눌렀다면: 시스템 설정 > 개인정보 보호 및 보안 > 파일 및 폴더 에서 python3 의 iCloud Drive 를 켜세요)"
sleep 8
echo "== 5. 확인 =="
if command -v claude >/dev/null || [ -x "$HOME/.local/bin/claude" ]; then
  ok "Claude Code 있음 → Claude 모드 (장면을 보고 자막을 씀)"
else
  no "Claude Code 없음 → 지금은 자동 모드(정해진 문구)로 만듭니다."
  echo "     Claude 모드를 쓰려면: curl -fsSL https://claude.ai/install.sh | bash  그 다음  claude  (로그인)"
  echo "     그리고 $HOME_DIR/config.json 의 \"mode\" 를 \"claude\" 로 바꾸세요."
fi
echo
echo "남은 일 (관리자 암호가 필요해서 직접 실행):"
echo "  sudo pmset -a sleep 0 disksleep 0 autorestart 1 womp 1"
echo "그리고 시스템 설정 > 일반 > 공유 > '화면 공유' 켜기, 사용자 및 그룹 > 자동 로그인 켜기."
echo "이제 폰에서 영상을 'iCloud Drive/릴스공장/1_여기에영상넣기' (또는 그 안의 룩 폴더) 에 넣으면 릴스,"
echo "'4_유튜브영상넣기' 에 넣으면 유튜브 본편+쇼츠, '6_정리하기' 에 넣으면 종류별 정리가 됩니다."
echo "처음 받아쓰기 때 음성 인식 모델(약 1.5GB)을 한 번 내려받습니다."
