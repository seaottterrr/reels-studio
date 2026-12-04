"""여러 클립 → 세로 쇼츠(1080x1920) 몽타주. 방콕 릴스 v5 알고리즘을 계획 파일(plan.json)로 일반화한 것.

사용:
  python3 montage.py <plan.json>                 렌더 (완성본은 plan의 out)
  python3 montage.py <plan.json> --still 0.5,12   해당 초의 확인 그림 + 쇼츠 UI 가림 영역 표시 (쇼츠작업/stills/)
  python3 montage.py <plan.json> --still cuts     컷마다 가운데 1장씩

plan.json 형식은 SKILL.md / examples/bangkok_plan.json 참고. 시간은 모두 '완성본 기준 초'.
"""
import json, math, os, shutil, subprocess, sys
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1080, 1920
FD = os.path.expanduser("~/.claude/skills/reels-kit/assets/fonts")
EMOJI_FONT = "/System/Library/Fonts/Apple Color Emoji.ttc"
VEXT = (".mov", ".mp4", ".m4v")
FONTS = {"pen": "NanumPenScript-Regular.ttf", "round": "Gaegu-Bold.ttf", "write": "EastSeaDokdo-Regular.ttf",
         "neon": "SingleDay-Regular.ttf", "date": "CuteFont-Regular.ttf", "brush": "NanumBrushScript-Regular.ttf",
         "bold": "Pretendard-Black.otf", "semi": "Pretendard-SemiBold.otf"}
SIZE = {"pen": 84, "round": 62, "write": 92, "neon": 66, "brush": 96, "bold": 70, "semi": 62, "date": 70}
STROKE = {"pen": 3, "round": 4, "write": 3, "neon": 2, "brush": 3, "bold": 6, "semi": 5, "date": 3}
WEEK = "월화수목금토일"

# 유튜브 쇼츠 화면에서 버튼·제목에 가리는 곳 (1080x1920 기준). 중요한 글자는 이 밖에.
SAFE = {"top": 170, "bottom": 1500, "right_x": 930, "right_y0": 860}


def load(path):
    p = json.load(open(path))
    base = os.path.dirname(os.path.abspath(path))
    src = os.path.expanduser(p["src"])
    if not os.path.isabs(src): src = os.path.normpath(os.path.join(base, src))
    p["src"] = src
    out = os.path.expanduser(p.get("out", f"완성/{os.path.basename(src)}_쇼츠.mp4"))
    p["out"] = out if os.path.isabs(out) else os.path.join(src, out)
    p["work"] = os.path.join(src, "쇼츠작업", os.path.splitext(os.path.basename(p["out"]))[0])
    SIZE.update(p.get("size", {})); STROKE.update(p.get("stroke", {}))
    cuts = []
    for c in p["cuts"]:
        if isinstance(c, (list, tuple)): c = {"clip": c[0], "len": c[1], "at": c[2] if len(c) > 2 else 0.4}
        c["path"] = find_clip(src, str(c["clip"]))
        cuts.append(c)
    p["cuts"] = cuts
    return p


def find_clip(src, key):
    if os.path.isfile(os.path.join(src, key)): return os.path.join(src, key)
    hits = [f for f in os.listdir(src) if f.lower().endswith(VEXT) and key in f]
    if not hits: sys.exit(f"클립을 찾을 수 없음: {key}")
    return os.path.join(src, sorted(hits, key=len)[0])


PROBE_AUDIO = {}


def probe(p):
    o = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags:stream=codec_type",
                                 "-of", "json", p]).decode()
    jj = json.loads(o); j = jj["format"]; tags = j.get("tags", {})
    PROBE_AUDIO[p] = any(st.get("codec_type") == "audio" for st in jj.get("streams", []))
    when = tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time")
    try: dt = datetime.fromisoformat(when[:19]) if when else None
    except Exception: dt = None
    return float(j["duration"]), dt


# ---------------- 그림 그리기 (v5 그대로) ----------------
_fc = {}
def font(style, size):
    k = (style, size)
    if k not in _fc: _fc[k] = ImageFont.truetype(os.path.join(FD, FONTS[style]), size)
    return _fc[k]

EF = ImageFont.truetype(EMOJI_FONT, 160)
def is_emoji(ch):
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF

