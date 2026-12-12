"""Style edit: cut pauses and repeated tries from a talking video, then dress it in one of the STYLES. Always writes a NEW file.
The idea (pick the best tries, then a named style) comes from github.com/kurbaitaev/ghost-editor (MIT). None of its code or pictures are used here.
The page preview and the finished file go through the same filter (graph), so they look the same."""
import os, re, io, sys, json, math, random, shutil, hashlib, tempfile, subprocess, threading
from fractions import Fraction
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import feedback as fb, look, apply as ap, subs as sb

HERE = os.path.dirname(os.path.abspath(__file__)); STORE = os.path.join(fb.ROOT, "피드백", "스타일.json")
W, H = 1080, 1920; TITLE = 2.6      # seconds the title stays on styles where the video fills the screen
YELLOW, RED, NAVY, CREAM = "#ffd83d", "#e0262d", "#1b2a57", "#f3ead6"
# box = where the video sits (None = whole screen); n = most words on screen at once when they come from speech
STYLES = {
    "clean": {"name": "깔끔", "say": "말하는 단어에 색", "n": 6}, "news": {"name": "뉴스 자막", "say": "큰 글자, 노란 칸", "n": 4},
    "doc": {"name": "흑백 다큐", "say": "흑백에 빨강 하나", "n": 4}, "steps": {"name": "번호 카드", "say": "줄마다 큰 번호", "n": 99},
    "board": {"name": "화이트보드", "say": "위는 칠판, 아래는 영상", "n": 9, "box": (0, 800, 1080, 1120)}, "paper": {"name": "종이", "say": "종이에 붙인 사진처럼", "n": 9, "box": (140, 400, 800, 940), "tilt": -1.6},
    "swiss": {"name": "포스터", "say": "흰 바탕, 빨강 하나", "n": 9, "box": (60, 470, 960, 940)}, "dots": {"name": "망점 인쇄", "say": "옛날 인쇄물처럼", "n": 9, "box": (48, 48, 984, 1230)},
    "hud": {"name": "홀로그램", "say": "파란 화면과 선", "n": 6}}
POS = {"top": .24, "mid": .5, "low": .72}


def font(name, size): return ImageFont.truetype(f"{sb.FONTS}/{name}", round(size))
def ko(s): return bool(re.search("[ㄱ-힣]", s))
def wipe(s, n=300): return re.sub(r"[ \t]+", " ", re.sub(r"[\U0001F000-\U0001FAFF☀-➿️‍]", "", str(s))).strip()[:n]


def clean(d):
    """Checked copy of what the page sent."""
    st = d.get("style") if d.get("style") in STYLES else "clean"; out = []
    for x in (d.get("lines") or [])[:400]:
        ws = [[str(w[0])[:60], float(w[1]), float(w[2])] for w in (x.get("words") or [])[:200]]
        out.append({"a": max(0, float(x["a"])), "b": max(0, float(x["b"])), "text": wipe(x.get("text", "")), "words": ws, "keep": bool(x.get("keep", True)), "why": str(x.get("why", ""))[:40]})
    return {"style": st, "title": wipe(d.get("title", ""), 80), "typed": str(d.get("typed", ""))[:2000], "pos": d.get("pos") if d.get("pos") in POS else "low" if st != "doc" else "mid", "cut": bool(d.get("cut", True)), "caps": bool(d.get("caps", True)), "lines": out}


# ---------- time ----------
def info(p):
    w, h, r, n = (look.probe(p, "width,height,r_frame_rate,duration").split(",") + ["", "", "", ""])[:4]
    try: f = Fraction(r)
    except (ValueError, ZeroDivisionError): f = Fraction(30)
    try: dur = float(n)
    except ValueError: dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p], capture_output=True, text=True).stdout or 0)
    return {"fps": f if 20 <= f <= 31 else Fraction(30), "dur": dur, "hdr": look.probe(p, "color_transfer").strip(","), "sound": bool(look.probe(p, "index", "a"))}


