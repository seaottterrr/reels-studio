"""자동 색 보정: 컷마다 밝기·대비·채도·화이트밸런스를 재서 같은 목표 톤으로 맞춘 뒤, 전체 룩(필터)을 얹는다.

- 목표 톤: 레퍼런스가 있으면 레퍼런스의 색 통계, 없으면 룩 기본값.
- 밤 장면(어두운 컷)은 일부러 어둡게 두고, 네온 색이 죽지 않게 화이트밸런스를 약하게만 건다.
- 결과는 ffmpeg 필터 문자열(colorchannelmixer + eq [+ vignette]).
사용(점검용): python3 grade.py <영상> <시작초> <길이> [룩]
"""
import subprocess, sys, math
import numpy as np

LOOKS = {   # 목표 밝기, 대비(표준편차), 채도, 따뜻함(R/B 비율 배수), 추가 대비·채도·비네트
    "travel": dict(luma=0.47, std=0.22, sat=0.30, warm=1.03, vign=False),
    "warm":   dict(luma=0.48, std=0.21, sat=0.30, warm=1.07, vign=False),
    "cool":   dict(luma=0.47, std=0.22, sat=0.27, warm=0.96, vign=False),
    "film":   dict(luma=0.45, std=0.19, sat=0.24, warm=1.04, vign=True),
    "vivid":  dict(luma=0.48, std=0.24, sat=0.36, warm=1.02, vign=False),
    "clean":  dict(luma=0.50, std=0.21, sat=0.27, warm=1.00, vign=False),
    "quiet":  dict(luma=0.36, std=0.17, sat=0.20, warm=1.03, vign=True),   # 문장노트: 어둡고 차분하게, 글이 잘 읽히게
    # 영화 색감 (refs/영화색감_marissa, 2026-12-05 사용자 지정): 깊은 검정, 강한 대비, 낮은 채도, 초록은 올리브로 죽이고, 밝은 곳은 살짝 차갑게.
    # 레퍼런스(밝기 0.24)보다 밝게 둔다: 여행의 바다·하늘이 탁해지지 않게.
    "cine":   dict(luma=0.47, std=0.23, sat=0.19, warm=1.02, vign=True,
                   extra="huesaturation=colors=g+y:saturation=-0.45:hue=-6:strength=1.5,"
                         "huesaturation=colors=c+b:saturation=-0.18,"
                         "curves=r='0/0 0.25/0.185 0.5/0.49 0.8/0.82 1/0.96':g='0/0 0.25/0.195 0.5/0.49 0.8/0.82 1/0.97':b='0/0.012 0.25/0.21 0.5/0.5 0.8/0.84 1/1'"),
    # 알프스 (2026-12-13 사용자 지정: 스위스 풍경은 더 밝고 화사하고 또렷하게). 그늘을 열고 하늘·풀색을 살리되 눈·구름의 흰색은 날리지 않는다.
    "alps":   dict(luma=0.55, std=0.23, sat=0.34, warm=0.99, vign=False,
                   extra="curves=all='0/0 0.12/0.125 0.3/0.345 0.55/0.615 0.8/0.845 0.93/0.945 1/0.99',"
                         "vibrance=intensity=0.22,"
                         "huesaturation=colors=r:saturation=-0.2,huesaturation=colors=b+c:saturation=0.08:intensity=-0.03"),
    # 샤모니 (2026-12-14 사용자 지정: 락블랑 캐러셀과 같은 영상미). 깊은 검정, 강한 대비, 낮은 채도, 올리브 초록, 차분한 파란 하늘, 또렷한 결. strength 0.8 로 쓴다.
    "chamonix": dict(luma=0.48, std=0.27, sat=0.18, warm=1.0, vign=False,
                   extra="curves=all='0/0.008 0.1/0.068 0.3/0.275 0.55/0.57 0.8/0.845 0.93/0.95 1/0.985',"
                         "huesaturation=colors=g+y:saturation=-0.22:hue=-4:strength=1.3,huesaturation=colors=c+b:saturation=-0.12:hue=8,"
                         "gradfun=1.2:16,unsharp=5:5:0.45:5:5:0"),
}