def emoji_img(ch, h):
    im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10, 10), ch, font=EF, embedded_color=True)
    bb = im.getbbox()
    if not bb: return Image.new("RGBA", (1, max(1, int(h))), (0, 0, 0, 0))
    im = im.crop(bb); s = h / im.height
    return im.resize((max(1, int(im.width * s)), max(1, int(h))), Image.LANCZOS)

def text_img(text, f, fill, stroke=0, stroke_fill=None, emoji_h=None):
    runs, cur = [], ""
    for ch in text:
        if ch in "️‍": continue
        if is_emoji(ch):
            if cur: runs.append(("t", cur)); cur = ""
            runs.append(("e", ch))
        else: cur += ch
    if cur: runs.append(("t", cur))
    asc, desc = f.getmetrics()
    Hh = asc + desc + stroke * 2
    eh = emoji_h or int(f.size * 0.62)
    parts = []
    for kind, s in runs:
        if kind == "t":
            w = int(f.getlength(s)) + stroke * 2 + 2
            im = Image.new("RGBA", (w, Hh), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((stroke, stroke), s, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
            parts.append(im)
        else:
            e = emoji_img(s, eh); im = Image.new("RGBA", (e.width + 6, Hh), (0, 0, 0, 0))
            im.alpha_composite(e, (3, int(asc * 0.98 - eh * 0.82) + stroke)); parts.append(im)
    Wd = sum(q.width for q in parts)
    out = Image.new("RGBA", (max(1, Wd), Hh), (0, 0, 0, 0)); x = 0
    for q in parts: out.alpha_composite(q, (x, 0)); x += q.width
    bb = out.getbbox() or (0, 0, 1, 1)
    return out.crop((0, max(0, bb[1] - 4), out.width, min(out.height, bb[3] + 4)))

def soft_shadow(im, alpha=110, blur=6, off=4):
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0)); sh.paste((0, 0, 0, alpha), (0, 0), im.split()[3])
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    out = Image.new("RGBA", (im.width + 20, im.height + 20), (0, 0, 0, 0))
    out.alpha_composite(sh, (10, 10 + off)); out.alpha_composite(im, (10, 10)); return out

def neon_glow(im, color, r=10):
    glow = Image.new("RGBA", im.size, (0, 0, 0, 0)); glow.paste(color, (0, 0), im.split()[3])
    pad = r * 3
    out = Image.new("RGBA", (im.width + pad * 2, im.height + pad * 2), (0, 0, 0, 0))
    g = Image.new("RGBA", out.size, (0, 0, 0, 0)); g.alpha_composite(glow, (pad, pad))
    g1 = g.filter(ImageFilter.GaussianBlur(r)); g2 = g.filter(ImageFilter.GaussianBlur(r * 0.4))
    out.alpha_composite(g1); out.alpha_composite(g1); out.alpha_composite(g2); out.alpha_composite(im, (pad, pad))
    return out

def main_line(style, text, color, accent, box=None):
    f = font(style, SIZE[style])
    if style == "neon":
        return neon_glow(text_img(text, f, color, STROKE["neon"], accent), accent, 9)
    if box:  # 흰 박스/색 박스 자막
        t = text_img(text, f, color)
        pw, ph = t.width + 44, t.height + 22
        im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=18, fill=box)
        im.alpha_composite(t, (22, 11)); return soft_shadow(im, 90, 6, 3)
    return soft_shadow(text_img(text, f, color, STROKE[style], accent), 120, 5, 3)

def sticker(kind, text, color, rot):
    if kind == "emoji":
        im = soft_shadow(emoji_img(text, 110), 90, 6, 4)
    elif kind == "tag":
        t = text_img(text, font("round", 50), color)
        pw, ph = t.width + 48, t.height + 26
        im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=ph // 2, fill="white")
        im.alpha_composite(t, (24, 13)); im = soft_shadow(im, 90, 7, 4)
    elif kind == "neontag":
        im = neon_glow(text_img(text, font("neon", 54), "#FFFFFF", 2, color), color, 9)
    else:  # note
        im = soft_shadow(text_img(text, font("round", 50), color, 4, "white"), 90, 5, 3)
    return im.rotate(rot, expand=True, resample=Image.BICUBIC)

