#!/bin/bash
# 릴스·쇼츠 자막 폰트 받기 (전부 무료 OFL, Google Fonts 공식 저장소)
# 사용: bash fonts.sh  →  ~/.claude/skills/reels-kit/assets/fonts 와 ~/Library/Fonts 에 넣는다
set -u
D="$HOME/.claude/skills/reels-kit/assets/fonts"; mkdir -p "$D"
B="https://raw.githubusercontent.com/google/fonts/main/ofl"
get() {  # $1 = ofl 경로, $2 = 저장 이름
  [ -s "$D/$2" ] && return
  curl -sfL -o "$D/$2" "$B/$1" && echo "  받음 $2" || echo "  실패 $2"
}
echo "폰트 받는 중..."
get nanumpenscript/NanumPenScript-Regular.ttf NanumPenScript-Regular.ttf
get gaegu/Gaegu-Bold.ttf Gaegu-Bold.ttf
get eastseadokdo/EastSeaDokdo-Regular.ttf EastSeaDokdo-Regular.ttf
get singleday/SingleDay-Regular.ttf SingleDay-Regular.ttf
get nanumbrushscript/NanumBrushScript-Regular.ttf NanumBrushScript-Regular.ttf
get cutefont/CuteFont-Regular.ttf CuteFont-Regular.ttf
get gowunbatang/GowunBatang-Bold.ttf GowunBatang-Bold.ttf
get orbit/Orbit-Regular.ttf Orbit-Regular.ttf
get himelody/HiMelody-Regular.ttf HiMelody-Regular.ttf
get gamjaflower/GamjaFlower-Regular.ttf GamjaFlower-Regular.ttf
get poorstory/PoorStory-Regular.ttf PoorStory-Regular.ttf
get yeonsung/YeonSung-Regular.ttf YeonSung-Regular.ttf
get kiranghaerang/KirangHaerang-Regular.ttf KirangHaerang-Regular.ttf
get dokdo/Dokdo-Regular.ttf Dokdo-Regular.ttf
get songmyung/SongMyung-Regular.ttf SongMyung-Regular.ttf
get nanummyeongjo/NanumMyeongjo-Regular.ttf NanumMyeongjo-Regular.ttf
get nanummyeongjo/NanumMyeongjo-Bold.ttf NanumMyeongjo-Bold.ttf
get diphylleia/Diphylleia-Regular.ttf Diphylleia-Regular.ttf
get grandifloraone/GrandifloraOne-Regular.ttf GrandifloraOne-Regular.ttf
get dongle/Dongle-Regular.ttf Dongle-Regular.ttf
get jua/Jua-Regular.ttf Jua-Regular.ttf
get gowundodum/GowunDodum-Regular.ttf GowunDodum-Regular.ttf
get instrumentserif/InstrumentSerif-Regular.ttf InstrumentSerif-Regular.ttf
get instrumentserif/InstrumentSerif-Italic.ttf InstrumentSerif-Italic.ttf
get gugi/Gugi-Regular.ttf Gugi-Regular.ttf
get stylish/Stylish-Regular.ttf Stylish-Regular.ttf
get "hahmlet/Hahmlet%5Bwght%5D.ttf" Hahmlet.ttf
get "caveat/Caveat%5Bwght%5D.ttf" Caveat.ttf
get anton/Anton-Regular.ttf Anton-Regular.ttf
get shadowsintolight/ShadowsIntoLight.ttf ShadowsIntoLight.ttf
B="https://raw.githubusercontent.com/orioncactus/pretendard/main/packages/pretendard/dist/public/static"
for w in SemiBold Bold Black; do get Pretendard-$w.otf Pretendard-$w.otf; done
mkdir -p "$HOME/Library/Fonts" 2>/dev/null && cp -n "$D"/*.ttf "$HOME/Library/Fonts/" 2>/dev/null
echo "폰트 $(ls "$D" | wc -l | tr -d ' ')개 준비됨: $D"
[ -s "$D/SeoulHangangB.ttf" ] || echo "  (선택) 서울한강체 B: https://www.seoul.go.kr/seoul/font.do 에서 받아 SeoulHangangB.ttf 로 넣기. 없으면 프리텐다드로 대신"
[ -s "$D/MuseumClassic-Bold.otf" ] || echo "  (선택) 국립박물관문화재단 클래식 B: https://www.sandollcloud.com/free-font/16062/MuseumClassic 에서 받아 MuseumClassic-Bold.otf 로 넣기. 없으면 프리텐다드로 대신"
