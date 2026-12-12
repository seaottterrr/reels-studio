"""수평 감지: 컷 구간에서 프레임 3장을 뽑아 직선(수평선·물가·건물 기둥)의 기울기를 잰다.
detect(path, ss, L) -> (각도, 신뢰도). 각도는 화면이 시계 방향으로 기운 정도(도). 0이면 맞음."""
import subprocess, numpy as np, cv2

W, H = 540, 960

def _frame(path, t):
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf", vf,
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(H, W) if len(raw) == W * H else None

def _angles(g):
    g = cv2.GaussianBlur(g, (5, 5), 0)
    v = float(np.median(g)); lo, hi = int(max(10, 0.66 * v)), int(min(255, max(60, 1.33 * v + 40)))
    e = cv2.Canny(g, lo, hi)
    ls = cv2.HoughLinesP(e, 1, np.pi / 720, 60, minLineLength=W * 0.18, maxLineGap=8)
    out = []
    if ls is None: return out
    for x1, y1, x2, y2 in np.asarray(ls).reshape(-1, 4):
        dx, dy = x2 - x1, y2 - y1; ln = float(np.hypot(dx, dy))
        a = np.degrees(np.arctan2(dy, dx))
        a = (a + 90) % 180 - 90                          # -90..90
        if abs(a) <= 15: out.append((a, ln * 1.5))         # 수평 계열 (가중치 크게)
        elif abs(a) >= 75: out.append(((a - 90) if a > 0 else (a + 90), ln))   # 수직 계열 → 기울기로 환산
    return out

def detect(path, ss, L):
    allv = []
    for k in (0.2, 0.5, 0.8):
        g = _frame(path, ss + L * k)
        if g is not None: allv += _angles(g)
    if len(allv) < 4: return 0.0, 0.0
    a = np.array([x for x, _ in allv]); w = np.array([y for _, y in allv])
    o = np.argsort(a); a, w = a[o], w[o]; c = np.cumsum(w)
    med = float(a[np.searchsorted(c, c[-1] / 2)])
    near = np.abs(a - med) < 1.5
    conf = float(w[near].sum() / w.sum()) * min(1.0, w[near].sum() / (W * 3))
    return round(med, 2), round(conf, 2)

def fix_filter(angle, w=1080, h=1920):
    """기운 만큼 반대로 돌리고, 검은 모서리가 안 보이게 살짝 확대."""
    t = np.radians(abs(angle)); s = np.cos(t) + max(h / w, w / h) * np.sin(t)
    return (f"rotate={-np.radians(angle):.5f}:ow={w}:oh={h}:bilinear=1,"
            f"scale={int(w * s / 2) * 2 + 2}:{int(h * s / 2) * 2 + 2},crop={w}:{h},setsar=1")

if __name__ == "__main__":
    import sys
    print(detect(sys.argv[1], float(sys.argv[2]), float(sys.argv[3])))
