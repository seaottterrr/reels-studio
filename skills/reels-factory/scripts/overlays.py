"""완성 영상 위에 얹는 움직이는 그래픽 (레퍼런스 DfHV7mbzSe7 의 /glass-graph, /tier-list, /text-behind, 비포·애프터 카드).

사용: python3 overlays.py <입력.mp4> <출력.mp4> <효과.json>
효과.json = [ {종류별 설정}, ... ]  (start/end 는 초, 같은 시간에 여러 개 가능)

  {"type":"glass_graph", "start":2, "end":6, "title":"km walked", "value":86, "suffix":" km", "y":1150,
   "points":[0,0.1,0.25,0.4,0.7,1.0]}           # 숫자가 0→value 로 오르고 선 그래프가 그려진다
  {"type":"before_after", "start":1, "end":5, "left":["2024","3 trips"], "right":["2026","11 trips"], "y":1250}
  {"type":"tier", "start":0, "end":8, "title":"ICE BATHS", "rows":{"S":["Arah"],"A":["Rechill","Akasha"],"B":["Our Space"]},
   "y":520, "step":0.45}                           # 항목이 step 초마다 하나씩 칸에 들어간다
  {"type":"text_behind", "start":0, "end":3, "text":"SWISS", "y":620, "size":420, "color":"#F4EFE3",
   "font":"Anton-Regular.ttf", "mask":"sky"}       # 하늘 부분에만 글자가 보여 산·사람 뒤에 있는 것처럼

공통: "font"(assets/fonts 이름), "fade" 등장 시간(기본 0.35초). 글씨체는 한 편에 하나(하우스 스타일 Anton+마커 예외)라는 규칙을 지킨다.
소리는 그대로 복사한다. 최종 인코딩은 render.HQ_VIDEO.
"""
import os, sys, json, math, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from common import FONT_DIR
from render import HQ_VIDEO

CREAM = (244, 239, 227)
TIER_COL = {"S": (255, 127, 127), "A": (255, 191, 127), "B": (255, 223, 127), "C": (255, 255, 127), "D": (191, 255, 127)}


def F(name, size):
    p = os.path.join(FONT_DIR, name)
    if not os.path.exists(p): p = os.path.join(FONT_DIR, "Pretendard-Bold.otf")
    return ImageFont.truetype(p, size)


def ease(x): x = min(1, max(0, x)); return 1 - (1 - x) ** 3
def spring(t): return 0.0 if t <= 0 else 1 - math.exp(-t * 9) * math.cos(t * 20)


def alpha_of(e, t):
    fd = e.get("fade", 0.35)
    return min(ease((t - e["start"]) / fd), ease((e["end"] - t) / 0.25))