def pieces(o, dur):
    """Parts of the source that stay, in seconds."""
    ws = [w for x in o["lines"] if x["keep"] for w in x["words"]]; gone = [(x["a"] - .04, x["b"] + .04) for x in o["lines"] if not x["keep"]]
    if ws and o["cut"]:
        out = []
        for _, a, b in ws:
            if out and a - out[-1][1] <= .4: out[-1][1] = max(b, out[-1][1])
            else: out.append([a, b])
        out = [[max(0, a - .1), min(dur, b + .16)] for a, b in out]
    else: out = [[0, dur]]
    for g, h in gone:
        out = [p for a, b in out for p in ([[a, b]] if h <= a or g >= b else [[a, g], [h, b]]) if p[1] - p[0] > .12]
    joined = []
    for a, b in out:
        if joined and a <= joined[-1][1]: joined[-1][1] = max(b, joined[-1][1])
        else: joined.append([a, b])
    return joined


def grid(ps, fps, dur):
    """Same, as frame numbers [first, after last)."""
    top = int(dur * fps); out = [(max(0, round(a * fps)), min(top, round(b * fps))) for a, b in ps]; return [x for x in out if x[1] > x[0]]


def moved(fr, fps):
    """source second -> second in the new file (None when that moment was cut)."""
    def f(t):
        n, at = t * fps, 0
        for a, b in fr:
            if n < a: return None
            if n <= b: return float((at + n - a) / fps)
            at += b - a
    return f


def script(o, fr, fps):
    """[(start, end, words, number of words said, line number)] on the new timeline; a word = (text, marked)."""
    total = float(sum(b - a for a, b in fr) / fps); to = moved(fr, fps); cap = STYLES[o["style"]]["n"]; out = []; spoken = [x for x in o["lines"] if x["words"]]
    mark = lambda t: [(w.replace("*", ""), "*" in w) for w in re.sub(r"\*([^*\n]+)\*", lambda m: " ".join(f"*{w}*" for w in m[1].split()), t).split() if w.replace("*", "")]
    if not spoken:
        ls = [mark(l) for l in wipe_lines(o["typed"])]; ls = [l for l in ls if l]
        return [(total * i / len(ls), total * (i + 1) / len(ls), l, None, i + 1) for i, l in enumerate(ls)]
    k = 0
    for x in spoken:
        if not x["keep"]: continue
        k += 1; toks = mark(x["text"])
        if not toks: continue
        if len(toks) == len(x["words"]): tm = [(w[1], w[2]) for w in x["words"]]
        else:      # the text was changed: spread the new words over the same time
            size = [len(t) + 1 for t, _ in toks]; s = sum(size); acc = [sum(size[:i]) for i in range(len(size) + 1)]; tm = [(x["a"] + (x["b"] - x["a"]) * acc[i] / s, x["a"] + (x["b"] - x["a"]) * acc[i + 1] / s) for i in range(len(toks))]
        c = max(1, math.ceil(len(toks) / cap)); n = math.ceil(len(toks) / c)      # even chunks, no lone last word
        for i in range(0, len(toks), n):
            part = toks[i:i + n]; ts = [to(a) if to(a) is not None else to(b) for a, b in tm[i:i + n]]
            for j, t in enumerate(ts):
                if t is not None: out.append([t, None, part, j + 1, k])
    for a, b in zip(out, out[1:]): a[1] = b[0]
    if out: out[-1][1] = total
    return [tuple(x) for x in out if x[1] > x[0]]


def wipe_lines(t): return [wipe(l, 200) for l in t.split("\n") if wipe(l, 200)][:30]


# ---------- drawing ----------
def flow(words, f, wide, lh, align="c"):
    """Wrap words into rows of similar width. -> ([(text, marked, x, y, width)], height); x from the left of a block `wide` across."""
    sp = f.getlength(" ")

    def wrap(room):
        rows, cur, n = [], [], 0
        for t, m in words:
            w = f.getlength(t)
            if cur and n + sp + w > room: rows.append((cur, n)); cur, n = [], 0
            cur.append((t, m, (n + sp if cur else 0), w)); n = cur[-1][2] + w
        return rows + [(cur, n)] if cur else rows
    rows = wrap(wide)
    for k in range(1, 12):      # narrower as long as the number of rows stays: no lone last word
        x = wrap(wide * (1 - k * .05))
        if len(x) > len(rows) or max((n for _, n in x), default=0) > wide: break
        rows = x
    return [(t, m, x + ((wide - n) / 2 if align == "c" else 0), i * lh, w) for i, (r, n) in enumerate(rows) for t, m, x, w in r], lh * len(rows)


