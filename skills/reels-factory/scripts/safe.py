"""글자가 얼굴과 인스타 화면 버튼을 가리지 않게 자리를 고친다.

- 얼굴: 컷마다 2장면에서 YuNet(reels-kit 내장)으로 얼굴을 찾는다 (1080x1920 화면 기준 좌표).
- 인스타 릴스 화면에서 가려지는 곳: 위 상단바, 오른쪽 버튼 줄, 아래 계정·캡션·음악 줄.
자막·제목·스티커의 상자가 얼굴이나 이 영역과 겹치면 후보 자리 중 안 겹치는 곳으로 옮긴다.
"""
import os, subprocess
import numpy as np

KIT = os.path.expanduser("~/.claude/skills/reels-kit/assets/models/yunet.onnx")
W, H = 1080, 1920
# (x0, y0, x1, y1): 인스타 릴스 UI 가 덮는 곳 (기기마다 조금 다름, 넉넉히)
UI_ZONES = [(0, 0, 1080, 170), (945, 880, 1080, 1800), (0, 1560, 1080, 1920)]
_det = None


def _detector():
    global _det
    if _det is None:
        try:
            import cv2
            _det = cv2.FaceDetectorYN.create(KIT, "", (540, 960), 0.6)
        except Exception:
            _det = False
    return _det


def faces_in_cut(path, ss, L):
    det = _detector()
    if not det: return []
    import cv2
    boxes = []
    for t in (ss + L * 0.3, ss + L * 0.75):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf",
                              "scale=540:960:force_original_aspect_ratio=increase,crop=540:960", "-f", "rawvideo",
                              "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
        if len(raw) != 540 * 960 * 3: continue
        img = np.frombuffer(raw, np.uint8).reshape(960, 540, 3)
        _, f = det.detect(img)
        if f is None: continue
        for r in f:
            x, y, w, h = [float(v) * 2 for v in r[:4]]
            if w * h < 60 * 60: continue                    # 아주 작은 얼굴(멀리 있는 사람)은 무시
            boxes.append((x - w * 0.1, y - h * 0.25, x + w * 1.1, y + h * 1.15))   # 머리카락·턱까지 넉넉히
    return boxes


def busy_grid(path, ss, L):
    """화면을 40px 칸(가로 27 x 세로 48)으로 나눠, 흰 글씨를 얹기 나쁜 정도. 윤곽선이 많거나(복잡) 밝으면 높다."""
    grid = np.zeros((48, 27))
    for t in (ss + L * 0.3, ss + L * 0.75):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf",
                              "scale=270:480:force_original_aspect_ratio=increase,crop=270:480", "-f", "rawvideo",
                              "-pix_fmt", "gray", "-"], capture_output=True).stdout
        if len(raw) != 270 * 480: continue
        g = np.frombuffer(raw, np.uint8).reshape(480, 270).astype(np.float32)
        e = np.zeros_like(g); e[:-1, :-1] = np.abs(np.diff(g, axis=0))[:, :-1] + np.abs(np.diff(g, axis=1))[:-1, :]
        edge = e.reshape(48, 10, 27, 10).mean(axis=(1, 3)) / 12.0
        bright = np.clip((g.reshape(48, 10, 27, 10).mean(axis=(1, 3)) - 110) / 70.0, 0, 2.0)
        grid = np.maximum(grid, edge + bright)
    return grid


def calm_place(e, cuts):
    """빈 곳(하늘·바닥·어두운 벽)에 놓는다. 얼굴·인스타 버튼은 피한다. (cx, cy) 를 돌려준다."""
    cs = [c for c in cuts if c["t0"] < e["end"] and c["t1"] > e["start"]]
    for c in cs:
        if "busy" not in c: c["busy"] = busy_grid(c["path"], c["ss"], c["L"])
    faces = [f for c in cs for f in c["faces"]]
    xs = sorted({540, *[x for x in (int(e["w"] / 2 + 70), 360, 720, int(940 - e["w"] / 2)) if e["w"] / 2 + 60 <= x <= 940 - e["w"] / 2]})
    def score(p):
        b = box_at(p[0], p[1], e["w"], e["h"])
        r0, r1 = max(0, int(b[1] // 40)), min(48, int(b[3] // 40) + 1); c0, c1 = max(0, int(b[0] // 40)), min(27, int(b[2] // 40) + 1)
        busy = max((float(c["busy"][r0:r1, c0:c1].mean()) for c in cs), default=0)
        return bad_area(b, faces) / (e["w"] * e["h"]) * 5 + busy + abs(p[1] - e["cy"]) / 4000 + abs(p[0] - 540) / 3000
    return min(((x, y) for x in xs for y in range(300, 1460, 40)), key=score)


def overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def bad_area(box, faces):
    return sum(overlap(box, z) for z in UI_ZONES) + 2 * sum(overlap(box, f) for f in faces)


def box_at(cx, cy, w, h): return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def fix(elements, cuts, log):
    """elements: dict(kind, label, start, end, cx, cy, w, h). cx, cy 를 고쳐서 돌려준다.
    cuts: [{path, ss, L, t0, t1}] (faces 가 없으면 여기서 찾는다)"""
    for c in cuts:
        if "faces" not in c: c["faces"] = faces_in_cut(c["path"], c["ss"], c["L"])
    nf = sum(len(c["faces"]) > 0 for c in cuts)
    moved = 0
    for e in elements:
        if e.get("calm"):
            x, y = calm_place(e, cuts)
            if abs(y - e["cy"]) > 1 or abs(x - e["cx"]) > 1:
                log.append(f"{e['label']}: ({e['cx']:.0f},{e['cy']:.0f}) → ({x},{y}) 빈 곳에"); e["cx"], e["cy"] = x, y; moved += 1
            continue
        faces = [f for c in cuts if c["t0"] < e["end"] and c["t1"] > e["start"] for f in c["faces"]]
        cur = bad_area(box_at(e["cx"], e["cy"], e["w"], e["h"]), faces)
        if cur <= 0: continue
        if e["kind"] in ("main", "title"):
            cands = [(540, y) for y in (e["cy"], 1400, 1300, 1180, 1060, 620, 480, 360, 270)]
        else:
            cands = [(x, y) for y in (e["cy"], 300, 420, 560, 700, 860, 1000, 1150) for x in (e["cx"], 1080 - e["cx"], 250, 540, 800)]
        best = min(cands, key=lambda p: (bad_area(box_at(p[0], p[1], e["w"], e["h"]), faces),
                                         abs(p[1] - e["cy"]) + abs(p[0] - e["cx"])))
        if best != (e["cx"], e["cy"]):
            # 화면 밖으로 나가지 않게
            bx = min(W - e["w"] / 2 - 10, max(e["w"] / 2 + 10, best[0])); by = min(H - e["h"] / 2 - 10, max(e["h"] / 2 + 10, best[1]))
            after = bad_area(box_at(bx, by, e["w"], e["h"]), faces)
            if after < cur:
                log.append(f"{e['label']}: ({e['cx']:.0f},{e['cy']:.0f}) → ({bx:.0f},{by:.0f})"
                           + (" 얼굴 피함" if faces else " 인스타 버튼 영역 피함"))
                e["cx"], e["cy"] = bx, by; moved += 1
    return moved, nf
