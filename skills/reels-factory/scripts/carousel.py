"""완성 릴스(9:16)로 같은 포스팅용 4:5 영상 + 4:5 캐러셀 사진을 최고 화질로 만든다.

사용: python3 carousel.py <plan.json> [--slides 5] [--end "마지막 장 글 줄1|줄2"]
 → <영상폴더>/완성/<이름>_4x5.mp4          (자막이 잘리지 않게 구간마다 자르는 위치를 옮김, crf 16)
 → <영상폴더>/완성/<이름>_캐러셀/01.jpg …   (1080x1350, JPEG 97, 4:4:4)
자막 위치는 렌더 기록(릴스작업/<이름>/safe_log.txt)에서 읽는다. --slides 는 표지 포함 장 수(줄이면 고르게 골라냄).
"""
import os, sys, re, json, subprocess, argparse
from PIL import Image, ImageDraw, ImageFont, ImageFilter
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from common import load_json, FONT_DIR
from render import HQ_VIDEO, HQ_AUDIO

W, H, VH = 1080, 1350, 1920
MARGIN = 140


def crop_y(cy_list, default=285):
    """자막 중심 y 들이 모두 MARGIN 안쪽에 들어가는 4:5 창의 위쪽 y."""
    if not cy_list: return default
    lo = max(0, max(cy_list) + MARGIN - H)
    hi = min(VH - H, min(cy_list) - MARGIN)
    if lo > hi: return max(0, min(VH - H, int((min(cy_list) + max(cy_list)) / 2 - H / 2)))
    return int(min(max(default, lo), hi))


def segments(plan, wd):
    """[(start, end, [caption y...], text)] : 표지(titles) + 본문(main) 구간."""
    moved = {}
    log = os.path.join(wd, "safe_log.txt")
    if os.path.exists(log):
        for m in re.finditer(r"자막 ([\d.]+)s: \(\d+,\d+\) → \((\d+),(\d+)\)", open(log, encoding="utf-8").read()):
            moved[round(float(m.group(1)), 1)] = int(m.group(3))
    segs = []
    T = plan.get("titles") or []
    if T:
        segs.append((min(t["start"] for t in T), max(t["end"] for t in T), [t.get("y", 400) for t in T],
                     " / ".join(t["text"] for t in T)))
    prev_y = None
    for m in plan.get("main") or []:
        n = len(m.get("lines") or [1])
        txt = " ".join(l[0] for l in m.get("lines", []))
        if m.get("follow") is not None and segs and prev_y is not None:
            # 앞 자막 밑에 붙는 줄(시각+문장, 장소+설명) → 같은 장면으로 합친다
            y = moved.get(round(m["start"], 1), prev_y + m["follow"])
            s, e, ys, t = segs[-1]
            segs[-1] = (s, max(e, m["end"]), ys + [y - 30 * (n - 1), y + 30 * (n - 1)], t + " / " + txt)
            prev_y = y
            continue
        y = moved.get(round(m["start"], 1), m.get("y", 1450))
        segs.append((m["start"], m["end"], [y - 30 * (n - 1), y + 30 * (n - 1)], txt))
        prev_y = y
    return segs


def frame(video, t, out_png):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", out_png], check=True)
    return Image.open(out_png).convert("RGB")


