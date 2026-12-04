"""자막·제목 등장 효과 모음 (render.py, 효과 보드가 같이 쓴다).

animate(cv, im, eff, tl, cx, cy, out_a): 등장 후 tl초 지난 im 을 (cx, cy) 가운데에 효과를 넣어 그린다.
out_a 는 사라질 때의 투명도(0~1).
"""
import math
from PIL import Image, ImageFilter

EFFECTS = {   # 이름: (한 줄 설명, 어울리는 룩)
    "none":       ("효과 없이 바로", "깔끔"),
    "fade":       ("부드럽게 나타남", "잔잔, 시네마"),
    "rise":       ("아래에서 살짝 떠오름", "모든 룩"),
    "pop":        ("톡 튀어나옴 (스프링)", "다이어리, 비비드"),
    "wipe":       ("왼쪽부터 써지듯", "다이어리, 손글씨"),
    "typewriter": ("한 글자씩 타자 치듯", "헤드라인, 정보"),
    "flicker":    ("네온 깜빡이며 켜짐", "밤, 파티"),
    "slide":      ("왼쪽에서 미끄러져 들어옴", "헤드라인"),
    "zoom":       ("크게 있다가 제자리로 줌인", "헤드라인, 훅"),
    "bounce":     ("위에서 떨어져 통통 튐", "다이어리, 귀여움"),
    "blur":       ("흐릿하다가 또렷해짐", "잔잔, 시네마"),
    "shake":      ("흔들리며 강조", "절정, 놀람"),
    "drop":       ("위에서 툭 떨어짐", "비비드"),
    "glow":       ("빛이 숨 쉬듯 반짝", "네온, 밤"),
    "stamp":      ("도장 찍듯 쾅", "훅, 강조 한마디"),
    "swing":      ("살랑 흔들리며 자리 잡음", "다이어리, 스티커"),
}


def ease(x): x = min(1, max(0, x)); return 1 - (1 - x) ** 3
def spring(t): return 0.0 if t <= 0 else 1 - math.exp(-t * 10) * math.cos(t * 24)


def place(cv, im, cx, cy, a=1.0, s=1.0, rot=0.0):
    W, H = cv.size
    if s <= 0.02 or a <= 0.01: return
    if abs(s - 1) > 0.005: im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.BILINEAR)
    if abs(rot) > 0.2: im = im.rotate(rot, expand=True, resample=Image.BICUBIC)
    if a < 0.999: im = im.copy(); im.putalpha(im.split()[3].point(lambda v: int(v * a)))
    x, y = int(cx - im.width / 2), int(cy - im.height / 2)
    if x >= W or y >= H or x + im.width <= 0 or y + im.height <= 0: return     # 화면 밖
    if x < 0: im = im.crop((-x, 0, im.width, im.height)); x = 0
    if y < 0: im = im.crop((0, -y, im.width, im.height)); y = 0
    im = im.crop((0, 0, min(im.width, W - x), min(im.height, H - y)))
    if im.width > 0 and im.height > 0: cv.alpha_composite(im, (x, y))


def animate(cv, im, eff, tl, cx, cy, out_a=1.0):
    if tl < 0: return
    if eff == "wipe" or eff == "typewriter":
        r = ease(tl / 0.8) if eff == "wipe" else min(1.0, tl / 0.9)
        if eff == "typewriter": r = math.floor(r * 14) / 14 if r < 1 else 1.0
        w = max(1, int(im.width * r))
        place(cv, im.crop((0, 0, w, im.height)), cx - im.width / 2 + w / 2, cy, out_a)
    elif eff == "rise":
        e = ease(tl / 0.35); place(cv, im, cx, cy + 20 * (1 - e), e * out_a)
    elif eff == "fade":
        place(cv, im, cx, cy, ease(tl / 0.6) * out_a)
    elif eff == "pop":
        place(cv, im, cx, cy, min(1, tl / 0.06) * out_a, max(0.05, spring(tl)))
    elif eff == "flicker":
        fl = 1.0 if tl > 0.35 else (0.25 if int(tl * 20) % 3 == 1 else 1.0)
        place(cv, im, cx, cy, min(1, tl / 0.05) * fl * out_a)
    elif eff == "slide":
        e = ease(tl / 0.4); place(cv, im, cx - 260 * (1 - e), cy, min(1, tl / 0.15) * out_a)
    elif eff == "zoom":
        e = ease(tl / 0.35); place(cv, im, cx, cy, min(1, tl / 0.1) * out_a, 1.35 - 0.35 * e)
    elif eff == "bounce":
        y = -180 * (1 - spring(tl * 0.8)) if tl < 1.2 else 0
        place(cv, im, cx, cy + y, min(1, tl / 0.08) * out_a)
    elif eff == "blur":
        r = max(0.0, 8 * (1 - tl / 0.5))
        place(cv, im.filter(ImageFilter.GaussianBlur(r)) if r > 0.3 else im, cx, cy, ease(tl / 0.5) * out_a)
    elif eff == "shake":
        j = 9 * math.exp(-tl * 4) * math.sin(tl * 60) if tl < 1.2 else 0
        place(cv, im, cx + j, cy, min(1, tl / 0.05) * out_a)
    elif eff == "drop":
        e = ease(tl / 0.3); place(cv, im, cx, cy - 120 * (1 - e), e * out_a)
    elif eff == "glow":
        p = 0.78 + 0.22 * math.sin(tl * 4.5)
        place(cv, im, cx, cy, min(1, tl / 0.2) * p * out_a)
    elif eff == "stamp":
        s = 1.0 + 0.7 * max(0.0, 1 - tl / 0.14) if tl < 0.14 else 1.0 + 0.06 * math.exp(-(tl - 0.14) * 12) * math.cos((tl - 0.14) * 40)
        place(cv, im, cx, cy, min(1, tl / 0.05) * out_a, s, -4)
    elif eff == "swing":
        r = 10 * math.exp(-tl * 3.5) * math.cos(tl * 14)
        place(cv, im, cx, cy, min(1, tl / 0.08) * out_a, 1.0, r)
    else:
        place(cv, im, cx, cy, out_a)
