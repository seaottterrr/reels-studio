"""Captions added in the review page. The page shows the very picture drawn here, so preview = result.
One caption: {text, style, size, color, x, y, start, end, fx, font?}. font = a file from fonts.py, missing = the style's own. size = px on a 1080-wide frame, x/y = centre (0..1), end None = to the end."""
import os, re
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import fonts

FONTS = fonts.DIR
# style: (latin font, font for text with Hangul, all caps, box behind each line)
STYLES = {"serif": ("InstrumentSerif-Regular.ttf", "GowunBatang-Bold.ttf", 0, 0), "sans": ("Pretendard-SemiBold.otf", "Pretendard-SemiBold.otf", 0, 0),
          "bold": ("Pretendard-Black.otf", "Pretendard-Black.otf", 0, 0), "box": ("Pretendard-Bold.otf", "Pretendard-Bold.otf", 0, 1),
          "anton": ("Anton-Regular.ttf", "Pretendard-Black.otf", 1, 0), "hand": ("ShadowsIntoLight.ttf", "NanumPenScript-Regular.ttf", 0, 0)}
ITALIC = "InstrumentSerif-Italic.ttf"; FX = ("none", "fade", "pop"); WIDE = 940


def clean(s):
    """Checked copy of one caption. ValueError when it has no text."""
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️‍]", "", str(s.get("text", "")))      # these fonts have no emoji
    text = "\n".join(re.sub(r"[ \t]+", " ", l).strip() for l in text.strip().split("\n")[:8])[:300]
    if not text.strip("* \n"): raise ValueError("text")
    num = lambda k, d, lo, hi: min(max(float(s.get(k) if s.get(k) is not None else d), lo), hi)
    color = str(s.get("color", "")); start = round(num("start", 0, 0, 36000), 2); end = None if s.get("end") is None else round(num("end", 0, 0, 36000), 2)
    if end is not None and end <= start + .1: end = round(start + 1, 2)
    return {"text": text, "style": s.get("style") if s.get("style") in STYLES else "sans", "size": round(num("size", 56, 20, 260)), "color": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "#ffffff",
            "x": round(num("x", .5, 0, 1), 4), "y": round(num("y", .3, 0, 1), 4), "start": start, "end": end, "fx": s.get("fx") if s.get("fx") in FX else "none",
            **({"font": s["font"]} if fonts.have(s.get("font")) else {})}


def draw(s):
    """The caption alone, cropped, on a 1080-wide scale."""
    latin, hangul, caps, box = STYLES[s["style"]]; ko = bool(re.search("[ㄱ-힣]", s["text"])); size = s["size"]
    name = s["font"] if s.get("font") and fonts.fits(s["font"], s["text"]) else hangul if ko else latin
    reg = ImageFont.truetype(f"{FONTS}/{name}", size); ita = ImageFont.truetype(f"{FONTS}/{ITALIC}", size) if name == "InstrumentSerif-Regular.ttf" else reg
    text = s["text"].upper() if caps else s["text"]; lines = []
    for raw in text.split("\n"):      # *words* = italic in the serif style; long lines wrap
        words, it = [], False
        for part in re.split(r"(\*)", raw):
            if part == "*": it = not it; continue
            words += [(w, it) for w in re.findall(r"\S+\s*|\s+", part)]
        cur, wide = [], 0
        for w, i in words:
            n = (ita if i else reg).getlength(w.rstrip())
            if cur and wide + n > WIDE: lines.append(cur); cur, wide = [], 0
            cur.append((w, i)); wide += (ita if i else reg).getlength(w)
        lines.append(cur)
    width = lambda l: sum((ita if i else reg).getlength(w if k < len(l) - 1 else w.rstrip()) for k, (w, i) in enumerate(l))
    asc, desc = reg.getmetrics(); lh = size * (1.42 if box else 1.14 if s["style"] in ("serif", "anton") else 1.24); pad = round(size * .5) + 16
    W, H = round(max(map(width, lines)) + pad * 2), round(lh * (len(lines) - 1) + asc + desc + pad * 2)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im); ink = s["color"]
    if box:
        r, g, b = (int(ink[i:i + 2], 16) for i in (1, 3, 5)); ink = "#111111" if .3 * r + .59 * g + .11 * b > 140 else "#ffffff"
        for k, l in enumerate(lines):
            if not l: continue
            w, y = width(l), pad + k * lh; d.rounded_rectangle(((W - w) / 2 - size * .34, y - size * .1, (W + w) / 2 + size * .34, y + asc + desc + size * .02), size * .24, fill=s["color"])
    for k, l in enumerate(lines):
        x, y = (W - width(l)) / 2, pad + k * lh
        for w, i in l: f = ita if i else reg; d.text((x, y), w, font=f, fill=ink); x += f.getlength(w)
    if not box:      # soft shadow so it reads on bright pictures
        dark = sum(int(ink[i:i + 2], 16) for i in (1, 3, 5)) < 240; blur = max(4, size * .09); a = im.split()[3].filter(ImageFilter.GaussianBlur(blur)).point(lambda v: min(255, int(v * (.5 if dark else 1.15))))
        sh = Image.new("RGBA", im.size, (255, 255, 255, 0) if dark else (0, 0, 0, 0)); sh.putalpha(a); im = Image.alpha_composite(sh, im)
    return im


def place(s, w, h):
    """Picture and top-left corner for a w x h frame."""
    im = draw(s); k = w / 1080
    if k != 1: im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    return im, round(s["x"] * w - im.width / 2), round(s["y"] * h - im.height / 2)