def ease(x): x = min(1, max(0, x)); return 1 - (1 - x) ** 3
def spring(t):
    if t <= 0: return 0.0
    return 1 - math.exp(-t * 10) * math.cos(t * 24)

def place(canvas, im, cx, cy, a=1.0, s=1.0):
    if s <= 0.02 or a <= 0.01: return
    if abs(s - 1) > 0.005: im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.BILINEAR)
    if a < 0.999: im = im.copy(); im.putalpha(im.split()[3].point(lambda v: int(v * a)))
    x, y = int(cx - im.width / 2), int(cy - im.height / 2)
    if x < 0: im = im.crop((-x, 0, im.width, im.height)); x = 0
    if y < 0: im = im.crop((0, -y, im.width, im.height)); y = 0
    im = im.crop((0, 0, min(im.width, W - x), min(im.height, H - y)))
    if im.width > 0 and im.height > 0: canvas.alpha_composite(im, (x, y))


# ---------------- 계획 → 그림 준비 ----------------
def prepare(p):
    for c in p["cuts"]:
        c["dur"], c["dt"] = probe(c["path"])
    t = 0.0
    for c in p["cuts"]:
        c["t0"], c["t1"] = t, t + c["len"]; t += c["len"]
    p["total"] = t
    mains = []
    for m in p.get("main", []):
        style = m.get("style", "pen")
        imgs = [(main_line(style, txt, m.get("color", "#FFFFFF"), m.get("stroke", "#1b1b1b"), m.get("box")), d)
                for txt, d in m["lines"]]
        scale = min(1.0, 900 / max(i.width for i, _ in imgs))
        if scale < 1: imgs = [(i.resize((int(i.width * scale), int(i.height * scale)), Image.LANCZOS), d) for i, d in imgs]
        mains.append((m["s"], m["e"], m.get("fx", "rise"), imgs, m.get("y", p.get("main_y", 1300))))
    stks = [(s["s"], s["e"], s["x"], s["y"], sticker(s.get("kind", "note"), s["text"], s.get("color", "#FF5FA2"), s.get("rot", 0)))
            for s in p.get("stickers", [])]
    # 다이어리 날짜 (촬영 날짜 자동)
    dcfg = p.get("date")
    dates = {}
    if dcfg:
        days = sorted({c["dt"].date() for c in p["cuts"] if c["dt"]})
        for c in p["cuts"]:
            d = c["dt"].date() if c["dt"] else None
            c["day"] = d
            if d and d not in dates:
                n = days.index(d) + 1
                l1 = dcfg.get("line1", "{y}.{m:02d}.{d:02d} ({w})").format(y=d.year, m=d.month, d=d.day, w=WEEK[d.weekday()], n=n)
                l2 = dcfg.get("line2", "day {n}").format(y=d.year, m=d.month, d=d.day, w=WEEK[d.weekday()], n=n)
                im = text_img(l1, font("date", 58), "#FFFFFF", 3, "#222222")
                parts = [im]
                if l2: parts.append(text_img(l2, font("date", 44), dcfg.get("color", "#FFE033"), 3, "#222222"))
                cv = Image.new("RGBA", (max(q.width for q in parts) + 4, sum(q.height for q in parts) + 4), (0, 0, 0, 0))
                yy = 0
                for q in parts: cv.alpha_composite(q, (0, yy)); yy += q.height + 2
                dates[d] = soft_shadow(cv, 90, 4, 2)
    # 첫 장면 훅 (선택): 큰 제목
    hook = None
    if p.get("hook"):
        h = p["hook"]
        st = h.get("style", "bold"); keep = SIZE[st]; SIZE[st] = h.get("size", 104)
        hook = (h.get("s", 0), h.get("e", 1.5), [main_line(h.get("style", "bold"), txt, h.get("color", "#FFFFFF"),
                                                        h.get("stroke", "#000000"), h.get("box")) for txt in h["lines"]], h.get("y", 620))
        SIZE[st] = keep
    return mains, stks, dates, hook


