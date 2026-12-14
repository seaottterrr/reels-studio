"""Typefaces the review page offers. Only files that are really in the fonts folder are shown, so a shared copy with fewer fonts still works."""
import os, re

DIR = os.environ.get("REVIEW_FONTS") or os.path.expanduser("~/.claude/skills/reels-kit/assets/fonts")
# file: (name on the page, group, has Hangul)
ALL = {
    "Pretendard-SemiBold.otf": ("프리텐다드", "깔끔한 고딕", 1), "Pretendard-Bold.otf": ("프리텐다드 굵게", "깔끔한 고딕", 1), "Pretendard-Black.otf": ("프리텐다드 아주 굵게", "깔끔한 고딕", 1),
    "GowunDodum-Regular.ttf": ("고운돋움", "깔끔한 고딕", 1), "Orbit-Regular.ttf": ("오르빗", "깔끔한 고딕", 1), "SeoulHangangB.ttf": ("서울한강", "깔끔한 고딕", 1),
    "InstrumentSerif-Regular.ttf": ("인스트루먼트 세리프", "명조·세리프", 0), "InstrumentSerif-Italic.ttf": ("인스트루먼트 기울임", "명조·세리프", 0), "GowunBatang-Bold.ttf": ("고운바탕", "명조·세리프", 1),
    "NanumMyeongjo-Regular.ttf": ("나눔명조", "명조·세리프", 1), "NanumMyeongjo-Bold.ttf": ("나눔명조 굵게", "명조·세리프", 1), "Hahmlet.ttf": ("함렛", "명조·세리프", 1), "SongMyung-Regular.ttf": ("송명", "명조·세리프", 1),
    "Diphylleia-Regular.ttf": ("디필레이아", "명조·세리프", 1), "GrandifloraOne-Regular.ttf": ("그란디플로라", "명조·세리프", 1), "MuseumClassic-Bold.otf": ("뮤지엄클래식", "명조·세리프", 1),
    "ShadowsIntoLight.ttf": ("마커 손글씨", "손글씨", 0), "Caveat.ttf": ("카베아트", "손글씨", 0), "NanumPenScript-Regular.ttf": ("나눔펜", "손글씨", 1), "NanumBrushScript-Regular.ttf": ("나눔붓", "손글씨", 1),
    "Gaegu-Bold.ttf": ("개구", "손글씨", 1), "HiMelody-Regular.ttf": ("하이멜로디", "손글씨", 1), "GamjaFlower-Regular.ttf": ("감자꽃", "손글씨", 1), "PoorStory-Regular.ttf": ("서툰이야기", "손글씨", 1),
    "SingleDay-Regular.ttf": ("싱글데이", "손글씨", 1), "EastSeaDokdo-Regular.ttf": ("동해독도", "손글씨", 1), "Dokdo-Regular.ttf": ("독도", "손글씨", 1), "KirangHaerang-Regular.ttf": ("기랑해랑", "손글씨", 1), "YeonSung-Regular.ttf": ("연성", "손글씨", 1),
    "Anton-Regular.ttf": ("안톤", "제목·장식", 0), "Jua-Regular.ttf": ("주아", "제목·장식", 1), "Dongle-Regular.ttf": ("동글", "제목·장식", 1), "CuteFont-Regular.ttf": ("큐트", "제목·장식", 1), "Gugi-Regular.ttf": ("구기", "제목·장식", 1), "Stylish-Regular.ttf": ("스타일리시", "제목·장식", 1)}
KO = re.compile("[ㄱ-ㆎ가-힣]")


def have(f): return isinstance(f, str) and f in ALL and os.path.isfile(os.path.join(DIR, f))
def listing(): return [{"f": f, "name": n, "group": g, "ko": bool(k)} for f, (n, g, k) in ALL.items() if have(f)]
def fits(f, text): return have(f) and (bool(ALL[f][2]) or not KO.search(text))      # a Latin-only face would show Hangul as empty boxes
