"""plan.json -> 세로 릴스 mp4 + 점검용 그림.   사용: python3 render.py <plan.json> [--qc-only]

plan.json 형식 (시간 단위: 완성본 초)
{
 "name": "bangkok1_v6",
 "footage": "/Users/.../bangkok1",            # 영상 폴더 (library.json 이 있으면 날짜·사용기록에 씀)
 "cuts 의 x": "가로 클립에서 보여 줄 자리 0(왼쪽)~1(오른쪽), 기본 0.5",
 "originals": "(선택) 4K 원본 폴더 — 같은 이름이 있으면 먼저 씀",
 "output": "(선택) 완성 파일 경로",               # 기본: <footage>/완성/<name>.mp4
 "cuts": [{"clip": "IMG_3851", "dur": 3.0, "start": 7.8, "zoom": 0.035}],   # start: 원본 초(0~1이면 비율)
 "main": [{"start": 0, "end": 3, "style": "write", "color": "#FFF4D6", "stroke_color": "#000000",
           "lines": [["방콕에서 보낸 5일,", 0], ["같이 볼래?", 1.5]], "effect": "wipe", "y": 1480}],
 "stickers": [{"start": 0.3, "end": 3, "x": 790, "y": 330, "rot": 7, "kind": "tag", "text": "📍 왓아룬", "color": "#FF5FA2"}],
 "date_badge": {"enabled": true, "format": "{Y}.{M:02d}.{D:02d} ({W})", "sub": "bangkok day {day}"},
 "audio": {"ambient": 0.35, "music": null, "music_start": null, "align_drop_to": 3.0, "music_vol": 0.95, "sfx": []},
 "styles": {}                                  # presets.json 덮어쓰기
}
effect: wipe(써지듯) rise(떠오름) pop(톡) flicker(네온 깜빡)   kind: tag note emoji neontag
"""
import os, sys, json, math, shutil, subprocess, datetime
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from common import probe, load_json, save_json, FONT_DIR, SFX_DIR, EMOJI_FONT, work_dir
import grade, fx, safe, level, srcq

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = 30
WEEK = "월화수목금토일"


# 완성본 화질 (2026-12-05 사용자 요청: 항상 가장 높은 화질). 인스타가 다시 압축하므로 원본은 넉넉하게.
HQ_VIDEO = ["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-profile:v", "high", "-level", "4.2",
            "-pix_fmt", "yuv420p", "-g", "60", "-bf", "2", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
def hq_video(crf=None):
    """plan "crf": 뒤에서 색감을 한 번 더 입힐 영상은 4 로 두어 중간 손실을 거의 없앤다 (비트레이트가 커서 level 은 자동)."""
    v = list(HQ_VIDEO)
    if crf is not None: v[v.index("-crf") + 1] = str(crf); i = v.index("-level"); del v[i:i + 2]
    return v


HQ_AUDIO = ["-c:a", "aac", "-b:a", "256k", "-ar", "48000"]

def deep_merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = deep_merge(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
    return out


# ---------- drawing helpers ----------
_EF = None
def is_emoji(ch):
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF


def flag_img(pair):
    """국기(글자 두 개짜리 이모지)는 PIL 이 못 그려서 맥 이모지 글꼴 안의 그림을 바로 꺼낸다."""
    import io
    from fontTools.ttLib import TTCollection
    st = TTCollection(EMOJI_FONT).fonts[0]["sbix"].strikes; g = st[max(st)].glyphs.get("_".join(f"u{ord(c):X}" for c in pair))
    if g is None or not g.imageData: sys.exit(f"국기 이모지를 그릴 수 없어요: {pair}")
    return Image.open(io.BytesIO(g.imageData)).convert("RGBA")


def is_flag(ch): return 0x1F1E6 <= ord(ch) <= 0x1F1FF


def emoji_img(ch, h):
    global _EF
    if len(ch) == 2:
        im = flag_img(ch); im = im.crop(im.getbbox()); return im.resize((max(1, int(im.width * h / im.height)), max(1, int(h))), Image.LANCZOS)
    _EF = _EF or ImageFont.truetype(EMOJI_FONT, 160)
    im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10, 10), ch, font=_EF, embedded_color=True)
    bb = im.getbbox()
    if not bb: return Image.new("RGBA", (1, int(h)), (0, 0, 0, 0))
    im = im.crop(bb); s = h / im.height
    return im.resize((max(1, int(im.width * s)), max(1, int(h))), Image.LANCZOS)


