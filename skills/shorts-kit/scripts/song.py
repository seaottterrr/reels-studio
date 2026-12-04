"""노래 파일 분석: 템포(BPM)와 '처음 크게 터지는 지점(드롭)'을 찾는다.

사용: python3 song.py <노래.mp3> [--hit 3.0]
  --hit : 완성본에서 드롭이 와야 할 시각(초). 주면 plan.json의 music.start 값을 계산해 준다.
결과 예: BPM 144, 첫 드롭 19.7초 → "music": {"file": "노래.mp3", "start": 16.7}
"""
import subprocess, sys
import numpy as np

SR = 22050


def load(p):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def main():
    p = sys.argv[1]
    hit = float(sys.argv[sys.argv.index("--hit") + 1]) if "--hit" in sys.argv else None
    x = load(p)
    hop = 512; n = len(x) // hop
    fr = x[: n * hop].reshape(n, hop)
    rms = np.sqrt((fr ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(rms)
    t = np.arange(n) * hop / SR
    # 저음 에너지(킥) 기반 onset
    spec = np.abs(np.fft.rfft(fr * np.hanning(hop), axis=1))
    low = spec[:, 1:12].sum(1)
    flux = np.maximum(0, np.diff(np.log(spec + 1e-6), axis=0)).sum(1)
    flux = np.r_[0, flux]
    # BPM: onset 자기상관
    fps = SR / hop
    lowflux = np.r_[0, np.maximum(0, np.diff(np.log(low + 1e-6)))]
    f = flux / (flux.std() + 1e-9) + lowflux / (lowflux.std() + 1e-9)
    f = f - f.mean()
    ac = np.correlate(f, f, "full")[len(f) - 1:]
    def score(b):  # 박자 격자에 맞는 정도 (1박·2박·4박 자리 모두 봄)
        return sum(np.interp(k * 60 / b * fps, np.arange(len(ac)), ac) / k ** 0.5 for k in (1, 2, 4))
    cands = np.arange(80, 175, 0.5)
    bpm = cands[np.argmax([score(b) for b in cands])]
    # 드롭: 2초 창 평균 음량이 앞 4초보다 크게 뛰고 저음이 강해지는 첫 지점
    w = int(2 * fps); w4 = int(4 * fps)
    sm = np.convolve(db, np.ones(w) / w, "same")
    lo = np.convolve(np.log(low + 1e-6), np.ones(w) / w, "same")
    best, drop, drop_b = 0, None, 0.0
    for i in range(w4, n - w):
        jump = (sm[i:i + w].mean() - sm[i - w4:i].mean()) + 0.8 * (lo[i:i + w].mean() - lo[i - w4:i].mean())
        if jump > 4.5 and t[i] > 3:
            drop = t[i]; break
        if jump > best: best, drop_b = jump, t[i]
    if drop is None: drop = drop_b
    # 박자에 맞춰 반올림
    beat = 60 / bpm
    print(f"길이 {t[-1]:.1f}초, BPM 약 {bpm:.0f} (한 박 {beat:.3f}초), 첫 드롭 약 {drop:.1f}초")
    if hit is not None:
        st = max(0.0, drop - hit)
        print(f'plan.json → "music": {{"file": "{p.split("/")[-1]}", "start": {st:.2f}, "volume": 0.9}}  (완성본 {hit}초에 드롭)')


if __name__ == "__main__":
    main()
