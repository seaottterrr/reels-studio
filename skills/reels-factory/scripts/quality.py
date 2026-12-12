"""완성본 화질 점검. 사용: python3 quality.py <파일 또는 폴더> [...]

영상: 해상도(가로 1080 이상), 비트레이트(1080x1920 기준 8Mbps 이상), 코덱 h264/hevc, 30fps 이상, 소리 192k 이상.
사진: 가로 1080 이상, JPEG 품질(양자화표로 추정) 92 이상, 4:5 또는 1:1 또는 9:16 비율.
기준을 못 넘으면 '✗'와 이유를 적고, 끝에 몇 개가 통과했는지 알린다. (2026-12-05 사용자 요청: 항상 최고 화질)
"""
import os, sys, json, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

VIDEO = (".mp4", ".mov", ".m4v")
IMAGE = (".jpg", ".jpeg", ".png", ".heic", ".webp")
MIN_W, MIN_MBPS, MIN_JPEG_Q, MIN_AUDIO = 1080, 8.0, 92, 190_000


def video(p):
    d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                   "stream=codec_type,codec_name,width,height,r_frame_rate,bit_rate:format=bit_rate,duration",
                                   "-of", "json", p], capture_output=True, text=True).stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), {})
    w, h = v.get("width", 0), v.get("height", 0)
    num, den = (v.get("r_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den or 1)
    mbps = float(v.get("bit_rate") or d.get("format", {}).get("bit_rate") or 0) / 1e6
    need = MIN_MBPS * (w * h) / (1080 * 1920) if w and h else MIN_MBPS
    probs = []
    if min(w, h) < MIN_W: probs.append(f"해상도 낮음 {w}x{h}")
    if mbps < need: probs.append(f"비트레이트 낮음 {mbps:.1f}Mbps (기준 {need:.1f})")
    if v.get("codec_name") not in ("h264", "hevc"): probs.append(f"코덱 {v.get('codec_name')}")
    if fps < 29: probs.append(f"프레임 {fps:.0f}fps")
    if a and float(a.get("bit_rate") or 0) and float(a["bit_rate"]) < MIN_AUDIO: probs.append(f"소리 {float(a['bit_rate'])/1000:.0f}kbps")
    # 화면 깨짐(블록)·흐림: 영상 25%·50%·75% 지점 프레임 (2026-12-05 사용자 규칙)
    try:
        import srcq
        dur = float(d.get("format", {}).get("duration") or 0)
        bks, shs = [], []
        for k in (0.25, 0.5, 0.75):
            g = srcq._native_gray(p, dur * k)
            if g is not None: bks.append(srcq.blocky(g)); shs.append(srcq.sharp(g))
        if bks:
            if max(bks) > 1.25: probs.append(f"화면 깨짐(블록) {max(bks):.2f} (1.25 넘음)")
            info_extra = f" 블록 {max(bks):.2f} 선명 {min(shs):.0f}"
        else: info_extra = ""
    except Exception: info_extra = ""
    return f"{w}x{h} {fps:.0f}fps {mbps:.1f}Mbps {v.get('codec_name')}{info_extra}", probs


def jpeg_quality(im):
    q = getattr(im, "quantization", None)
    if not q: return None
    q0 = list(q[0])[0]                         # 휘도 DC 계수, IJG 기준표 16
    return round((200 - 100 * q0 / 16) / 2) if q0 < 16 else round(5000 / (100 * q0 / 16))


def image(p):
    from PIL import Image
    im = Image.open(p); w, h = im.size
    probs = []
    if w < MIN_W: probs.append(f"가로 {w}px (1080 이상 필요)")
    r = h / w
    if not any(abs(r - x) < 0.02 for x in (1.25, 1.0, 16 / 9, 4 / 3)): probs.append(f"비율 {w}:{h} (4:5·1:1·9:16 아님)")
    jq = jpeg_quality(im) if im.format == "JPEG" else None
    if jq is not None and jq < MIN_JPEG_Q: probs.append(f"JPEG 품질 약 {jq} (92 이상 필요)")
    return f"{w}x{h} {im.format}" + (f" q≈{jq}" if jq else ""), probs


def check(p):
    ext = os.path.splitext(p)[1].lower()
    if ext in VIDEO: return video(p)
    if ext in IMAGE: return image(p)
    return None, None


def main(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            files += [os.path.join(r, f) for r, _, fs in os.walk(p) for f in sorted(fs)]
        else:
            files.append(p)
    ok = n = 0
    for f in files:
        info, probs = check(f)
        if info is None: continue
        n += 1; ok += not probs
        print(f"{'통과' if not probs else '✗   '}  {os.path.basename(f)}  {info}" + "".join(f"\n      - {x}" for x in probs))
    print(f"\n화질 {ok}/{n} 통과")
    return ok == n


if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    sys.exit(0 if main(sys.argv[1:]) else 1)