def fit(words, name, size, wide, tall, lh=1.2, align="c"):
    """Largest size up to `size` that fits the space."""
    while True:
        f = font(name, size); got, h = flow(words, f, wide, size * lh, align)
        if size <= 30 or (h <= tall and all(x >= -1 and x + w <= wide + 1 for _, _, x, _, w in got)): return f, got, h, size
        size *= .93


def shade(im, blur, k):
    a = im.split()[3].filter(ImageFilter.GaussianBlur(blur)).point(lambda v: min(255, int(v * k))); s = Image.new("RGBA", im.size, (0, 0, 0, 0)); s.putalpha(a); return Image.alpha_composite(s, im)


def words_of(t): return [(w, False) for w in t.split()]


def picture(o, cue, title):
    """Everything written on the screen at one moment, on an empty 1080x1920 sheet. cue = script() entry or None."""
    st = o["style"]; im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im); ws, said, num = (cue[2], cue[3], cue[4]) if cue and o["caps"] else ([], None, 0)
    text = " ".join(w for w, _ in ws) + o["title"]; y0 = POS[o["pos"]] * H; hot = lambda i: ws[i][1] or (said is not None and i == said - 1)
    if st in ("clean", "news", "doc", "hud", "steps"):
        if title and o["title"]:
            n = {"clean": "Pretendard-Bold.otf", "news": "Pretendard-Black.otf", "doc": "Pretendard-Black.otf" if ko(text) else "Anton-Regular.ttf", "hud": "Orbit-Regular.ttf", "steps": "GowunBatang-Bold.ttf" if ko(text) else "InstrumentSerif-Regular.ttf"}[st]
            t = o["title"].upper() if st == "doc" else o["title"]; f, got, h, s = fit(words_of(t), n, {"doc": 150, "steps": 130, "hud": 84}.get(st, 100), 900, 420, 1.16); top = .15 * H if o["pos"] != "top" else .5 * H
            for t, _, x, y, w in got: d.text((90 + x, top + y), t, font=f, fill="white")
        if st == "clean" and ws:
            f, got, h, s = fit(ws, "Pretendard-Bold.otf", 68, 860, 300, 1.28)
            for i, (t, m, x, y, w) in enumerate(got): d.text((110 + x, y0 - h / 2 + y), t, font=f, fill=YELLOW if hot(i) else "white")
        if st == "news" and ws:
            f, got, h, s = fit(ws, "Pretendard-Black.otf", 98, 920, 420, 1.3); a, b = f.getmetrics()
            im = shade(im, 12, 1.3)
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); e = ImageDraw.Draw(lay)
            for i, (t, m, x, y, w) in enumerate(got):
                if not hot(i): e.text((80 + x, y0 - h / 2 + y), t, font=f, fill="white")
            lay = shade(lay, 12, 1.4); e = ImageDraw.Draw(lay)
            for i, (t, m, x, y, w) in enumerate(got):
                if hot(i): e.rectangle((80 + x - s * .1, y0 - h / 2 + y + s * .04, 80 + x + w + s * .1, y0 - h / 2 + y + a + b - s * .06), fill=YELLOW); e.text((80 + x, y0 - h / 2 + y), t, font=f, fill="#111111")
            return Image.alpha_composite(im, lay)
        if st == "doc" and ws and not (title and o["title"]):
            up = [(t.upper(), m) for t, m in ws]; f, got, h, s = fit(up, "Pretendard-Black.otf" if ko(text) else "Anton-Regular.ttf", 130 if ko(text) else 170, 920, 620, 1.16)
            for i, (t, m, x, y, w) in enumerate(got):      # words come up one by one and stay
                if said is None or i < said: d.text((80 + x, y0 - h / 2 + y), t, font=f, fill=RED if m or (said is not None and not any(q for _, q in ws) and i == len(ws) - 1) else "white")
        if st == "hud" and ws:
            f, got, h, s = fit(ws, "Orbit-Regular.ttf", 62, 820, 300, 1.35)
            d.rectangle((100, y0 - h / 2 - 34, 980, y0 + h / 2 + 34), fill=(4, 18, 34, 165), outline="#6fe3ff", width=2)
            for i, (t, m, x, y, w) in enumerate(got): d.text((130 + x, y0 - h / 2 + y), t, font=f, fill="#6fe3ff" if hot(i) else "white", stroke_width=1, stroke_fill="#6fe3ff" if hot(i) else "white")
        if st == "steps" and ws:
            serif = "GowunBatang-Bold.ttf" if ko(text) else "InstrumentSerif-Regular.ttf"; f, got, h, s = fit(ws, serif, 92 if not ko(text) else 74, 880, 460, 1.18, "l"); g = font("InstrumentSerif-Italic.ttf", 380); top = min(max(y0 - (h + 330) / 2, 240), 1560 - h - 330)
            d.text((92, top - 90), str(num), font=g, fill=YELLOW)
            for t, m, x, y, w in got: d.text((100 + x, top + 330 + y), t, font=f, fill=YELLOW if m else "white")
        return im if st == "hud" else shade(im, 14, 1.25)
    if st == "board":
        n = "NanumPenScript-Regular.ttf" if ko(text) else "ShadowsIntoLight.ttf"; top = 250
        if o["title"]:
            f, got, h, s = fit(words_of(o["title"]), n, 84, 900, 110, 1.1, "l")
            for t, _, x, y, w in got: d.text((90 + x, 130 + y), t, font=f, fill="#2557c7")
            top = 290
        if ws:
            f, got, h, s = fit(ws, n, 124, 900, 725 - top, 1.16, "l"); a, b = f.getmetrics(); rnd = random.Random(7)
            for i, (t, m, x, y, w) in enumerate(got):
                if said is not None and i >= said: break
                d.text((90 + x, top + y), t, font=f, fill="#20242c", stroke_width=1 if not ko(text) else 0, stroke_fill="#20242c")
                if m: d.line([(90 + x + w * k / 8, top + y + a * 1.1 + rnd.uniform(-3, 3)) for k in range(9)], fill="#e0262d", width=8, joint="curve")
    if st == "paper":
        n = "GowunBatang-Bold.ttf" if ko(text) else "InstrumentSerif-Regular.ttf"
        if o["title"]:
            f, got, h, s = fit(words_of(o["title"]), n, 120 if not ko(text) else 92, 900, 230, 1.06)
            for t, _, x, y, w in got: d.text((90 + x, 250 - h / 2 + y), t, font=f, fill="#2a2521")
        if ws:
            f, got, h, s = fit(ws, n, 74 if not ko(text) else 58, 860, 190, 1.2); a, b = f.getmetrics()
            for i, (t, m, x, y, w) in enumerate(got):
                if hot(i): d.rectangle((110 + x - 8, 1470 - h / 2 + y + a * .5, 110 + x + w + 8, 1470 - h / 2 + y + a * 1.06), fill="#f7d774")
            for t, m, x, y, w in got: d.text((110 + x, 1470 - h / 2 + y), t, font=f, fill="#2a2521")
    if st == "swiss":
        if o["title"]:
            f, got, h, s = fit(words_of(o["title"]), "Pretendard-Black.otf", 124, 960, 260, 1.02, "l")
            for t, _, x, y, w in got: d.text((56 + x, 420 - h + y), t, font=f, fill="#111111")
        if ws:
            f, got, h, s = fit(ws, "Pretendard-Bold.otf", 60, 900, 190, 1.24, "l")
            for i, (t, m, x, y, w) in enumerate(got): d.text((60 + x, 1442 + y), t, font=f, fill=RED if hot(i) else "#111111")
    if st == "dots":
        y = 1318
        if o["title"]:
            f, got, h, s = fit(words_of(o["title"]), "Pretendard-Black.otf", 58, 984, 70, 1.1, "l")
            for t, _, x, q, w in got: d.text((48 + x, y + q), t, font=f, fill=RED)
            y += 84
        if ws:
            f, got, h, s = fit(ws, "Pretendard-Black.otf", 74, 984, 1570 - y, 1.16, "l")
            for i, (t, m, x, q, w) in enumerate(got): d.text((48 + x, y + q), t, font=f, fill=RED if hot(i) else NAVY)
    return im


