"""4:5 캐러셀(영상 1 + 사진)을 원본 클립에서 바로, 한 번만 압축해서 만든다. 화질이 가장 좋은 길이다.

사용: python3 carousel_hq.py <plan.json> [--end "마지막 장 글 줄1|줄2"] [--out 폴더]
 → <폴더>/01_영상.mp4, 02.jpg …   (기본 폴더: <영상폴더>/완성/<이름>_캐러셀_HQ)
먼저 render.py 를 한 번 돌려 자막 그림(릴스작업/<이름>/caps)이 있어야 한다. 컷 길이나 자막을 바꾸면 render.py 부터 다시.

carousel.py 와 다른 점
- 9:16 완성본을 다시 자르지 않는다: 압축 한 번, 가로 클립은 1.78배가 아니라 1.25배만 확대.
- 색은 16비트로 계산하고 마지막에만 8비트로 줄인다(하늘에 띠가 생기지 않게).
- 컷에 더 쓸 수 있는 것: "x": 0~1 (가로 클립에서 왼쪽~오른쪽 어디를 보여 줄지) 또는 [[컷 시작부터 초, 0~1], …] 로 따라가기, "still": [초, 초] (사진을 뽑을 구간, 컷 시작부터).
- plan 에 "originals": "<폴더>" 를 쓰면 그 안의 같은 이름 원본을 먼저 쓴다(자막·계획은 그대로).
- 사진은 글자가 다 나온 동안 가장 또렷한 장면을 골라 원본에서 뽑는다.
"""
import os, sys, json, argparse, subprocess, numpy as np
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from common import load_json, probe, FONT_DIR, work_dir
import grade, srcq, carousel as C

W, H, FPS = C.W, C.H, 30
ENC = ["-c:v", "libx264", "-preset", "veryslow", "-crf", "12", "-profile:v", "high", "-level", "4.2", "-maxrate", "48M", "-bufsize", "60M", "-g", "60", "-bf", "2",
       "-x264-params", "aq-mode=3:aq-strength=0.9:deblock=-1,-1", "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
       "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart"]


def cube(chain, path, n=33):
    """색 보정 필터 묶음을 33칸 색표 하나로 굽는다 → 16비트로 입힐 수 있다."""
    g = np.round(np.linspace(0, 255, n)).astype(np.uint8); b, gg, r = np.meshgrid(g, g, g, indexing="ij")
    a = np.stack([r, gg, b], -1).reshape(n, n * n, 3); a = a.repeat(4, 0).repeat(4, 1)      # 한 색을 4x4 로 깔아 경계가 섞이지 않게
    raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{a.shape[1]}x{a.shape[0]}", "-i", "-", "-vf", f"format=gbrp,{chain},format=yuv444p,format=rgb24" if chain else "null",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], input=a.tobytes(), capture_output=True, check=True).stdout
    o = np.frombuffer(raw, np.uint8).reshape(a.shape)[1::4, 1::4].reshape(-1, 3) / 255
    with open(path, "w") as f: f.write(f"LUT_3D_SIZE {n}\n" + "\n".join("%.6f %.6f %.6f" % tuple(x) for x in o) + "\n")