def text_img(text, f, fill, stroke=0, stroke_fill=None):
    runs, cur = [], ""
    for ch in text:
        if is_emoji(ch) or ch == "️":
            if ch == "️": continue
            if cur: runs.append(("t", cur)); cur = ""
            if is_flag(ch) and runs and runs[-1][0] == "e" and len(runs[-1][1]) == 1 and is_flag(runs[-1][1]): runs[-1] = ("e", runs[-1][1] + ch)
            else: runs.append(("e", ch))
        else: cur += ch
    if cur: runs.append(("t", cur))
    asc, desc = f.getmetrics(); H = asc + desc + stroke * 2; eh = int(f.size * 0.62)
    parts = []
    for kind, s in runs:
        if kind == "t":
            w = int(f.getlength(s)) + stroke * 2 + 2
            im = Image.new("RGBA", (w, H), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((stroke, stroke), s, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
        else:
            e = emoji_img(s, eh); im = Image.new("RGBA", (e.width + 6, H), (0, 0, 0, 0))
            im.alpha_composite(e, (3, max(0, int(asc * 0.98 - eh * 0.82) + stroke)))
        parts.append(im)
    W = sum(p.width for p in parts)
    out = Image.new("RGBA", (max(1, W), H), (0, 0, 0, 0)); x = 0
    for p in parts: out.alpha_composite(p, (x, 0)); x += p.width
    bb = out.getbbox() or (0, 0, 1, 1)
    return out.crop((0, max(0, bb[1] - 4), out.width, min(out.height, bb[3] + 4)))


def soft_shadow(im, alpha=110, blur=6, off=4):
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0)); sh.paste((0, 0, 0, alpha), (0, 0), im.split()[3])
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    out = Image.new("RGBA", (im.width + 20, im.height + 20), (0, 0, 0, 0))
    out.alpha_composite(sh, (10, 10 + off)); out.alpha_composite(im, (10, 10)); return out


def neon_glow(im, color, r=9):
    glow = Image.new("RGBA", im.size, (0, 0, 0, 0)); glow.paste(color, (0, 0), im.split()[3])
    pad = r * 3
    out = Image.new("RGBA", (im.width + pad * 2, im.height + pad * 2), (0, 0, 0, 0))
    g = Image.new("RGBA", out.size, (0, 0, 0, 0)); g.alpha_composite(glow, (pad, pad))
    g1 = g.filter(ImageFilter.GaussianBlur(r)); g2 = g.filter(ImageFilter.GaussianBlur(r * 0.4))
    out.alpha_composite(g1); out.alpha_composite(g1); out.alpha_composite(g2); out.alpha_composite(im, (pad, pad))
    return out


def ease(x): x = min(1, max(0, x)); return 1 - (1 - x) ** 3
def spring(t): return 0.0 if t <= 0 else 1 - math.exp(-t * 10) * math.cos(t * 24)


def place(cv, im, cx, cy, a=1.0, s=1.0):
    if s <= 0.02 or a <= 0.01: return
    if abs(s - 1) > 0.005: im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.BILINEAR)
    if a < 0.999: im = im.copy(); im.putalpha(im.split()[3].point(lambda v: int(v * a)))
    x, y = int(cx - im.width / 2), int(cy - im.height / 2)
    if x < 0: im = im.crop((-x, 0, im.width, im.height)); x = 0
    if y < 0: im = im.crop((0, -y, im.width, im.height)); y = 0
    im = im.crop((0, 0, min(im.width, 1080 - x), min(im.height, 1920 - y)))
    if im.width > 0 and im.height > 0: cv.alpha_composite(im, (x, y))


def find_clip(clip, *dirs):
    """클립 파일 찾기. plan 에 "originals": 폴더 가 있으면 거기(아이폰 4K 원본)를 먼저 본다."""
    for d in filter(None, dirs):
        for f in sorted(os.listdir(d)):
            if os.path.splitext(f)[0] == clip and f.lower().endswith((".mov", ".mp4", ".m4v")): return os.path.join(d, f)
    sys.exit(f"{clip} 파일을 찾을 수 없어요")