def backdrop(st):
    """Page behind the video, for styles with a box."""
    if st == "board":
        im = Image.new("RGB", (W, H), "#fafaf7"); d = ImageDraw.Draw(im); d.rectangle((0, 776, W, 800), fill="#b9bdc2"); d.rectangle((0, 776, W, 780), fill="#e3e5e8"); return im
    if st == "swiss":
        im = Image.new("RGB", (W, H), "#ffffff"); ImageDraw.Draw(im).rectangle((60, 120, 180, 142), fill=RED); return im
    if st == "dots": return Image.new("RGB", (W, H), CREAM)
    rnd = random.Random(3); n = Image.frombytes("L", (270, 480), bytes(rnd.randrange(96, 160) for _ in range(270 * 480))).resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(1.2))      # paper grain
    return Image.merge("RGB", [n.point(lambda v, c=c: max(0, min(255, round(c + (v - 128) * .28)))) for c in (236, 226, 207)])


def front(o):
    """Fixed picture between the video and the words, or None."""
    st = o["style"]; y = POS[o["pos"]]
    if st in ("clean", "steps"):      # darker where the words are
        g = Image.new("L", (1, H)); g.putdata([round((150 if st == "steps" else 95) * max(0, 1 - abs(i / H - y) / (.42 if st == "steps" else .26)) ** 1.2) for i in range(H)]); im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); im.putalpha(g.resize((W, H))); return im
    if st == "hud":
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        for x in range(0, W, 120): d.line((x, 0, x, H), fill=(111, 227, 255, 26), width=1)
        for q in range(0, H, 120): d.line((0, q, W, q), fill=(111, 227, 255, 26), width=1)
        for x, q, a, b in ((50, 210, 1, 1), (1030, 210, -1, 1), (50, 1610, 1, -1), (1030, 1610, -1, -1)): d.line((x + 90 * a, q, x, q, x, q + 90 * b), fill="#6fe3ff", width=5)
        return im
    if st == "paper":      # tape over the top edge of the photo
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); t = Image.new("RGBA", (250, 70), (240, 225, 170, 190)).rotate(3, expand=True, resample=Image.BICUBIC); im.paste(t, (415, 345), t); return im


