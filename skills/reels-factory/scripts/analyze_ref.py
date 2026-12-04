"""레퍼런스 릴스 분석.  사용: python3 analyze_ref.py <레퍼런스.mp4> [이름]

측정: 컷 시점(장면 전환), 컷 길이 분포, 음악 템포·첫 드롭, 컷-박자 일치율, 컷별 장면 그림.
결과: ~/.claude/skills/reels-factory/refs/<이름>/ref.json, sheet.jpg(컷별 그림), frames/*.jpg(큰 그림)
ref.json 의 "style" 칸(자막 위치·크기·글씨체 느낌·색·효과·말투·스티커·구성)은 Claude가 그림을 보고 채운다.
"""
import os, sys, re, subprocess, statistics
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from common import probe, save_json, FONT_DIR
import grade

ROOT = os.path.expanduser("~/.claude/skills/reels-factory/refs")


def scene_cuts(path, thr=9.0):
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf",
                          f"scale=270:-2,scdet=threshold={thr},metadata=print:file=-", "-an", "-f", "null", "-"],
                         capture_output=True, text=True).stdout
    ts = [float(m) for m in re.findall(r"lavfi\.scd\.time=([\d.]+)", out)]
    cuts = []
    for t in ts:                       # 0.2초 안의 중복 제거
        if not cuts or t - cuts[-1] > 0.2: cuts.append(round(t, 3))
    return cuts