# ---------- main ----------
def main():
    plan_path = os.path.abspath(sys.argv[1]); qc_only = "--qc-only" in sys.argv
    P = load_json(plan_path, None)
    S = deep_merge(load_json(os.path.join(HERE, "..", "styles", "presets.json"), {}), P.get("styles"))
    RULES = S.get("rules", {})
    if RULES.get("one_font"):                                     # 원칙: 글씨체 한 가지 — 섞여 있으면 알려 준다
        used = {(m.get("font") or m.get("style")) for m in P.get("main", []) + P.get("titles", [])}
        if len({S["fonts"].get(u, u) for u in used if u}) > 1: print(f"[원칙] 글씨체가 {len(used)}종 섞여 있어요: {sorted(used)}", flush=True)
    footage = P["footage"]; name = P["name"]
    wd = os.path.join(work_dir(footage), name); os.makedirs(wd, exist_ok=True)
    out = P.get("output") or os.path.join(footage, "완성", f"{name}.mp4"); os.makedirs(os.path.dirname(out), exist_ok=True)
    lib = load_json(os.path.join(work_dir(footage), "library.json"), {"clips": {}})
    def F(style, size):                                           # 없는 폰트는 Pretendard 로 대신
        p_ = os.path.join(FONT_DIR, S["fonts"].get(style, style))
        if not os.path.exists(p_): p_ = os.path.join(FONT_DIR, "Pretendard-Bold.otf")
        return ImageFont.truetype(p_, size)

    # cuts -> timeline
    cuts, t = [], 0.0
    for c in P["cuts"]:
        path = find_clip(c["clip"], P.get("originals"), footage)
        info = lib["clips"].get(c["clip"]) or probe(path)
        d = info["duration"]; st = c.get("start", 0.35); L = c["dur"]
        ss = st if st >= 1 else d * st
        ss = min(max(0.0, ss), max(0.0, d - L - 0.05))
        created = info.get("created")
        top = None
        if c.get("top"):                                  # 위아래 나누기: 위 = 다른 장면, 아래 = 이 컷(말하는 사람)
            tp = os.path.join(footage, c["top"]["clip"] + ".MOV")
            if not os.path.exists(tp):
                tp = os.path.join(footage, next(f for f in os.listdir(footage) if os.path.splitext(f)[0] == c["top"]["clip"]))
            top = dict(path=tp, ss=float(c["top"].get("ss", 0)))
        lv = 0.0                                          # 수평 맞추기: plan 의 "level" 숫자면 그 각도, false 면 끔
        if c.get("level") is False or not RULES.get("auto_level", True): lv = 0.0
        elif isinstance(c.get("level"), (int, float)): lv = float(c["level"])
        elif not top:
            a, conf = level.detect(path, ss, L)
            if conf >= RULES.get("level_conf", 0.5) and RULES.get("level_min", 1.0) <= abs(a) <= RULES.get("level_max", 8.0):
                lv = a; print(f"[수평] {c['clip']} {a:+.1f}도 기울어짐 → 맞춤 (신뢰도 {conf})", flush=True)
        # 화질 보정 (사용자 규칙 2026-12-05: 화질·깨짐 확인, 낮으면 업스케일 보정): 세로로 자르면서 얼마나 늘어나는지 + 블록 깨짐
        pre, post = "", ""
        if c.get("enhance") is not False and RULES.get("auto_enhance", True) and not qc_only:
            w0, h0, mbps0, _ = srcq.probe(path)
            if w0 and h0:
                f = max(1080 / min(w0, h0 * 9 / 16), 1920 / min(h0, w0 * 16 / 9))
                gn = srcq._native_gray(path, ss + L / 2); bk = srcq.blocky(gn) if gn is not None else 1.0
                if bk > 1.2: pre += "deblock=filter=strong:block=8,"
                if f > 1.15:                              # 1.15배 넘게 늘어남 → 잡티 먼저 줄이고 고품질 확대 + 선명
                    pre += "hqdn3d=1.5:1.5:4:4,"; post = f"cas={min(0.75, 0.35 + 0.2 * (f - 1)):.2f},"
                else:
                    post = "cas=0.25,"
                if c.get("sharpen") is not None: post = f"cas={float(c['sharpen']):.2f},"
                print(f"[화질] {c['clip']} {w0}x{h0} 확대 {f:.2f}배 블록 {bk:.2f} → {(pre + post).rstrip(',')}", flush=True)
        cuts.append(dict(clip=c["clip"], path=path, ss=ss, L=L, t0=t, t1=t + L, zoom=c.get("zoom"), created=created, top=top, level=lv, pre=pre, post=post,
                         x=c["x"] if isinstance(c.get("x"), (int, float)) else 0.5))
        t += L
    TOTAL = round(t, 3)

    # 자동 색 보정: 컷마다 재서 같은 목표 톤으로 + 전체 룩. plan "grade": {"look": "travel|warm|cool|film|vivid|clean|none", "strength": 0.8}
    G = P.get("grade") or {}
    look = G.get("look", "travel")
    if look != "none" and not qc_only:
        ref_color = load_json(G["ref"], {}).get("measured", {}).get("color") if G.get("ref") else None
        tgt = grade.target_from(look, ref_color)
        if not RULES.get("vignette", True): tgt = dict(tgt, vign=False)            # 원칙: 과한 필터 없이
        if RULES.get("grade_max") is not None: G = dict(G, strength=min(G.get("strength", 0.8), RULES["grade_max"]))
        for c in cuts:
            c["grade"] = grade.grade_filter(grade.clip_stats(c["path"], c["ss"], c["L"]), tgt, G.get("strength", 0.8))
            if G.get("dim"): c["grade"] = (c["grade"] + "," if c["grade"] else "") + f"eq=brightness={-float(G['dim']):.3f}:saturation=0.9"   # 글이 잘 읽히게 장면을 낮춤
        print(f"[색 보정] 룩 {look}{' + 레퍼런스 톤' if ref_color else ''}, 컷 {len(cuts)}개", flush=True)

    # pre-render captions
    def fontkey(m, style): return m.get("font") or style
    def deco(im, m, style, col, acc):
        if style == "neon": return neon_glow(im, acc)
        if m.get("box"):                                   # 글자 뒤 상자 (헤드라인 룩)
            pad_x, pad_y = int(im.height * 0.35), int(im.height * 0.18)
            bx = Image.new("RGBA", (im.width + pad_x * 2, im.height + pad_y * 2), (0, 0, 0, 0))
            ImageDraw.Draw(bx).rounded_rectangle((0, 0, bx.width - 1, bx.height - 1), radius=int(bx.height * 0.22), fill=m["box"])
            bx.alpha_composite(im, (pad_x, pad_y)); return soft_shadow(bx, 80, 6, 3)
        return soft_shadow(im, m.get("shadow", 120), 5, 3)

    def word_states(m):
        """단어별 자막: 상태 i = i번째 단어까지 (reveal) 또는 i번째 단어 강조 (highlight). 줄바꿈 포함."""
        style = m["style"]; size = m.get("size") or S["size"].get(style, 64); stw = m.get("stroke", S["stroke"].get(style, 4))
        col, acc, hl = m.get("color", "#FFFFFF"), m.get("stroke_color", "#000000"), m.get("hl", "#FFE033")
        f = F(fontkey(m, style), size); sp = int(f.getlength(" ")); mw = m.get("max_width", S["main_max_width"])
        ws = m["words"]; lines, cur, cw = [], [], 0
        for i, w in enumerate(ws):
            wl = f.getlength(w["w"]) + stw * 2
            if cur and cw + sp + wl > mw: lines.append(cur); cur, cw = [], 0
            cur.append(i); cw += wl + (sp if cw else 0)
        if cur: lines.append(cur)
        mode = m.get("mode", "highlight"); states = []
        for k in range(len(ws) + 1):
            rows = []
            for ln in lines:
                parts = []
                for i in ln:
                    if mode == "reveal" and i >= k: c = (0, 0, 0, 0)
                    else: c = hl if (mode == "highlight" and i == k - 1) or (mode == "reveal" and i == k - 1 and m.get("hl")) else col
                    parts.append(text_img(ws[i]["w"], f, c, stw if c != (0, 0, 0, 0) else 0, acc))
                hgt = max(p_.height for p_ in parts); wid = sum(p_.width for p_ in parts) + sp * (len(parts) - 1)
                row = Image.new("RGBA", (max(1, wid), hgt), (0, 0, 0, 0)); x = 0
                for p_ in parts: row.alpha_composite(p_, (x, hgt - p_.height)); x += p_.width + sp
                rows.append(row)
            Wd = max(r.width for r in rows); Hd = sum(int(r.height * 0.95) for r in rows)
            im = Image.new("RGBA", (Wd, Hd + 6), (0, 0, 0, 0)); y = 0
            for r in rows: im.alpha_composite(r, ((Wd - r.width) // 2, y)); y += int(r.height * 0.95)
            states.append(deco(im, m, style, col, acc))
        return states

    # 자막 깜빡임 막기 (2026-12-06): 컷마다 같은 자막을 다시 그리면 사라졌다 다시 나타나 깜빡인다.
    # 1) 같은 글·같은 자리의 자막이 이어지면 하나로 합치고, 2) 같은 자리에서 다른 글로 바로 바뀌면 사라짐/등장 효과 없이 바꾼다.
    def _key(x):
        return json.dumps({k: x.get(k) for k in ("text", "lines", "words", "style", "size", "color", "y", "font")}, ensure_ascii=False, sort_keys=True)
    def _unflicker(lst, gap=0.15):
        lst = sorted((dict(x) for x in lst), key=lambda x: x["start"]); out = []
        for x in lst:
            prev = next((o for o in reversed(out) if _key(o) == _key(x) and -0.05 <= x["start"] - o["end"] <= gap), None)
            if prev: prev["end"] = max(prev["end"], x["end"]); continue
            out.append(x)
        for a in out:
            for b in out:
                if b is not a and abs(b.get("y", 0) - a.get("y", 0)) < 60 and -0.05 <= b["start"] - a["end"] <= gap:
                    a["_hold"] = True; b["effect"] = "cut"
        return out
    P["titles"] = _unflicker(P.get("titles", [])); P["main"] = _unflicker(P.get("main", []))

    main_r = []
    for m in P.get("main", []):
        style = m["style"]; size = m.get("size") or S["size"].get(style, 64); stw = m.get("stroke", S["stroke"].get(style, 4))
        col, acc = m.get("color", "#FFFFFF"), m.get("stroke_color", "#1b1b1b")
        if m.get("words"):
            st_ = word_states(m)
            main_r.append(dict(kind="main", hold=m.get("_hold"), start=m["start"], end=m["end"], eff=m.get("effect", "pop"), Y=m.get("y", S["main_y"]),
                               words=[w["s"] for w in m["words"]], states=st_, imgs=None, label=f"자막 {m['start']:.1f}s"))
            continue
        imgs = []
        for txt, delay in m["lines"]:
            imgs.append([deco(text_img(txt, F(fontkey(m, style), size), col, stw, acc), m, style, col, acc), delay])
        mw = m.get("max_width", S["main_max_width"]); sc = min(1.0, mw / max(i.width for i, _ in imgs))
        if sc < 1: imgs = [[i.resize((int(i.width * sc), int(i.height * sc)), Image.LANCZOS), d] for i, d in imgs]
        main_r.append(dict(kind="main", hold=m.get("_hold"), start=m["start"], end=m["end"], eff=m.get("effect", "rise"), Y=m.get("y", S["main_y"]),
                           imgs=imgs, label=f"자막 {m['start']:.1f}s", calm=m.get("place") == "calm",
                           extra_h=m.get("extra_h", 0), follow=m.get("follow")))
    for tt in P.get("titles", []):                           # 제목 카드 (훅 등)
        style = tt.get("style", "bold"); size = tt.get("size") or 96
        im = deco(text_img(tt["text"], F(fontkey(tt, style), size), tt.get("color", "#FFFFFF"), tt.get("stroke", 0 if tt.get("box") else 6),
                           tt.get("stroke_color", "#000000")), tt, style, tt.get("color", "#FFFFFF"), tt.get("stroke_color", "#000000"))
        sc = min(1.0, 940 / im.width)
        if sc < 1: im = im.resize((int(im.width * sc), int(im.height * sc)), Image.LANCZOS)
        main_r.append(dict(kind="title", hold=tt.get("_hold"), start=tt["start"], end=tt["end"], eff=tt.get("effect", "stamp"), Y=tt.get("y", 520),
                           **({"X": tt["left"] + im.width / 2} if tt.get("left") is not None else {}),   # 왼쪽 맞춤 (plan "safe": false 일 때)
                           imgs=[[im, 0]], label=f"제목 '{tt['text'][:10]}'"))

    K = S["sticker"]
    def sticker(s):
        kind, text, color, rot = s["kind"], s["text"], s.get("color", "#FF5FA2"), s.get("rot", 0)
        if kind == "emoji":
            im = soft_shadow(emoji_img(text, s.get("size", K["emoji_size"])), 90, 6, 4)
        elif kind == "tag":
            tt = text_img(text, F(K["tag_font"], s.get("size", K["tag_size"])), color)
            pw, ph = tt.width + 48, tt.height + 26
            im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            ImageDraw.Draw(im).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=ph // 2, fill=s.get("bg", "white"))
            im.alpha_composite(tt, (24, 13)); im = soft_shadow(im, 90, 7, 4)
        elif kind == "neontag":
            im = neon_glow(text_img(text, F(K["neon_font"], s.get("size", K["neon_size"])), "#FFFFFF", 2, color), color)
        else:
            im = soft_shadow(text_img(text, F(K["note_font"], s.get("size", K["note_size"])), color, 4, s.get("rim", "white")), 90, 5, 3)
        return im.rotate(rot, expand=True, resample=Image.BICUBIC)
    stk_r = [dict(kind="sticker", start=s["start"], end=s["end"], x=s["x"], y=s["y"], im=sticker(s), eff=s.get("effect"),
                  label=f"스티커 '{s['text'][:8]}'") for s in P.get("stickers", [])]

    # 얼굴·인스타 버튼 영역 피하기 (자리 자동 수정)
    if P.get("safe", True) and not qc_only:
        els = []
        for e in main_r:
            if e["imgs"]:
                lh = max(i.height for i, _ in e["imgs"]) * 0.78
                w_, h_ = max(i.width for i, _ in e["imgs"]), lh * (len(e["imgs"]) - 1) + max(i.height for i, _ in e["imgs"])
            else:
                w_, h_ = max(x.width for x in e["states"]), max(x.height for x in e["states"])
            if e.get("follow") is not None: continue                    # 따라붙는 줄(영어 한 줄)은 윗줄과 같이 움직임
            eh = e.get("extra_h", 0)                                      # 아래 줄까지 한 덩어리로 자리 찾기
            els.append(dict(ref=e, kind=e["kind"], label=e["label"], start=e["start"], end=e["end"], cx=540, cy=e["Y"] + eh / 2,
                            w=w_ * 0.92, h=h_ * 0.85 + eh, calm=e.get("calm", False), eh=eh))
        for e in stk_r:
            els.append(dict(ref=e, kind="sticker", label=e["label"], start=e["start"], end=e["end"], cx=e["x"], cy=e["y"], w=e["im"].width * 0.9, h=e["im"].height * 0.9))
        slog = []
        scuts = []
        for c in cuts:
            d_ = dict(path=c["path"], ss=c["ss"], L=c["L"], t0=c["t0"], t1=c["t1"])
            if c.get("top"):   # 나눈 화면: 아래 절반에 보이는 얼굴 위치로 옮김 (위 화면 얼굴도 찾음)
                fb = safe.faces_in_cut(c["path"], c["ss"], c["L"])
                ft = safe.faces_in_cut(c["top"]["path"], c["top"]["ss"], c["L"])
                d_["faces"] = [(x0, max(960, y0 - 300 + 960), x1, min(1920, y1 - 300 + 960)) for x0, y0, x1, y1 in fb if y1 > 300 and y0 < 1260] + \
                              [(x0, y0 / 2, x1, y1 / 2) for x0, y0, x1, y1 in ft]
            scuts.append(d_)
        moved, nf = safe.fix(els, scuts, slog)
        for e in els:
            if e["kind"] == "sticker": e["ref"]["x"], e["ref"]["y"] = e["cx"], e["cy"]
            else: e["ref"]["Y"] = e["cy"] - e.get("eh", 0) / 2; e["ref"]["X"] = e["cx"]
        for i, e in enumerate(main_r):                                    # 따라붙는 줄 자리 맞추기
            if e.get("follow") is not None and i > 0:
                e["X"] = main_r[i - 1].get("X", 540); e["Y"] = main_r[i - 1]["Y"] + e["follow"]
                hw = max((im.width for im, _ in e.get("imgs") or []), default=0) / 2   # 더 긴 아랫줄이 화면 밖으로 안 나가게
                if hw:
                    x2 = min(max(e["X"], 70 + hw), 1010 - hw)
                    if x2 != e["X"]: main_r[i - 1]["X"] = e["X"] = x2
        print(f"[안전 영역] 얼굴 나온 컷 {nf}개, 자리 옮김 {moved}개", flush=True)
        for l in slog: print("   ", l)
        open(os.path.join(wd, "safe_log.txt"), "w").write("\n".join(slog))

    # date badge
    DB = P.get("date_badge") or {}
    date_imgs, day0 = {}, None
    if DB.get("enabled"):
        Sd = S["date_badge"]
        dates = []
        for c in cuts:
            if c["created"]:
                c["date"] = datetime.date.fromisoformat(c["created"][:10]); dates.append(c["date"])
            else: c["date"] = None
        day0 = min(dates) if dates else None
        for i, c in enumerate(cuts):   # 같은 날짜가 이어지는 구간의 시작 시점 (배지는 날짜가 바뀔 때만 다시 등장)
            c["run0"] = cuts[i - 1]["run0"] if i and cuts[i - 1]["date"] == c["date"] else c["t0"]
        for dte in set(dates):
            day = (dte - day0).days + 1
            fmt = dict(Y=dte.year, M=dte.month, D=dte.day, W=WEEK[dte.weekday()], day=day)
            a = text_img(DB.get("format", "{Y}.{M:02d}.{D:02d} ({W})").format(**fmt), F(Sd["font"], Sd["size"]), Sd["color"], 3, "#222222")
            subtxt = DB.get("sub", "day {day}").format(**fmt) if DB.get("sub", "day {day}") else ""
            b = text_img(subtxt, F(Sd["font"], Sd["sub_size"]), Sd["sub_color"], 3, "#222222") if subtxt else None
            c_ = Image.new("RGBA", (max(a.width, b.width if b else 0) + 4, a.height + (b.height if b else 0) + 4), (0, 0, 0, 0))
            c_.alpha_composite(a, (0, 0))
            if b: c_.alpha_composite(b, (2, a.height + 2))
            date_imgs[dte] = soft_shadow(c_, 90, 4, 2)

    def draw_frame(t):
        cv = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        if date_imgs:
            for c in cuts:
                if c["t0"] <= t < c["t1"] and c.get("date") in date_imgs:
                    dt = t - c["run0"]; di = date_imgs[c["date"]]
                    Sd = S["date_badge"]
                    place(cv, di, Sd["x"] + di.width / 2, Sd["y"] + di.height / 2, min(1, dt / 0.15), 0.85 + 0.15 * ease(dt / 0.25))
        for e in stk_r:
            s0, s1, x, y, im = e["start"], e["end"], e["x"], e["y"], e["im"]
            if s0 <= t < s1:
                tl = t - s0; out_a = min(1, (s1 - t) / 0.12)
                if e["eff"]: fx.animate(cv, im, e["eff"], tl, x, y, out_a)
                else:
                    bob = math.sin((t + x) * 2.2) * 4
                    place(cv, im, x, y + bob, min(1, tl / 0.06) * out_a, max(0.05, spring(tl)))
        for e in main_r:
            s0, s1 = e["start"], e["end"]
            if not (s0 <= t < s1): continue
            out_a = 1.0 if e.get("hold") else min(1, (s1 - t) / 0.12)
            if e.get("states"):                               # 단어별 자막
                k = sum(1 for ws in e["words"] if ws <= t + 0.02)
                fx.animate(cv, e["states"][max(k, 1 if e["eff"] == "none" else k)], e["eff"] if t - s0 < 0.5 else "none", t - s0, 540, e["Y"], out_a)
                continue
            imgs = e["imgs"]; n = len(imgs); lh = max(i.height for i, _ in imgs) * 0.78
            for li, (im, delay) in enumerate(imgs):
                tl = t - s0 - delay
                if tl < 0: continue
                fx.animate(cv, im, e["eff"], tl, e.get("X", 540), e["Y"] + (li - (n - 1) / 2) * lh, out_a)
        return cv

    capdir = os.path.join(wd, "caps")
    if not qc_only:
        if os.path.isdir(capdir): shutil.rmtree(capdir)
        os.makedirs(capdir)
        nfr = int(round(TOTAL * FPS))
        for k in range(nfr):
            draw_frame(k / FPS).save(os.path.join(capdir, f"{k:05d}.png"), compress_level=1)
        print(f"[자막] {nfr} 프레임", flush=True)

        # 이웃 컷 밝기 맞추기 (깜빡임 방지, lumafix) — plan "lumafix": false 로 끌 수 있음
        if P.get("lumafix", True):
            import lumafix
            ys = []
            for c in cuts:
                ch = (f"{c.get('pre', '')}scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920:(iw-ow)*{c['x']}:(ih-oh)/2,"
                      + (c["grade"] + "," if c.get("grade") else "") + c.get("post", "")).rstrip(",")
                ys.append(lumafix.measure_chain(c["path"], c["ss"], c["L"], ch))
            gs, want = lumafix.gammas_for(ys)
            for c, g in zip(cuts, gs):
                if abs(g - 1) > 0.01: c["post"] = c.get("post", "") + f"lutyuv=y='clip(255*pow(val/255\\,{g:.4f})\\,0\\,255)',"
            print(f"[밝기 맞춤] {[round(y) for y in ys]} -> {want}", flush=True)

        # ffmpeg graph
        inputs, filt, vl, al = [], [], [], []
        n = len(cuts)
        top_idx = {i: n + 1 + k for k, i in enumerate([i for i, c in enumerate(cuts) if c.get("top")])}   # 자막 그림(n) 다음
        for i, c in enumerate(cuts):
            inputs += ["-ss", f"{c['ss']:.3f}", "-t", f"{c['L']:.3f}", "-i", c["path"]]
            z = c["zoom"] if c["zoom"] is not None else (0 if not RULES.get("auto_zoom", True) else (0.06 if c["L"] <= 1.0 else 0.035))
            L = c["L"]
            if c.get("top"):
                ti = top_idx[i]; g = (c["grade"] + ",") if c.get("grade") else ""
                filt.append(f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,crop=1080:960:0:300,fps={FPS},setsar=1,{g}"
                            f"trim=duration={L},setpts=PTS-STARTPTS[bt{i}];"
                            f"[{ti}:v]scale=1080:960:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:960,fps={FPS},setsar=1,"
                            + (f"scale=w='1080*(1+0.05*t/{L})':h='960*(1+0.05*t/{L})':eval=frame,crop=1080:960," if RULES.get("auto_zoom", True) else "") + f"{g}"
                            f"trim=duration={L},setpts=PTS-STARTPTS[tp{i}];[tp{i}][bt{i}]vstack=inputs=2,format=yuv420p[v{i}]")
                vl.append(f"[v{i}]"); continue
            filt.append(f"[{i}:v]{c.get('pre', '')}scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920:(iw-ow)*{c['x']}:(ih-oh)/2,fps={FPS},setsar=1,"
                        + (level.fix_filter(c["level"]) + "," if c.get("level") else "")
                        + (f"scale=w='1080*(1+{z}*t/{L})':h='1920*(1+{z}*t/{L})':eval=frame:flags=lanczos,crop=1080:1920," if z else "")
                        + (c["grade"] + "," if c.get("grade") else "") + c.get("post", "") +
                        f"trim=duration={L},setpts=PTS-STARTPTS,format=yuv420p[v{i}]")
            vl.append(f"[v{i}]")
        A = P.get("audio", {}); amb = A.get("ambient", 0.35)
        has_a = [lib["clips"].get(c["clip"], {}).get("has_audio", True) for c in cuts]
        for i, c in enumerate(cuts):
            L = c["L"]
            if has_a[i]:
                filt.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={L},asetpts=PTS-STARTPTS,"
                            f"afade=t=in:d=0.04,afade=t=out:st={max(0, L-0.06):.3f}:d=0.06,volume={amb}[a{i}]")
            else:
                filt.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={L}[a{i}]")
            al.append(f"[a{i}]")
        filt.append("".join(v + a for v, a in zip(vl, al)) + f"concat=n={n}:v=1:a=1[vc][ac]")
        ci = n; inputs += ["-framerate", str(FPS), "-i", os.path.join(capdir, "%05d.png")]
        filt.append(f"[vc][{ci}:v]overlay=0:0:eof_action=pass,format=yuv420p" + ("" if P.get("fade_out") is False else f",fade=t=out:st={TOTAL-0.4}:d=0.4") + ",setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709[vout]")   # plan "fade_out": false → 반복 재생용
        for i in sorted(top_idx, key=top_idx.get):            # 위 화면 영상들 (짧으면 반복)
            inputs += ["-stream_loop", "-1", "-ss", f"{cuts[i]['top']['ss']:.3f}", "-t", f"{cuts[i]['L']:.3f}", "-i", cuts[i]["top"]["path"]]
        mix = ["[ac]"]; nxt = ci + 1 + len(top_idx)
        if A.get("music"):
            ms = A.get("music_start")
            if ms is None and A.get("align_drop_to") is not None:
                sys.path.insert(0, HERE); from analyze_ref import audio_analysis
                au = audio_analysis(A["music"]); drop = (au or {}).get("first_drop") or 0
                ms = max(0.0, drop - A["align_drop_to"]); print(f"[음악] 첫 드롭 {drop}s -> {ms:.2f}s부터 사용")
            inputs += ["-ss", f"{ms or 0:.3f}", "-t", f"{TOTAL+1:.3f}", "-i", A["music"]]
            filt.append(f"[{nxt}:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.3,volume={A.get('music_vol',0.95)}[mu]")
            mix.append("[mu]"); nxt += 1
        for j, sx in enumerate(A.get("sfx", [])):
            inputs += ["-i", os.path.join(SFX_DIR, sx["name"] + ".wav")]; ms_ = int(sx["at"] * 1000)
            filt.append(f"[{nxt}:a]aresample=48000,aformat=channel_layouts=stereo,volume={sx.get('vol',0.5)},adelay={ms_}|{ms_}[x{j}]")
            mix.append(f"[x{j}]"); nxt += 1
        filt.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=first,afade=t=out:st={TOTAL-0.8}:d=0.8,alimiter=limit=0.92[aout]")
        script = os.path.join(wd, "filter.txt"); open(script, "w").write(";\n".join(filt))
        subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-/filter_complex", script, "-map", "[vout]", "-map", "[aout]",
                        "-t", f"{TOTAL}", *hq_video(P.get("crf")),
                        *HQ_AUDIO, "-movflags", "+faststart", out], check=True)
        # 사용 기록
        lp = os.path.join(work_dir(footage), "library.json")
        if os.path.exists(lp):
            L_ = load_json(lp, {})
            for c in cuts:
                u = L_["clips"].get(c["clip"], {}).setdefault("used_in", [])
                if name not in u: u.append(name)
            save_json(lp, L_)
        print(f"[완성] {out}  {TOTAL:.1f}s  컷 {len(cuts)}개", flush=True)

    # QC sheet: 각 메인 자막 중간 + 끝 무렵, 스티커 많은 순간
    times = sorted({round(min(TOTAL - 0.1, (m["start"] + m["end"]) / 2 + 0.4), 2) for m in P.get("main", [])})[:16] or [TOTAL / 2]
    tiles = []
    for tt in times:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{tt:.2f}", "-i", out, "-frames:v", "1", "-vf", "scale=270:480",
                              "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        if raw:
            from io import BytesIO
            tiles.append(Image.open(BytesIO(raw)).convert("RGB"))
    if tiles:
        cols = min(8, len(tiles)); rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * 270, rows * 480), "black")
        for i, im in enumerate(tiles): sheet.paste(im, ((i % cols) * 270, (i // cols) * 480))
        qp = os.path.join(wd, "qc.jpg"); sheet.save(qp, quality=85); print("[점검 그림]", qp, "시점:", times)


if __name__ == "__main__":
    main()