def find(clip, dirs):
    """클립 파일 찾기. plan 에 "originals": 폴더 가 있으면 거기(아이폰 4K 원본)를 먼저 본다."""
    for d in filter(None, dirs):
        for f in sorted(os.listdir(d)):
            if os.path.splitext(f)[0] == clip and f.lower().endswith((".mov", ".mp4", ".m4v")): return os.path.join(d, f)
    sys.exit(f"{clip} 파일을 찾을 수 없어요")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("plan"); ap.add_argument("--end", default=""); ap.add_argument("--end-cut", type=int, default=-1, help="마지막 장 배경으로 쓸 컷 번호(0부터)"); ap.add_argument("--out", default=""); a = ap.parse_args()
    P = load_json(a.plan, {}); foot, name = P["footage"], P["name"]; wd = os.path.join(work_dir(foot), name); caps = os.path.join(wd, "caps")
    out = a.out or os.path.join(foot, "완성", f"{name}_캐러셀_HQ"); os.makedirs(out, exist_ok=True)
    rules = load_json(os.path.join(HERE, "..", "styles", "presets.json"), {}).get("rules", {}); G = P.get("grade") or {}; look = G.get("look", "travel")
    tgt = None
    if look != "none":
        tgt = grade.target_from(look, None); st = G.get("strength", 0.8)
        if not rules.get("vignette", True): tgt = dict(tgt, vign=False)
        if rules.get("grade_max") is not None: st = min(st, rules["grade_max"])
    segs = C.segments(P, wd); ins, vf, af, cuts, t = [], [], [], [], 0.0
    for i, c in enumerate(P["cuts"]):
        path = find(c["clip"], [P.get("originals"), foot]); L, ss = c["dur"], c["start"]
        w, h, mbps, _ = srcq.probe(path); w, h = probe(path)["width"], probe(path)["height"]; mid = t + L / 2
        y = next((C.crop_y(ys) for s, e, ys, _ in segs if s < t + L and e > t), C.crop_y([]))      # 이 컷 자막에 맞춘 자를 자리
        if w * 16 <= h * 9 * 1.02: geo = f"scale={W}:-2:flags=lanczos+accurate_rnd+full_chroma_int,crop={W}:{H}:0:{y}"; k = W / w      # 세로: 전과 같은 자리
        else:
            cw = min(w, int(h * W / H) // 2 * 2); X = c.get("x", 0.5); pts = X if isinstance(X, list) else [[0, X], [1, X]]
            ex = f"{pts[-1][1]}"
            for (t0, x0), (t1, x1) in reversed(list(zip(pts, pts[1:]))): ex = f"if(lt(t,{t1}),{x0}+{x1 - x0}*max(0,t-{t0})/{t1 - t0},{ex})"
            geo = f"crop={cw}:{h}:'(iw-ow)*({ex})':0,scale={W}:{H}:flags=lanczos+accurate_rnd+full_chroma_int"; k = H / h
        if c.get("level"): sys.exit("기울기 보정(level)이 있는 컷은 아직 안 돼요: carousel.py 를 쓰세요")
        lut = os.path.join(wd, f"hq_{i}.cube"); cube(grade.grade_filter(grade.clip_stats(path, ss, L), tgt, st) if tgt else "", lut)
        sharp = min(0.5, 0.2 + 0.5 * max(0, k - 1)); f0 = round(t * FPS)
        look_ = f"fps={FPS},setsar=1,{geo},cas={sharp:.2f}:planes=1,format=gbrp16le,lut3d='{lut}':interp=tetrahedral"
        print(f"{c['clip']}  {w}x{h} {mbps:.1f}Mbps  확대 {k:.2f}배  자를 자리 {y}", flush=True)
        ins += ["-ss", f"{ss}", "-t", f"{L + 0.2}", "-i", path, "-framerate", str(FPS), "-start_number", str(f0), "-t", f"{L}", "-i", os.path.join(caps, "%05d.png")]
        vf.append(f"[{2*i}:v]{look_},format=yuv444p10le,trim=end_frame={round(L*FPS)},setpts=PTS-STARTPTS[b{i}];[{2*i+1}:v]crop={W}:{H}:0:{y},format=yuva444p[c{i}];[b{i}][c{i}]overlay=0:0:format=yuv444p10:eof_action=pass[v{i}]")
        af.append(f"[{2*i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={L},asetpts=PTS-STARTPTS,afade=t=in:d=0.04,afade=t=out:st={L-0.06:.3f}:d=0.06,volume={P.get('audio', {}).get('ambient', 0.35)}[a{i}]")
        cuts.append((t, L, ss, path, look_, y, c.get("still"))); t += L
    n = len(cuts); T = t
    graph = ";".join(vf + af) + ";" + "".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vv][aa];[vv]fade=t=out:st={T-0.4:.2f}:d=0.4,scale=sws_dither=ed,format=yuv420p[vo];[aa]afade=t=out:st={T-0.8:.2f}:d=0.8,alimiter=limit=0.92[ao]"
    v = os.path.join(out, "01_영상.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", graph, "-map", "[vo]", "-map", "[ao]", "-r", str(FPS), *ENC, v], check=True); print(v, round(os.path.getsize(v) / 1e6, 1), "MB", flush=True)

    def stills(cut, lo, hi):          # 그 사이에서 가장 또렷한 장면
        t0, L, ss, path, look_, y, _ = cut; m = max(1, round((hi - lo) * FPS))
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss + lo - t0:.3f}", "-i", path, "-vf", look_.replace("crop=", "setpts=PTS+%.3f/TB,crop=" % (lo - t0), 1) + ",scale=sws_dither=ed,format=rgb24", "-fps_mode", "passthrough", "-frames:v", str(m), "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        fr = np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3); import cv2
        sc = [cv2.Laplacian(cv2.resize(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), (W // 2, H // 2), interpolation=cv2.INTER_AREA), cv2.CV_32F).var() for f in fr]; j = int(np.argmax(sc)); return Image.fromarray(fr[j]), lo + j / FPS
    no = 1
    for s, e, _, txt in segs:
        cut = next(c for c in cuts if c[0] <= s < c[0] + c[1]); e = min(e, cut[0] + cut[1]); lo, hi = (cut[0] + cut[6][0], cut[0] + cut[6][1]) if cut[6] else (min(s + 1.0, (s + e) / 2), e - 0.5); im, at = stills(cut, lo, hi)
        cap = Image.open(os.path.join(caps, f"{round((s + e) / 2 * FPS):05d}.png")).convert("RGBA").crop((0, cut[5], W, cut[5] + H)); im = im.convert("RGBA"); im.alpha_composite(cap); no += 1
        im.convert("RGB").save(os.path.join(out, f"{no:02d}.jpg"), quality=98, subsampling=0); print(f"{no:02d}.jpg  {at:.2f}s  {txt[:50]}", flush=True)
    if a.end:
        bg, _ = stills(cuts[a.end_cut], cuts[a.end_cut][0] + 0.1, cuts[a.end_cut][0] + 0.5); no += 1; fonts = load_json(os.path.join(HERE, "..", "styles", "presets.json"), {}).get("fonts", {}); style = (P.get("titles") or [{}])[0].get("style", "caveat")
        C.end_slide(bg, a.end.split("|"), os.path.join(FONT_DIR, fonts.get(style, style)), os.path.join(out, f"{no:02d}.jpg")); print(f"{no:02d}.jpg  마지막 장")


if __name__ == "__main__": main()