def audio_analysis(path):
    sr = 22050
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    if len(x) < sr: return None
    hop, win = 512, 1024; fps = sr / hop
    F, FL, prev = [], [], None
    lowbin = int(160 / (sr / win)) + 1                     # ~160Hz 아래 = 킥
    for i in range(0, len(x) - win, hop):
        s = np.log1p(np.abs(np.fft.rfft(x[i:i + win] * np.hanning(win))) * 10)
        d = np.zeros_like(s) if prev is None else np.maximum(0, s - prev)
        F.append(float(d.sum())); FL.append(float(d[:lowbin].sum())); prev = s
    F = np.array(F); F = (F - F.mean()) / (F.std() + 1e-9)
    FL = np.array(FL); FL = np.maximum(0, (FL - FL.mean()) / (FL.std() + 1e-9))
    n = len(F); Fp = np.maximum(F, 0)

    def comb(bpm):                       # 박자 격자 위 onset 평균이 가장 큰 위상
        period = fps * 60 / bpm
        best = (0.0, 0)
        for o in np.arange(0, period, 1.0):
            idx = np.arange(o, n, period).astype(int)
            s = Fp[idx].mean()
            if s > best[0]: best = (s, o)
        return best

    def prior(b):                        # 사람이 느끼는 템포는 120 근처가 흔함 (librosa 방식)
        return float(np.exp(-0.5 * (np.log2(b / 120.0) / 0.9) ** 2))
    cands = []
    for b in np.arange(70, 181, 0.5):
        s, o = comb(b)
        cands.append((s * b * prior(b), o, b))      # 평균×박자수(=합): 느린 배수 템포 쏠림 방지
    _, phase, tempo = max(cands)
    period = fps * 60 / tempo
    # 박 위치는 저음(킥) 기준으로 다시 잡는다 (엇박 하이햇에 끌리지 않게)
    phase = max(np.arange(0, period, 1.0), key=lambda o: FL[np.arange(o, n, period).astype(int)].mean())
    beats = [round((phase + k * period) / fps, 3) for k in range(int((n - phase) / period))]
    # 첫 드롭: 0.05초 RMS가 앞 2초 평균의 2.5배 이상이고 곡 최대 크기의 55% 이상인 첫 지점
    h2 = int(sr * 0.05); r = np.sqrt((x[: len(x) // h2 * h2].reshape(-1, h2) ** 2).mean(1))
    drop = None; peak = np.percentile(r, 98)
    for i in range(20, len(r)):
        if r[i] > 0.55 * peak and r[i] > 2.5 * r[max(0, i - 40):i].mean(): drop = round(i * 0.05, 2); break
    return {"bpm": round(float(tempo), 1), "beat_sec": round(60 / float(tempo), 3), "first_beat": beats[0] if beats else 0,
            "first_drop": drop, "loud_mean": round(float(r.mean()), 3), "beats": beats}


def structure(D, cuts, au_path, hook):
    """이야기 구간 나누기: 훅 / 전개 / 절정 / 마무리. 컷 밀도와 소리 크기로 절정을 찾는다."""
    sr = 8000
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", au_path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    W = 3.0; n = max(1, int(D // W))
    dens = np.array([sum(1 for c in cuts if k * W <= c < (k + 1) * W) for k in range(n)], float)
    loud = np.array([float(np.sqrt((x[int(k * W * sr):int((k + 1) * W * sr)] ** 2).mean() + 1e-12)) for k in range(n)]) if len(x) else np.zeros(n)
    score = dens / (dens.max() + 1e-9) + (loud / (loud.max() + 1e-9) if loud.max() > 0 else 0)
    h_end = min(D * 0.25, max(hook or 0, 1.5))
    # 절정: 전체의 약 20% 길이 창 중 컷 밀도+소리가 가장 센 곳 (중간 35%~88% 안에서), 마무리는 끝 12% 이상
    Wc = max(W, D * 0.2); best, c0 = -1, D * 0.5
    for st in np.arange(max(h_end, D * 0.35), max(h_end, D * 0.88 - Wc) + 0.01, W / 2):
        k0, k1 = int(st // W), max(int(st // W) + 1, int((st + Wc) // W))
        v = float(score[k0:k1].mean()) if k1 <= n else -1
        if v > best: best, c0 = v, st
    c1 = min(D * 0.88, c0 + Wc)
    secs = [("훅", 0, h_end), ("전개", h_end, c0), ("절정", c0, c1), ("마무리", c1, D)]
    out = []
    for role, a, b in secs:
        if b - a < 0.5: continue
        cc = [c for c in cuts if a <= c < b]
        out.append({"role": role, "start": round(a, 2), "end": round(b, 2), "rel": [round(a / D, 3), round(b / D, 3)],
                    "cuts": len(cc), "cut_mean": round((b - a) / (len(cc) + 1), 2)})
    return out


def speech_of(path):
    """레퍼런스에 말(내레이션)이 있으면 받아쓴다 (이야기 흐름·말투 참고용)."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    segs, _ = WhisperModel("small", device="cpu", compute_type="int8").transcribe(a, language=None, vad_filter=True,
                                                                                 condition_on_previous_text=False)
    out = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segs
           if s.no_speech_prob < 0.6 and s.avg_logprob > -1.0 and len(s.text.strip()) >= 2]
    return out


def frame_at(path, t, w):
    from io import BytesIO
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", path, "-frames:v", "1", "-vf", f"scale={w}:-2",
                          "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    return Image.open(BytesIO(raw)).convert("RGB") if raw else None


def main():
    path = os.path.abspath(sys.argv[1])
    name = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(ROOT, name); fr = os.path.join(out, "frames"); os.makedirs(fr, exist_ok=True)
    info = probe(path); D = info["duration"]
    cuts = scene_cuts(path)
    bounds = [0.0] + cuts + [D]
    shots = [round(b - a, 3) for a, b in zip(bounds, bounds[1:]) if b - a > 0.05]
    au = audio_analysis(path) if info["has_audio"] else None
    on_beat = None
    if au and cuts:
        bs = np.array(au["beats"]); tol = min(0.09, au["beat_sec"] * 0.2)
        hit = [c for c in cuts if len(bs) and np.min(np.abs(bs - c)) <= tol]
        on_beat = round(len(hit) / len(cuts), 2)
    # 컷별 그림 (가운데 시점) -> sheet, 큰 그림 일부
    tiles = []; f = ImageFont.truetype(os.path.join(FONT_DIR, "Pretendard-Bold.otf"), 16)
    mids = [(a + b) / 2 for a, b in zip(bounds, bounds[1:])]
    for i, t in enumerate(mids[:48]):
        im = frame_at(path, t, 180)
        if im is None: continue
        d = ImageDraw.Draw(im); d.rectangle([0, 0, 92, 20], fill="black"); d.text((3, 1), f"#{i+1} {t:.1f}s", fill="yellow", font=f)
        tiles.append(im)
        if i < 12 or i % 3 == 0:
            big = frame_at(path, t, 540)
            if big: big.save(os.path.join(fr, f"shot{i+1:02d}_{t:.1f}s.jpg"), quality=85)
    if tiles:
        cols = 8; w, h = tiles[0].size; rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * w, rows * h), "black")
        for i, im in enumerate(tiles): sheet.paste(im.resize((w, h)), ((i % cols) * w, (i // cols) * h))
        sheet.save(os.path.join(out, "sheet.jpg"), quality=85)
    # 색 통계 (컷 가운데 장면들의 중앙값) -> 색 보정 목표
    cols = []
    for t in mids[:40]:
        px = grade.frames_rgb(path, [t])
        if px is not None: cols.append(grade.stats(px))
    color = {k: round(float(np.median([c[k] for c in cols])), 3) for k in cols[0]} if cols else None
    story = structure(D, cuts, path, shots[0] if shots else None) if info["has_audio"] else structure(D, cuts, path, shots[0] if shots else None)
    speech = speech_of(path) if info["has_audio"] and "--no-speech" not in sys.argv else None
    if speech is not None:
        save_json(os.path.join(out, "transcript.json"), speech)
    ref = {
        "source": path, "name": name,
        "measured": {
            "duration": round(D, 2), "size": [info["width"], info["height"]], "fps": info["fps"],
            "cuts": cuts, "shot_count": len(shots), "shots": shots,
            "shot_mean": round(statistics.mean(shots), 2) if shots else None,
            "shot_median": round(statistics.median(shots), 2) if shots else None,
            "shot_min": min(shots) if shots else None, "shot_max": max(shots) if shots else None,
            "hook_len": shots[0] if shots else None,
            "music": {k: v for k, v in (au or {}).items() if k != "beats"} or None,
            "cuts_on_beat_ratio": on_beat,
            "color": color,
            "structure": story,
            "rhythm": [round(x / D, 4) for x in shots],
            "speech_ratio": round(sum(x["end"] - x["start"] for x in speech) / D, 2) if speech else 0.0,
            "speech_lines": len(speech or []),
        },
        "style": {
            "_fill_by_claude": "sheet.jpg와 frames/를 보고 채운다",
            "main_caption": {"position_y": None, "size": None, "font_feel": None, "colors": [], "stroke": None,
                             "effects": [], "line_len": None, "per_shot": None},
            "stickers": {"used": None, "kinds": [], "count_per_scene": None},
            "date_badge": None,
            "tone": None, "examples": [],
            "story": [], "transitions": None, "color_grade": None, "notes": "",
            "_story_help": "measured.structure 의 구간마다 {role, 무엇을 보여주나, 자막이 하는 말의 역할(질문/소개/감탄/정보/여운/CTA), 장면 전환 방식} 을 적는다. 말이 있으면 transcript.json 으로 이야기 흐름을 본다.",
        },
    }
    save_json(os.path.join(out, "ref.json"), ref)
    m = ref["measured"]
    print(f"[레퍼런스] {name}: {m['duration']}s, 컷 {m['shot_count']}개, 평균 {m['shot_mean']}s (중앙 {m['shot_median']}s, "
          f"최소 {m['shot_min']} 최대 {m['shot_max']}), 훅 {m['hook_len']}s")
    print("  구성:", " → ".join(f"{x['role']} {x['start']:.0f}-{x['end']:.0f}s(컷{x['cuts']})" for x in m["structure"]))
    if color: print(f"  색: 밝기 {color['luma']:.2f} 대비 {color['std']:.2f} 채도 {color['sat']:.2f} R/B {color['r']/max(0.01,color['b']):.2f}")
    if speech: print(f"  말: {len(speech)}문장 (말하는 비율 {m['speech_ratio']})")
    if m["music"]: print(f"  음악 {m['music']['bpm']} BPM, 첫 드롭 {m['music']['first_drop']}s, 컷-박자 일치 {on_beat}")
    print("  결과:", out)


if __name__ == "__main__":
    main()