def hlg(n=33):
    """Phone HDR (HLG) -> normal colours, as a colour table."""
    a, b, c = .17883277, .28466892, .55991073; inv = lambda v: v * v / 3 if v <= .5 else (math.exp((v - c) / a) + b) / 12; out = []
    for bb in range(n):
        for g in range(n):
            for r in range(n):
                R, G, B = (inv(v / (n - 1)) for v in (r, g, bb)); y = .2627 * R + .678 * G + .0593 * B; k = (y ** .2 if y > 0 else 0) / .75      # fitted to how the Mac shows the same clip
                R, G, B = R * k, G * k, B * k; m = max(R, G, B, 1e-6); t = m if m <= .7 else .7 + .3 * (1 - math.exp(-(m - .7) / .3)); R, G, B = (v * t / m for v in (R, G, B))
                q = (1.6605 * R - .5876 * G - .0728 * B, -.1246 * R + 1.1329 * G - .0083 * B, -.0182 * R - .1006 * G + 1.1187 * B); out.append(tuple(min(max(v, 0), 1) ** (1 / 2.4) for v in q))
    return out


def graph(o, inf, d, sel):
    """Writes the fixed pictures into d. -> (extra inputs, filter text ending in [v]). Input 0 = video, 1 = words."""
    st = o["style"]; S = STYLES[st]; x, y, w, h = S.get("box") or (0, 0, W, H); f = [f"fps={inf['fps']}"] + ([sel, f"setpts=N/({inf['fps']})/TB"] if sel else []); focus = {"top": 0, "mid": .5, "low": 1}[o["pos"]] if S.get("box") else .5
    f += [f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={w}:{h}:(iw-ow)/2:(ih-oh)*{focus}"]
    if inf["hdr"] == "arib-std-b67":
        with open(f"{d}/hlg.cube", "w") as c: c.write("LUT_3D_SIZE 33\n" + "\n".join("%.5f %.5f %.5f" % v for v in hlg()))
        f += ["scale=in_color_matrix=bt2020:in_range=tv", "format=gbrp10le", "lut3d=file=hlg.cube:interp=tetrahedral"]
    else: f += ["scale=in_color_matrix=bt709:in_range=tv"]
    f += ["format=gbrp"]
    if st == "doc": f += ["colorchannelmixer=.3:.59:.11:0:.3:.59:.11:0:.3:.59:.11", "curves=all='0/0 .25/.15 .6/.6 1/.97'"]
    if st == "hud": f += ["colorchannelmixer=.18:.32:.1:0:.22:.55:.13:0:.3:.6:.35", "curves=all='0/.02 .5/.4 1/.95'"]
    extra, g = [], []
    def pic(name, im): im.save(f"{d}/{name}.png", compress_level=1); extra.extend(["-loop", "1", "-framerate", str(inf["fps"]), "-i", f"{name}.png"]); return len(extra) // 6 + 1
    if st == "dots":      # dot screen at 45 degrees: a dark spot grows where the picture is dark
        p = 10; tile = Image.new("L", (w, h)); tile.putdata([round(127.5 + 63.7 * (math.cos(2 * math.pi * (i + j) / p / 1.414) + math.cos(2 * math.pi * (i - j) / p / 1.414))) for j in range(h) for i in range(w)]); k = pic("dots", tile)
        a, b = [[int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)] for c in (NAVY, CREAM)]
        f += ["colorchannelmixer=.3:.59:.11:0:.3:.59:.11:0:.3:.59:.11", "curves=all='0/.1 .5/.55 1/.95'"]; g += [f"[0:v]{','.join(f)}[p]", f"[{k}:v]format=gbrp[t]", "[p][t]blend=all_expr='clip((A+B-255)*3.2+128,0,255)':shortest=1," + "curves=" + ":".join(f"{n}='0/{lo:.3f} 1/{hi:.3f}'" for n, lo, hi in zip("rgb", a, b)) + "[v0]"]
    else: g += [f"[0:v]{','.join(f)}[v0]"]
    last = "v0"
    if S.get("box"):
        k = pic("back", backdrop(st)); ov = f"{x}:{y}"
        if S.get("tilt"):
            r = math.radians(S["tilt"]); g += [f"[v0]pad=iw+44:ih+44:22:22:#fffdf8,format=gbrap,pad=iw+4:ih+4:2:2:black@0,rotate={r}:c=none:ow=rotw({r}):oh=roth({r})[vt]"]; last = "vt"; ov = f"{x + w // 2}-w/2:{y + h // 2}-h/2"
        g += [f"[{k}:v]format=gbrp[bk]", f"[bk][{last}]overlay={ov}:format=gbrp:shortest=1[v1]"]; last = "v1"
    fr = front(o)
    if fr: k = pic("front", fr); g += [f"[{k}:v]format=gbrap[fr]", f"[{last}][fr]overlay=format=gbrp:shortest=1[v2]"]; last = "v2"
    g += [f"[1:v]format=gbrap,fps={inf['fps']}[w]", f"[{last}][w]overlay=format=gbrp:eof_action=repeat[v3]", "[v3]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v]"]
    return extra, ";".join(g)


TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
small = threading.Semaphore(3)


def check(inf):
    if inf["hdr"] == "smpte2084": raise RuntimeError("이 영상의 HDR 방식은 아직 바꿀 수 없어요. 편집 앱에서 한 번 내보낸 영상을 써 주세요.")


def preview(file, o, t, width=1080):
    """JPEG of the new video at source second t."""
    p = os.path.realpath(ap.src(file)); inf = info(p); check(inf); fr = grid(pieces(o, inf["dur"]), inf["fps"], inf["dur"]); now = moved(fr, inf["fps"])(t); t = min(max(t, 0), max(0, inf["dur"] - .1))
    cue = next((c for c in script(o, fr, inf["fps"]) if now is not None and c[0] <= now < c[1]), None); full = not STYLES[o["style"]].get("box")
    with small, tempfile.TemporaryDirectory() as d:
        picture(o, cue, not full or (now is not None and now < TITLE)).save(f"{d}/w.png", compress_level=1); extra, g = graph(o, inf, d, None)
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", p, "-i", "w.png", *extra, "-filter_complex", g + f";[v]scale={width}:-2[z]", "-map", "[z]", "-frames:v", "1", "-q:v", "3", "z.jpg"], cwd=d, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        if r.returncode: raise RuntimeError(r.stderr[-300:])
        return open(f"{d}/z.jpg", "rb").read(), now is not None


def target(file, st):
    """A new name that is not taken. Never the source itself."""
    home = fb.ROOT if os.environ.get("REVIEW_SIMPLE") else os.path.join(fb.ROOT, "몽타주"); os.makedirs(home, exist_ok=True); stem = os.path.splitext(os.path.basename(file))[0]; i = 1
    while True:
        n = f"{stem}_{STYLES[st]['name'].replace(' ', '')}{'' if i == 1 else f'_{i}'}.mp4"
        if not os.path.exists(os.path.join(home, n)): return os.path.relpath(os.path.join(home, n), fb.ROOT)
        i += 1