# ---------- 유리 카드 ----------
def glass(frame, box, radius=44, blur=28, tint=0.22, a=1.0):
    """frame(RGB Image) 의 box 영역을 흐리게 + 밝게 + 흰 테두리 → 유리판"""
    x0, y0, x1, y1 = [int(v) for v in box]
    reg = frame.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(blur))
    reg = Image.blend(reg, Image.new("RGB", reg.size, (255, 255, 255)), tint)
    m = Image.new("L", reg.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, reg.size[0] - 1, reg.size[1] - 1), radius, fill=int(255 * a))
    frame.paste(reg, (x0, y0), m)
    ov = Image.new("RGBA", frame.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    d.rounded_rectangle((x0, y0, x1, y1), radius, outline=(255, 255, 255, int(150 * a)), width=3)
    return ov


def draw_glass_graph(fr, e, t):
    a = alpha_of(e, t);
    if a <= 0: return fr
    W = fr.width; w, h = e.get("w", 820), e.get("h", 470); y = e.get("y", 1150) + (1 - a) * 40
    x0 = (W - w) / 2; box = (x0, y, x0 + w, y + h)
    ov = glass(fr, box, a=a); d = ImageDraw.Draw(ov); fnt = e.get("font", "Pretendard-Bold.otf")
    p = ease((t - e["start"] - 0.2) / max(0.6, (e["end"] - e["start"]) * 0.6))
    col = (255, 255, 255, int(255 * a))
    d.text((x0 + 48, y + 40), e.get("title", ""), font=F(fnt, 40), fill=(255, 255, 255, int(220 * a)))
    v = e.get("value", 0) * p; txt = (f"{v:,.0f}" if abs(e.get("value", 0)) >= 10 else f"{v:.1f}") + e.get("suffix", "")
    d.text((x0 + 44, y + 92), txt, font=F(fnt, 120), fill=col)
    pts = e.get("points") or [0, 0.15, 0.3, 0.55, 1.0]
    gx0, gx1, gy0, gy1 = x0 + 48, x0 + w - 48, y + h - 50, y + 250
    n = len(pts) - 1; upto = p * n; line = []
    for i in range(n + 1):
        if i > upto + 1e-6:
            k = int(upto); fr_ = upto - k
            yv = pts[k] + (pts[min(k + 1, n)] - pts[k]) * fr_; line.append((gx0 + (gx1 - gx0) * upto / n, gy0 - (gy0 - gy1) * yv)); break
        line.append((gx0 + (gx1 - gx0) * i / n, gy0 - (gy0 - gy1) * pts[i]))
    if len(line) > 1:
        d.line(line, fill=col, width=7, joint="curve")
        cx, cy = line[-1]; d.ellipse((cx - 13, cy - 13, cx + 13, cy + 13), fill=col)
    fr.paste(Image.alpha_composite(fr.convert("RGBA"), ov).convert("RGB"))
    return fr


def draw_before_after(fr, e, t):
    W = fr.width; cw, ch, gap = e.get("w", 440), e.get("h", 300), 40; y = e.get("y", 1250); fnt = e.get("font", "Pretendard-Bold.otf")
    for k, side in enumerate(("left", "right")):
        st = e["start"] + k * e.get("delay", 0.6)
        if t < st: continue
        s = spring(t - st) if t < e["end"] - 0.25 else 1; a = min(1, (t - st) / 0.2) * ease((e["end"] - t) / 0.25)
        if a <= 0: continue
        x0 = (W - 2 * cw - gap) / 2 + k * (cw + gap); sy = y + (1 - min(s, 1.0)) * 60
        ov = glass(fr, (x0, sy, x0 + cw, sy + ch), a=a); d = ImageDraw.Draw(ov)
        lab, val = (e[side] + [""])[:2]
        d.text((x0 + 36, sy + 34), lab, font=F(fnt, 38), fill=(255, 255, 255, int(210 * a)))
        d.text((x0 + 32, sy + 100), val, font=F(fnt, 96 if len(val) < 8 else 70), fill=(255, 255, 255, int(255 * a)))
        if k == 1:   # 화살표
            ax = x0 - gap / 2; ay = sy + ch / 2
            d.polygon([(ax - 14, ay - 20), (ax + 14, ay), (ax - 14, ay + 20)], fill=(255, 255, 255, int(255 * a)))
        fr.paste(Image.alpha_composite(fr.convert("RGBA"), ov).convert("RGB"))
    return fr


def draw_tier(fr, e, t):
    a = alpha_of(e, t)
    if a <= 0: return fr
    W = fr.width; rows = list(e["rows"].items()); rh = e.get("row_h", 128); lw = 128; w = e.get("w", 940)
    x0 = (W - w) / 2; y0 = e.get("y", 520); fnt = e.get("font", "Pretendard-Bold.otf")
    top = y0
    if e.get("title"): top = y0 + 110
    ov = glass(fr, (x0, top, x0 + w, top + rh * len(rows)), radius=24, a=a); d = ImageDraw.Draw(ov)
    if e.get("title"):
        tf = F(e.get("title_font", "Anton-Regular.ttf"), 92); tw = d.textlength(e["title"], font=tf)
        d.text(((W - tw) / 2 + 3, y0 + 3), e["title"], font=tf, fill=(0, 0, 0, int(110 * a)))
        d.text(((W - tw) / 2, y0), e["title"], font=tf, fill=CREAM + (int(255 * a),))
    order = [(r, i) for i, (r, items) in enumerate(rows) for i_ in [0] for _ in [0]]
    seq = [(ri, it) for ri, (r, items) in enumerate(rows) for it in items]
    step = e.get("step", 0.45); lf = F(fnt, 64); itf = F(fnt, 46)
    for ri, (r, items) in enumerate(rows):
        yy = top + ri * rh; c = TIER_COL.get(r, (200, 200, 200))
        d.rectangle((x0, yy, x0 + lw, yy + rh - 2), fill=c + (int(235 * a),))
        tw = d.textlength(r, font=lf); d.text((x0 + (lw - tw) / 2, yy + rh / 2 - 40), r, font=lf, fill=(20, 20, 20, int(255 * a)))
        if ri: d.line((x0 + lw, yy, x0 + w, yy), fill=(255, 255, 255, int(90 * a)), width=2)
    xs = {ri: x0 + lw + 24 for ri in range(len(rows))}
    for k, (ri, it) in enumerate(seq):
        st = e["start"] + 0.5 + k * step
        if t < st: continue
        s = min(1.0, spring(t - st)); yy = top + ri * rh
        tw = d.textlength(it, font=itf); pw = tw + 44
        cx = xs[ri]; xs[ri] += pw + 16
        sc = 0.6 + 0.4 * s; ph = 76 * sc; py = yy + (rh - ph) / 2
        d.rounded_rectangle((cx, py, cx + pw * sc, py + ph), 38 * sc, fill=(255, 255, 255, int(235 * a)))
        if s > 0.7: d.text((cx + 22, py + 10), it, font=itf, fill=(25, 25, 25, int(255 * a)))
    fr.paste(Image.alpha_composite(fr.convert("RGBA"), ov).convert("RGB"))
    return fr


# ---------- 글자를 풍경 뒤에 ----------
def sky_mask(arr):
    """하늘(밝고 채도 낮거나 파란 위쪽 영역) = 255. 위에서부터 이어진 부분만, 경계는 부드럽게."""
    import cv2
    small = cv2.resize(arr, (arr.shape[1] // 4, arr.shape[0] // 4), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV).astype(np.float32)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    blue = (h > 85) & (h < 135) & (v > 110)
    pale = (s < 60) & (v > 150)
    m = (blue | pale).astype(np.uint8)
    # 결이 많은 곳(나무·바위)은 하늘이 아님
    g = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY); tex = cv2.Laplacian(g, cv2.CV_32F); tex = cv2.blur(np.abs(tex), (7, 7))
    m[tex > 14] = 0
    n, lab = cv2.connectedComponents(m)
    keep = set(np.unique(lab[: max(2, small.shape[0] // 12)])) - {0}
    m = np.isin(lab, list(keep)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    # 결 걸러내기 때문에 산 가장자리 앞에서 멈춘 하늘을, 색이 하늘인 곳까지 다시 넓힌다 (글자 주변 파란 테 없애기)
    m = cv2.resize(m, (arr.shape[1], arr.shape[0]), interpolation=cv2.INTER_LINEAR)
    hsv = cv2.cvtColor(arr, cv2.COLOR_RGB2HSV)
    skyc = ((((hsv[..., 0] > 85) & (hsv[..., 0] < 135) & (hsv[..., 2] > 110)) | ((hsv[..., 1] < 60) & (hsv[..., 2] > 150))).astype(np.uint8) * 255)
    for _ in range(3):
        m = np.minimum(cv2.dilate(m, np.ones((9, 9), np.uint8)), np.maximum(m, skyc))
    # 구름 낀 하늘: 열마다 위에서부터 '하늘색·밝은 회색' 이 끊기지 않는 곳까지를 하늘로 (구름 결 때문에 위에서 빠진 부분 메우기)
    sm = cv2.resize(skyc, (arr.shape[1] // 8, arr.shape[0] // 8), interpolation=cv2.INTER_AREA) > 127
    bright = cv2.resize(hsv[..., 2], (sm.shape[1], sm.shape[0])) > 150
    col = sm | bright
    ground = np.ones_like(col)
    for x in range(col.shape[1]):
        y = 0
        while y < col.shape[0] and (col[y:y + 3, x].mean() > 0.5): y += 1
        ground[:y, x] = False
    hz = cv2.resize((~ground).astype(np.uint8) * 255, (arr.shape[1], arr.shape[0]), interpolation=cv2.INTER_LINEAR)
    hz = np.minimum(hz, cv2.erode(np.maximum(hz, m), np.ones((5, 5), np.uint8)) * 0 + 255)
    m = np.maximum(m, np.minimum(hz, cv2.dilate(np.maximum(skyc, (hsv[..., 2] > 150).astype(np.uint8) * 255), np.ones((5, 5), np.uint8))))
    m = cv2.GaussianBlur(m, (3, 3), 0)
    return m


def draw_text_behind(fr, e, t, cache={}):
    a = alpha_of(e, t)
    if a <= 0: return fr
    key = (e["text"], e.get("size"), e.get("y"), fr.size)
    if key not in cache:
        L = Image.new("L", fr.size, 0); d = ImageDraw.Draw(L); f = F(e.get("font", "Anton-Regular.ttf"), e.get("size", 420))
        tw = d.textlength(e["text"], font=f)
        while tw > fr.width * 0.94:
            f = F(e.get("font", "Anton-Regular.ttf"), int(f.size * 0.92)); tw = d.textlength(e["text"], font=f)
        d.text(((fr.width - tw) / 2, e.get("y", 620)), e["text"], font=f, fill=255); cache[key] = np.asarray(L, np.float32) / 255
    T = cache[key]; arr = np.asarray(fr)
    M = sky_mask(arr).astype(np.float32) / 255 if e.get("mask", "sky") == "sky" else 1.0
    rise = (1 - ease((t - e["start"]) / e.get("fade", 0.5))) * 80
    if rise:
        T = np.roll(T, int(rise), axis=0)
    k = (T * M * a)[..., None]
    col = np.array(tuple(int(e.get("color", "#F4EFE3")[i:i + 2], 16) for i in (1, 3, 5)), np.float32)
    out = arr.astype(np.float32) * (1 - k) + col * k
    return Image.fromarray(out.clip(0, 255).astype(np.uint8))


DRAW = {"glass_graph": draw_glass_graph, "before_after": draw_before_after, "tier": draw_tier, "text_behind": draw_text_behind}


def probe(p):
    o = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                                   "-show_entries", "format=duration", "-of", "json", p], capture_output=True, text=True).stdout)
    s = o["streams"][0]; n, dd = s["r_frame_rate"].split("/")
    return s["width"], s["height"], float(n) / float(dd)


def run(src, out, effects):
    hq = list(HQ_VIDEO)
    if os.environ.get("OVERLAY_CRF"): hq[hq.index("-crf") + 1] = os.environ["OVERLAY_CRF"]   # 물속·자글자글한 화면은 13 정도
    W, H, fps = probe(src)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", f"{fps}", "-i", "-",
                            "-i", src, "-map", "0:v", "-map", "1:a?", *hq, "-c:a", "copy", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    i, sz = 0, W * H * 3
    while True:
        buf = dec.stdout.read(sz)
        if len(buf) < sz: break
        t = i / fps; act = [e for e in effects if e["start"] - 0.01 <= t <= e["end"]]
        if act:
            fr = Image.frombuffer("RGB", (W, H), buf, "raw", "RGB", 0, 1).copy()
            for e in sorted(act, key=lambda e: e["type"] != "text_behind"):   # 글자-뒤 먼저, 카드는 위에
                fr = DRAW[e["type"]](fr, e, t)
            buf = fr.tobytes()
        enc.stdin.write(buf); i += 1
    enc.stdin.close(); enc.wait(); dec.wait()
    print(out, f"{i} frames")


if __name__ == "__main__":
    if len(sys.argv) < 4: print(__doc__); sys.exit(1)
    run(sys.argv[1], sys.argv[2], json.load(open(sys.argv[3], encoding="utf-8")))
