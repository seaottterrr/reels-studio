"""영상 폴더 목록화 (증분).  사용: python3 index.py <영상폴더> [--force]

클립마다: 길이·해상도·촬영시각·GPS·오디오 유무 + 0.5초 간격 품질 점수(선명도, 흔들림, 밝기, 소리 크기)
+ 대표 장면 모음 그림(contact sheet).  결과: <영상폴더>/릴스작업/library.json, 릴스작업/sheets/*.jpg
장면 꼬리표(tags, desc)는 Claude가 sheet를 보고 tag.py 로 채운다. 이미 목록화한 파일(크기·수정시각 같음)은 건너뛴다.
"""
import os, sys, subprocess, time
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from common import probe, load_json, save_json, work_dir, VIDEO_EXT, FONT_DIR

SAMPLE_FPS = 2          # 품질 분석용 초당 프레임
SW, SH = 96, 170        # 분석용 축소 크기(세로)


def gray_frames(path, info):
    w, h = (SW, SH) if info["height"] >= info["width"] else (SH, SW)
    cmd = ["ffmpeg", "-v", "error", "-hwaccel", "videotoolbox", "-i", path,
           "-vf", f"fps={SAMPLE_FPS},scale={w}:{h},format=gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (w * h)
    return np.frombuffer(raw[: n * w * h], np.uint8).reshape(n, h, w).astype(np.float32)


def audio_rms(path, dur):
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    hop = int(8000 / SAMPLE_FPS); n = len(x) // hop
    if n == 0: return []
    r = np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(1))
    return [round(float(v), 4) for v in r]


def quality(frames):
    """per-sample sharpness (laplacian var), motion (mean abs diff to prev), brightness."""
    out = []
    prev = None
    for f in frames:
        lap = (-4 * f[1:-1, 1:-1] + f[:-2, 1:-1] + f[2:, 1:-1] + f[1:-1, :-2] + f[1:-1, 2:])
        sharp = float(lap.var())
        motion = float(np.abs(f - prev).mean()) if prev is not None else 0.0
        out.append([round(sharp, 1), round(motion, 2), round(float(f.mean()), 1)])
        prev = f
    return out


def good_windows(q, min_len=1.0):
    """연속해서 선명·안정·적당한 밝기인 구간(초) 목록."""
    if not q: return []
    sharp = np.array([s for s, _, _ in q]); mot = np.array([m for _, m, _ in q]); br = np.array([b for _, _, b in q])
    sthr = max(30.0, np.percentile(sharp, 35))
    ok = (sharp >= sthr) & (mot <= max(12.0, np.percentile(mot, 75))) & (br > 25) & (br < 235)
    wins, start = [], None
    for i, v in enumerate(list(ok) + [False]):
        if v and start is None: start = i
        if not v and start is not None:
            a, b = start / SAMPLE_FPS, i / SAMPLE_FPS
            if b - a >= min_len: wins.append([round(a, 2), round(b, 2)])
            start = None
    return wins


def contact_sheet(path, info, out, label):
    n = 6; d = info["duration"]
    tiles = []
    for k in range(n):
        t = d * (k + 0.5) / n
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1",
                              "-vf", "scale=200:-2", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        if raw:
            from io import BytesIO
            im = Image.open(BytesIO(raw)).convert("RGB")
            dr = ImageDraw.Draw(im); f = ImageFont.truetype(os.path.join(FONT_DIR, "Pretendard-Bold.otf"), 18)
            dr.rectangle([0, 0, 64, 24], fill="black"); dr.text((4, 1), f"{t:.1f}s", fill="yellow", font=f)
            tiles.append(im)
    if not tiles: return
    w, h = tiles[0].size
    sheet = Image.new("RGB", (w * len(tiles), h + 30), "black")
    for i, im in enumerate(tiles): sheet.paste(im.resize((w, h)), (i * w, 30))
    ImageDraw.Draw(sheet).text((6, 4), label, fill="white", font=ImageFont.truetype(os.path.join(FONT_DIR, "Pretendard-Bold.otf"), 20))
    sheet.save(out, quality=85)


def main():
    folder = os.path.abspath(sys.argv[1]); force = "--force" in sys.argv
    wd = work_dir(folder); sd = os.path.join(wd, "sheets"); os.makedirs(sd, exist_ok=True)
    lib_path = os.path.join(wd, "library.json")
    lib = load_json(lib_path, {"folder": folder, "clips": {}})
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith(VIDEO_EXT) and not f.startswith("."))
    new = 0
    for fn in files:
        p = os.path.join(folder, fn); st = os.stat(p)
        key = os.path.splitext(fn)[0]
        old = lib["clips"].get(key)
        if old and not force and old.get("size") == st.st_size and old.get("mtime") == int(st.st_mtime):
            continue
        t0 = time.time()
        info = probe(p)
        q = quality(gray_frames(p, info))
        rec = {**info, "file": fn, "size": st.st_size, "mtime": int(st.st_mtime),
               "q": q, "loud": audio_rms(p, info["duration"]) if info["has_audio"] else [],
               "good": good_windows(q),
               "tags": (old or {}).get("tags", []), "desc": (old or {}).get("desc", ""),
               "place": (old or {}).get("place", ""), "used_in": (old or {}).get("used_in", [])}
        for k2 in ("speech", "talk"):                       # 받아쓰기 결과는 유지 (yt_transcribe 가 다시 채움)
            if old and k2 in old: rec[k2] = old[k2]
        contact_sheet(p, info, os.path.join(sd, key + ".jpg"), f"{key}  {info['duration']:.1f}s  {(info['created'] or '')[:16]}")
        lib["clips"][key] = rec; new += 1
        save_json(lib_path, lib)
        print(f"[목록화] {key} {info['duration']:.1f}s 좋은구간 {len(rec['good'])}개 ({time.time()-t0:.1f}s)", flush=True)
    # 전체 장면 모음(태깅용): 8개씩 한 장
    keys = sorted(lib["clips"])
    print(f"완료: 새로 {new}개, 전체 {len(keys)}개 -> {lib_path}")
    untagged = [k for k in keys if not lib["clips"][k]["tags"]]
    if untagged: print("꼬리표 없음:", " ".join(untagged))


if __name__ == "__main__":
    main()