def build(file, o):
    p = os.path.realpath(ap.src(file)); inf = info(p); check(inf); fps = inf["fps"]; fr = grid(pieces(o, inf["dur"]), fps, inf["dur"])
    if not fr: raise RuntimeError("남은 장면이 없어요. 뺀 문장을 다시 넣어 주세요.")
    total = float(sum(b - a for a, b in fr) / fps); cues = script(o, fr, fps); full = not STYLES[o["style"]].get("box"); new = target(file, o["style"]); part = ap.src(new) + ".part"
    cuts = sorted({0., total, *([TITLE] if full and o["title"] and TITLE < total else []), *(x for c in cues for x in c[:2] if 0 <= x < total)}); spoken = any(x["words"] for x in o["lines"])
    with tempfile.TemporaryDirectory() as d:
        try:
            with open(f"{d}/w.txt", "w") as f:
                have = {}
                for a, b in zip(cuts, cuts[1:]):
                    m = (a + b) / 2; c = next((c for c in cues if c[0] <= m < c[1]), None); key = (c and c[2:] and (tuple(c[2]), c[3], c[4]), not full or m < TITLE)
                    if key not in have: have[key] = f"w{len(have)}.png"; picture(o, c, key[1]).save(f"{d}/{have[key]}", compress_level=1)
                    if ap.job.get("stop"): raise ap.Stopped
                    f.write(f"file {have[key]}\nduration {b - a:.5f}\n"); lastpic = have[key]
                f.write(f"file {lastpic}\n")
            sel = "select='" + "+".join(f"between(n,{a},{b - 1})" for a, b in fr) + "'"; extra, g = graph(o, inf, d, sel); au = []
            if inf["sound"]:
                s = [f"[0:a]atrim={float(a / fps):.5f}:{float(b / fps):.5f},asetpts=PTS-STARTPTS,afade=in:d=0.012,afade=out:st={max(0, float((b - a) / fps) - .012):.5f}:d=0.012[a{i}]" for i, (a, b) in enumerate(fr)]
                g += ";" + ";".join(s) + ";" + "".join(f"[a{i}]" for i in range(len(fr))) + f"concat=n={len(fr)}:v=0:a=1" + (",loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000" if spoken else "") + "[a]"; au = ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
            ap.job["step"] = "영상 만드는 중"; seen = lambda l: l.startswith("out_time_us=") and l[12:].strip().isdigit() and ap.job.update(step=f"영상 만드는 중 {min(99, int(int(l[12:]) / 1e4 / total))}%,")
            ap.sh(["ffmpeg", "-v", "error", "-nostats", "-progress", "pipe:1", "-y", "-i", p, "-f", "concat", "-safe", "0", "-i", "w.txt", *extra, "-filter_complex", g, "-map", "[v]", *au, "-t", f"{total:.5f}", "-c:v", "libx264", "-crf", "14", "-preset", "medium", *TAGS, "-movflags", "+faststart", "-f", "mp4", part], cwd=d, on_line=seen)
            os.replace(part, ap.src(new))
        finally:
            if os.path.exists(part): os.remove(part)
    return new, inf["dur"], total


# ---------- jobs ----------
def saved(file): return ap.jload(STORE, {}).get(file)
def keep(file, o): d = ap.jload(STORE, {}); d[file] = o; ap.jsave(STORE, d)


def listen(file):
    def body(_):
        got = []
        try: ap.sh([sys.executable, f"{HERE}/talk.py", ap.src(file)], on_line=lambda l: got.append(l) if l.startswith("JSON:") else None)
        except RuntimeError as e:
            if "exit 3" in str(e): raise RuntimeError("말을 받아쓰는 도구(faster-whisper)가 아직 없어요. 대화창에서 \"받아쓰기 도구 설치해줘\"라고 말해 주세요. 글을 직접 써서 만드는 것은 지금도 돼요.")
            raise
        r = json.loads(got[-1][5:]); o = clean({**(saved(file) or {}), "lines": r["lines"]}); o["heard"] = True; keep(file, o); ap.job["count"] = len(r["lines"])
    return ap.run_job(file, "listen", "말 받아쓰는 중", body, keep=False)


def start(file, o):
    def body(_):
        new, a, b = build(file, o); ap.job.update(made=new, text=f"{a:.1f}초 → {b:.1f}초")
    keep(file, {**o, "heard": bool((saved(file) or {}).get("heard"))}); return ap.run_job(file, "style", "글자 그리는 중", body, keep=False)