def frame_overlay(p, t, mains, stks, dates, hook, state):
    cv = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dcfg = p.get("date") or {}
    for c in p["cuts"]:
        if c["t0"] <= t < c["t1"] and c.get("day") in dates:
            d = c["day"]
            if d != state.get("day"): state["since"] = t; state["day"] = d
            dt = t - state["since"]; di = dates[d]
            place(cv, di, dcfg.get("x", 70) + di.width / 2, dcfg.get("y", 200) + di.height / 2,
                  min(1, dt / 0.15), 0.85 + 0.15 * ease(dt / 0.25))
    if hook and hook[0] <= t < hook[1]:
        tl = t - hook[0]; out_a = min(1, (hook[1] - t) / 0.15)
        lh = max(i.height for i in hook[2]) * 0.92; n = len(hook[2])
        for li, im in enumerate(hook[2]):
            place(cv, im, W / 2, hook[3] + (li - (n - 1) / 2) * lh, min(1, (tl - li * 0.12) / 0.06) * out_a,
                  max(0.05, spring(tl - li * 0.12)))
    for s0, s1, x, y, im in stks:
        if s0 <= t < s1:
            tl = t - s0; bob = math.sin((t + x) * 2.2) * 4
            place(cv, im, x, y + bob, min(1, tl / 0.06) * min(1, (s1 - t) / 0.12), max(0.05, spring(tl)))
    for s0, s1, eff, imgs, my in mains:
        if not (s0 <= t < s1): continue
        n = len(imgs); lh = max(i.height for i, _ in imgs) * 0.78
        out_a = min(1, (s1 - t) / 0.12)
        for li, (im, delay) in enumerate(imgs):
            tl = t - s0 - delay
            if tl < 0: continue
            cy = my + (li - (n - 1) / 2) * lh
            if eff == "wipe":
                r = ease(tl / 0.8); w = max(1, int(im.width * r))
                place(cv, im.crop((0, 0, w, im.height)), W / 2 - im.width / 2 + w / 2, cy, out_a)
            elif eff == "pop":
                place(cv, im, W / 2, cy, min(1, tl / 0.06) * out_a, max(0.05, spring(tl)))
            elif eff == "flicker":
                fl = 1.0 if tl > 0.35 else (0.25 if int(tl * 20) % 3 == 1 else 1.0)
                place(cv, im, W / 2, cy, min(1, tl / 0.05) * fl * out_a)
            elif eff == "type":
                k = max(1, int(im.width * min(1, tl / 0.6) // 30 * 30)) if tl < 0.6 else im.width
                place(cv, im.crop((0, 0, k, im.height)), W / 2 - im.width / 2 + k / 2, cy, out_a)
            else:  # rise
                e = ease(tl / 0.35); place(cv, im, W / 2, cy + 20 * (1 - e), e * out_a)
    return cv


def cut_start(c):
    st = c.get("at", 0.4); L = c["len"]; d = c["dur"]
    ss = st if st >= 1 else d * st
    return min(max(0.0, ss), max(0.0, d - L - 0.05))


def safe_overlay(im):
    o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(o)
    red = (255, 40, 40, 70)
    d.rectangle((0, 0, W, SAFE["top"]), fill=red)
    d.rectangle((0, SAFE["bottom"], W, H), fill=red)
    d.rectangle((SAFE["right_x"], SAFE["right_y0"], W, SAFE["bottom"]), fill=red)
    im = im.convert("RGBA"); im.alpha_composite(o); return im


def stills(p, spec):
    mains, stks, dates, hook = prepare(p)
    out = os.path.join(p["work"], "stills"); os.makedirs(out, exist_ok=True)
    ts = [(c["t0"] + c["t1"]) / 2 for c in p["cuts"]] if spec == "cuts" else [float(x) for x in spec.split(",")]
    state = {}
    for t in ts:
        c = next((c for c in p["cuts"] if c["t0"] <= t < c["t1"]), p["cuts"][-1])
        ss = cut_start(c) + (t - c["t0"])
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-i", c["path"], "-frames:v", "1",
                            "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}",
                            "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
        from io import BytesIO
        bg = Image.open(BytesIO(r.stdout)).convert("RGBA")
        state.clear()
        # 날짜·스티커 등장 애니메이션이 끝난 모습으로 보이도록 상태를 맞춘다
        state["day"] = c.get("day"); state["since"] = t - 1
        bg.alpha_composite(frame_overlay(p, t, mains, stks, dates, hook, state))
        fn = os.path.join(out, f"{t:06.2f}s_{os.path.splitext(os.path.basename(c['path']))[0]}.jpg")
        safe_overlay(bg).convert("RGB").resize((540, 960)).save(fn, quality=85)
        print(fn)


def render(p):
    mains, stks, dates, hook = prepare(p)
    fps = p.get("fps", 30); total = p["total"]
    cap = os.path.join(p["work"], "caps")
    if os.path.isdir(cap): shutil.rmtree(cap)
    os.makedirs(cap)
    os.makedirs(os.path.dirname(p["out"]), exist_ok=True)
    nfr = int(round(total * fps)); state = {}
    for k in range(nfr):
        frame_overlay(p, k / fps, mains, stks, dates, hook, state).save(os.path.join(cap, f"{k:05d}.png"), compress_level=1)
    print("자막 프레임", nfr)
    inputs, filt, vl, al = [], [], [], []
    orig = p.get("orig_volume", 0.35)
    for i, c in enumerate(p["cuts"]):
        L = c["len"]; ss = cut_start(c)
        inputs += ["-ss", f"{ss:.3f}", "-t", f"{L:.3f}", "-i", c["path"]]
        z = c.get("zoom", 0.06 if L <= 1.0 else 0.035)  # 천천히 밀어 들어가는 줌 (켄 번즈)
        filt.append(f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={fps},setsar=1,"
                    f"scale=w='{W}*(1+{z}*t/{L})':h='{H}*(1+{z}*t/{L})':eval=frame,crop={W}:{H},"
                    f"trim=duration={L},setpts=PTS-STARTPTS,format=yuv420p[v{i}]")
        asrc = f"[{i}:a]" if PROBE_AUDIO.get(c["path"]) else "anullsrc=r=48000:cl=stereo,"
        filt.append(f"{asrc}atrim=duration={L},asetpts=PTS-STARTPTS,apad,atrim=duration={L},afade=t=in:d=0.04,"
                    f"afade=t=out:st={max(0, L - 0.06):.3f}:d=0.06,volume={orig}[a{i}]")
        vl.append(f"[v{i}]"); al.append(f"[a{i}]")
    n = len(p["cuts"])
    filt.append("".join(v + a for v, a in zip(vl, al)) + f"concat=n={n}:v=1:a=1[vc][ac]")
    inputs += ["-framerate", str(fps), "-i", os.path.join(cap, "%05d.png")]
    loop = p.get("loop", True)  # 쇼츠는 반복 재생 → 끝을 검게 닫지 않아야 자연스럽게 다시 돈다
    vf = f"[vc][{n}:v]overlay=0:0:eof_action=pass,format=yuv420p"
    if not loop: vf += f",fade=t=out:st={total - 0.4:.3f}:d=0.4"
    filt.append(vf + "[vout]")
    m = p.get("music")
    if m:
        mp = os.path.expanduser(m["file"])
        if not os.path.isabs(mp): mp = os.path.join(p["src"], mp)
        inputs += ["-ss", f"{m.get('start', 0):.3f}", "-i", mp]
        fo = max(0, total - m.get("fade_out", 1.2))
        filt.append(f"[{n + 1}:a]atrim=duration={total:.3f},afade=t=in:d=0.3,afade=t=out:st={fo:.3f}:d={m.get('fade_out', 1.2)},"
                    f"volume={m.get('volume', 0.9)}[mu]")
        filt.append("[ac][mu]amix=inputs=2:normalize=0:duration=first[aout]")
    else:
        filt.append(f"[ac]afade=t=out:st={total - 0.5:.3f}:d=0.5[aout]")
    script = os.path.join(p["work"], "filter.txt"); open(script, "w").write(";\n".join(filt))
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-/filter_complex", script, "-map", "[vout]", "-map", "[aout]",
           "-t", f"{total}", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
           "-r", str(fps), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", p["out"]]
    subprocess.run(cmd, check=True)
    print("완성", p["out"], f"{total:.1f}초, 컷 {n}개")


if __name__ == "__main__":
    plan = load(sys.argv[1])
    if "--still" in sys.argv:
        stills(plan, sys.argv[sys.argv.index("--still") + 1])
    else:
        render(plan)