def frames_rgb(path, times, w=160):
    out = []
    for t in times:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.2f}", "-i", path, "-frames:v", "1",
                              "-vf", f"scale={w}:-2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if raw:
            a = np.frombuffer(raw, np.uint8).astype(np.float32) / 255
            out.append(a.reshape(-1, 3))
    return np.concatenate(out) if out else None


def stats(px):
    """luma 평균·표준편차, 채도, 중간톤 R/G/B 평균"""
    Y = px @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    sat = px.max(1) - px.min(1)
    mid = (Y > 0.12) & (Y < 0.88)
    m = px[mid].mean(0) if mid.sum() > 50 else px.mean(0)
    return {"luma": float(Y.mean()), "std": float(Y.std()), "sat": float(sat.mean()),
            "r": float(m[0]), "g": float(m[1]), "b": float(m[2])}


def clip_stats(path, ss, dur):
    px = frames_rgb(path, [ss + dur * 0.25, ss + dur * 0.7])
    return stats(px) if px is not None else None


def target_from(look="travel", ref_color=None):
    t = dict(LOOKS.get(look, LOOKS["travel"]))
    if ref_color:   # 레퍼런스 톤 쪽으로 (70%)
        for k in ("luma", "std", "sat"):
            if ref_color.get(k): t[k] = 0.3 * t[k] + 0.7 * ref_color[k]
        if ref_color.get("r") and ref_color.get("b"):
            t["warm"] = 0.3 * t["warm"] + 0.7 * max(0.9, min(1.15, (ref_color["r"] / max(0.05, ref_color["b"])) ** 0.5))
    return t


def grade_filter(st, target, strength=0.8):
    if not st or strength <= 0: return ""
    night = st["luma"] < 0.33          # 밤·실내 조명: 분위기(어두움, 조명 색) 유지
    # 화이트밸런스: 중간톤 회색 기준 (밤은 약하게)
    gray = (st["r"] + st["g"] + st["b"]) / 3
    wb = 0.1 if night else (0.35 if st["luma"] < 0.42 else 0.6)
    lim = 0.05 if night else 0.15
    gains = [min(1 + lim, max(1 - lim, (gray / max(0.03, v)) ** (wb * strength))) for v in (st["r"], st["g"], st["b"])]
    w = target["warm"] ** (0.5 * strength)
    gains[0] *= w; gains[2] /= w
    # 밝기: 감마로 목표 밝기 쪽으로 (밤은 목표를 낮춰 분위기 유지)
    T = min(0.36, st["luma"] * 1.1) if night else target["luma"]
    Y = min(0.95, max(0.03, st["luma"]))
    g = math.log(Y) / math.log(min(0.95, max(0.05, T)))
    g = 1 + (min(1.18 if st["luma"] < 0.42 else 1.45, max(0.72, g)) - 1) * strength   # 해 질 녘은 너무 밝히지 않음
    c = 1 + (min(1.22, max(0.9, (target["std"] / max(0.05, st["std"])) ** 0.5)) - 1) * strength
    s = 1 + (min(1.4, max(0.85, (target["sat"] / max(0.05, st["sat"])) ** 0.6)) - 1) * strength
    f = (f"colorchannelmixer=rr={gains[0]:.3f}:gg={gains[1]:.3f}:bb={gains[2]:.3f},"
         f"eq=contrast={c:.3f}:saturation={s:.3f}:gamma={g:.3f}")
    if target.get("extra"): f += "," + target["extra"]
    if target.get("vign"): f += ",vignette=angle=PI/5"
    return f


if __name__ == "__main__":
    p, ss, d = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    look = sys.argv[4] if len(sys.argv) > 4 else "travel"
    st = clip_stats(p, ss, d); print(st); print(grade_filter(st, target_from(look)))
