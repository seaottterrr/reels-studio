#!/bin/bash
# reels-studio 설치.  사용: bash install.sh [reels|shorts|factory|all]
#   reels   = 릴스 키트 (말하는 영상 자동 편집 + 피부 보정)
#   shorts  = 릴스 키트 + 유튜브 쇼츠 키트
#   factory = 릴스 키트 + 웰니스·여행 릴스 공장 + 유튜브 공장 + 게시(reels-poster) (룩, 스타일 레퍼런스, 폰트, 무인 공장)
set -e
WHAT="${1:-all}"
SK="$HOME/.claude/skills"; mkdir -p "$SK"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ok(){ echo "[완료] $*"; }

# 1) 기본 도구 (Mac)
if [ "$(uname)" = "Darwin" ]; then
  command -v brew >/dev/null || { echo "[필요] Homebrew 가 없습니다. https://brew.sh 의 한 줄 명령을 터미널에 붙여 넣어 설치한 뒤 다시 실행하세요."; exit 1; }
  command -v ffmpeg >/dev/null || brew install ffmpeg
  command -v python3 >/dev/null || brew install python
fi
ok "ffmpeg, python3"

# 2) 릴스 키트 (원본 공개 저장소)
if [ ! -d "$SK/reels-kit/.git" ] && [ ! -f "$SK/reels-kit/SKILL.md" ]; then
  git clone -q --depth 1 https://github.com/keun4jang/reels-kit "$SK/reels-kit"
fi
ok "reels-kit"

# 3) 파이썬 부품
PIP="python3 -m pip install -q --upgrade"
$PIP numpy pillow faster-whisper opencv-python-headless 2>/dev/null || $PIP --user numpy pillow faster-whisper opencv-python-headless || \
  $PIP --break-system-packages numpy pillow faster-whisper opencv-python-headless
python3 -m pip install -q mediapipe 2>/dev/null || python3 -m pip install -q --break-system-packages mediapipe 2>/dev/null || echo "[참고] mediapipe 없이도 동작 (입술·눈 화장만 덜 정확)"
python3 "$SK/reels-kit/scripts/setup.py" >/dev/null 2>&1 || true
ok "파이썬 부품"

# 4) 고른 키트 복사
copy(){ rm -rf "$SK/$1"; cp -R "$HERE/skills/$1" "$SK/$1"; ok "$1"; }
case "$WHAT" in
  reels) ;;
  shorts) copy shorts-kit; mkdir -p "$HOME/Desktop/쇼츠" ;;
  factory) copy reels-factory; copy youtube-factory; copy reels-poster ;;
  all) copy shorts-kit; copy reels-factory; copy youtube-factory; copy reels-poster; mkdir -p "$HOME/Desktop/쇼츠" ;;
  *) echo "모르는 선택: $WHAT (reels|shorts|factory|all)"; exit 1 ;;
esac
mkdir -p "$HOME/Desktop/릴스"

# 5) 폰트
[ "$WHAT" = "reels" ] || bash "$HERE/setup/fonts.sh"

echo
echo "설치 끝. Claude Code 를 새로 열고 말하면 됩니다:"
echo "  릴스 키트   : 바탕화면 '릴스' 폴더에 말하는 영상 → \"릴스 만들어줘\" / \"피부 보정해줘\""
[ "$WHAT" = "shorts" -o "$WHAT" = "all" ] && echo "  유튜브 쇼츠 : 바탕화면 '쇼츠/<폴더>' 에 클립 → \"<폴더> 쇼츠 만들어줘\""
[ "$WHAT" = "factory" -o "$WHAT" = "all" ] && echo "  릴스 공장   : '릴스/<폴더>' 에 여행 클립 → \"<폴더>로 사진일기 룩 릴스 만들어줘\", 긴 촬영본 → \"유튜브 영상 만들어줘\""
exit 0