def end_slide(bg, lines, fontfile, out):
    img = bg.filter(ImageFilter.GaussianBlur(0)).copy()
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(fontfile, 52)
    total = len(lines) * 70
    y = 330 - total // 2
    for ln in lines:
        w = d.textlength(ln, font=f)
        x = (W - w) / 2
        d.text((x + 2, y + 2), ln, font=f, fill=(0, 0, 0, 90))
        d.text((x, y), ln, font=f, fill="white")
        y += 70
    img.save(out, quality=97, subsampling=0)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("plan"); ap.add_argument("--slides", type=int, default=0)
    ap.add_argument("--end", default=""); ap.add_argument("--video", default="")
    a = ap.parse_args()
    plan = load_json(a.plan, {}); name = plan["name"]; foot = plan["footage"]
    src = a.video or os.path.join(foot, "완성", f"{name}.mp4")
    wd = os.path.join(foot, "릴스작업", name)
    segs = segments(plan, wd)
    # 1) 4:5 영상: 구간마다 자르는 위치
    ys = [(s, e, crop_y(c)) for s, e, c, _ in segs]
    bounds = []
    for i, (s, e, y) in enumerate(ys):
        lo = 0 if i == 0 else (ys[i - 1][1] + s) / 2
        bounds.append((lo, y))
    # 끝에서부터 if(lt(t,경계),앞 y, 뒤 y) 로 엮음
    expr = str(bounds[-1][1])
    for i in range(len(bounds) - 2, -1, -1):
        expr = f"if(lt(t\\,{bounds[i + 1][0]:.2f})\\,{bounds[i][1]}\\,{expr})"
    out_v = os.path.join(foot, "완성", f"{name}_4x5.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf", f"crop={W}:{H}:0:'{expr}'",
                    *HQ_VIDEO, *HQ_AUDIO, "-movflags", "+faststart", out_v], check=True)
    print("[4:5 영상]", out_v, " 자르는 위치:", [y for _, y in bounds])
    # 2) 캐러셀 사진
    cdir = os.path.join(foot, "완성", f"{name}_캐러셀"); os.makedirs(cdir, exist_ok=True)
    for f in os.listdir(cdir):
        if f.endswith(".jpg"): os.remove(os.path.join(cdir, f))
    pick = list(range(len(segs)))
    n_body = (a.slides - (1 if a.end else 0)) if a.slides else len(segs)
    if n_body < len(segs):
        body = list(range(1, len(segs)))
        k = n_body - 1
        sel = [body[round(i * (len(body) - 1) / max(1, k - 1))] for i in range(k)] if k > 1 else body[-1:]
        pick = [0] + sorted(set(sel))
    tmp = os.path.join(wd, "_frame.png"); k = 0; last = None
    for i in pick:
        s, e, cys, txt = segs[i]
        t = s + min(1.4, (e - s) * 0.55)              # 자막이 다 나타난 뒤
        img = frame(src, t, tmp); y = crop_y(cys)
        last = img.crop((0, y, W, y + H)); k += 1
        last.save(os.path.join(cdir, f"{k:02d}.jpg"), quality=97, subsampling=0)
        print(f"  {k:02d}.jpg  {t:.1f}s  y={y}  {txt[:50]}")
    if a.end:
        # 배경: 캐러셀에 안 쓴 장면 중 뒤쪽 것(앞 장과 같은 그림 반복 방지), 자막이 뜨기 직전 프레임
        unused = [i for i in range(1, len(segs)) if i not in pick]
        s, e, cys, _ = segs[unused[-1] if unused else -1]
        cut_t, acc = 0.0, 0.0                          # 이 장면 컷이 시작하는 시각 → 자막이 뜨기 전 가운데 프레임
        for c in plan.get("cuts") or []:
            if acc > s + 1e-3: break
            cut_t = acc; acc += float(c.get("dur") or c.get("len") or 0)
        img = frame(src, (cut_t + s) / 2 if s - cut_t > 0.2 else s - 0.04, tmp)
        bg = img.crop((0, crop_y([]), W, crop_y([]) + H)); k += 1
        style = (plan.get("titles") or [{}])[0].get("style", "caveat")
        fonts = load_json(os.path.join(HERE, "..", "styles", "presets.json"), {}).get("fonts", {})
        ff = os.path.join(FONT_DIR, fonts.get(style, style))
        end_slide(bg, a.end.split("|"), ff, os.path.join(cdir, f"{k:02d}.jpg"))
        print(f"  {k:02d}.jpg  마지막 장: {a.end}")
    os.path.exists(tmp) and os.remove(tmp)
    print(f"[캐러셀] {cdir} ({k}장)")


if __name__ == "__main__":
    main()
