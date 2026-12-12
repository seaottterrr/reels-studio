"""원본 클립 화질 진단: 해상도·비트레이트·선명도(라플라시안)·블록 깨짐(8px 경계 차이).
사용: python3 srcq.py <plan.json> [...]   → 컷마다 한 줄, 낮으면 '보정 필요'
render.py 가 같은 함수(diagnose)를 불러 낮은 컷에 업스케일·보정을 건다."""
import os, sys, json, subprocess, numpy as np

def _gray(path, t, w=1080, h=1920):
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=bicubic,crop={w}:{h}"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf", vf,
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w).astype(np.float32) if len(raw) == w * h else None

def _native_gray(path, t):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip().split(",")
    w, h = int(out[0]), int(out[1])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8)[: w * h].reshape(h, w).astype(np.float32) if len(raw) >= w * h else None

def probe(path):
    d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height,bit_rate,codec_name:stream_tags=rotate:stream_side_data=rotation:format=bit_rate",
                                   "-of", "json", path], capture_output=True, text=True).stdout or "{}")
    s = (d.get("streams") or [{}])[0]
    br = float(s.get("bit_rate") or d.get("format", {}).get("bit_rate") or 0)
    return int(s.get("width", 0)), int(s.get("height", 0)), br / 1e6, s.get("codec_name")

def sharp(g):
    import cv2
    return float(cv2.Laplacian(g, cv2.CV_32F).var())

def blocky(g):
    """8px 격자 경계의 차이 / 격자 안쪽 차이. 1.0 근처면 정상, 1.3 넘으면 블록 깨짐."""
    dx = np.abs(np.diff(g, axis=1)); cols = np.arange(dx.shape[1])
    edge = dx[:, cols % 8 == 7].mean(); inner = dx[:, cols % 8 != 7].mean() + 1e-6
    return float(edge / inner)

def diagnose(path, t):
    w, h, mbps, codec = probe(path)
    short = min(w, h)
    g = _gray(path, t); gn = _native_gray(path, t)
    s = sharp(g) if g is not None else 0
    b = blocky(gn) if gn is not None else 1
    need = []
    if short < 1080: need.append(f"해상도 {w}x{h}")
    px = w * h / (1080 * 1920)
    if mbps and mbps < 6 * max(px, 0.3): need.append(f"원본 비트레이트 {mbps:.1f}Mbps")
    if b > 1.25: need.append(f"블록 깨짐 {b:.2f}")
    if s < 60: need.append(f"흐림 {s:.0f}")
    return dict(w=w, h=h, mbps=round(mbps, 1), sharp=round(s), block=round(b, 2), need=need)

def main():
    for p in sys.argv[1:]:
        plan = json.load(open(p, encoding="utf-8")); foot = plan["footage"]
        print("==", plan["name"])
        lib = json.load(open(os.path.join(foot, "릴스작업", "library.json"), encoding="utf-8")).get("clips", {})
        for c in plan.get("cuts", []):
            k = c["clip"]; e = lib.get(k) or next((v for kk, v in lib.items() if kk.split(".")[0] == k), {})
            path = e.get("path") if isinstance(e, dict) else None
            if not path or not os.path.isabs(path):
                cand = [os.path.join(r, f) for r, _, fs in os.walk(foot) if "완성" not in r and "릴스작업" not in r
                        for f in fs if f.split(".")[0] == k]
                path = cand[0] if cand else None
            if not path: print("  ?", k); continue
            d = diagnose(path, float(c.get("start", 0)) + float(c.get("dur", 3)) / 2)
            print(f"  {k:<12} {d['w']}x{d['h']} {d['mbps']}Mbps 선명 {d['sharp']} 블록 {d['block']}  " + ("보정 필요: " + ", ".join(d["need"]) if d["need"] else "괜찮음"))

if __name__ == "__main__":
    main()
