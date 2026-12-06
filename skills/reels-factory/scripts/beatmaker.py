"""Self-made, copyright-free backing track on an exact BPM grid (for beat-cut previews or posting).
make(bpm, length_s, out_wav, drop_s=None, mood="house"|"chill", key_root=57)
 - before drop_s: filtered pad + riser, no drums; after: kick 4/4, clap 2&4, offbeat hats, offbeat bass, side-chained chords."""
import numpy as np, wave
SR = 48000
def _env(n, a=0.005, r=0.2):
    t = np.arange(n) / SR; e = np.minimum(1, t / a) * np.exp(-t / r); return e
def _lp(x, c):
    y = np.zeros_like(x); s = 0.0
    for i in range(len(x)): s += c * (x[i] - s); y[i] = s
    return y
def _lp_fast(x, c, k=2):
    for _ in range(k):
        # vectorised one-pole via IIR using scipy-free cumulative trick
        y = np.empty_like(x); s = 0.0
        a = c; b = 1 - c
        # chunked loop is fine for <30 s audio
        for i in range(0, len(x)):
            s = b * s + a * x[i]; y[i] = s
        x = y
    return x
def saw(f, n, ph=0.0):
    t = np.arange(n) / SR; return 2 * ((t * f + ph) % 1) - 1
def make(bpm, length_s, out, drop_s=None, mood="house", key_root=57):
    n = int(length_s * SR); L = np.zeros(n); R = np.zeros(n); beat = 60 / bpm
    rng = np.random.default_rng(7)
    mtof = lambda m: 440 * 2 ** ((m - 69) / 12)
    prog = [[0, 3, 7], [-4, 0, 3], [3, 7, 10], [-2, 2, 5]]  # i  VI  III  VII (minor)
    drop = drop_s if drop_s is not None else 0.0
    def put(buf, x, at, g):
        i = int(at * SR)
        if i >= n or i < 0: return
        j = min(n, i + len(x)); buf[i:j] += g * x[:j - i]
    t = np.arange(int(0.35 * SR)) / SR
    kick = np.sin(2 * np.pi * (45 + 110 * np.exp(-t * 35)) * t) * np.exp(-t * 7)
    clap = rng.standard_normal(int(0.18 * SR)) * _env(int(0.18 * SR), 0.002, 0.06)
    hat = rng.standard_normal(int(0.05 * SR)); hat = np.diff(np.concatenate([[0], hat])) * _env(len(hat), 0.001, 0.02)
    duck = np.ones(n)
    b = 0
    while b * beat < length_s:
        at = b * beat; bar = int(b // 4); ch = prog[bar % 4]
        post = at >= drop - 1e-6
        if post:
            kg = 1.0 if mood == "house" else 0.55
            put(L, kick, at, kg); put(R, kick, at, kg)
            i = int(at * SR); m = min(n, i + int(beat * 0.6 * SR))
            duck[i:m] = np.minimum(duck[i:m], 0.35 + 0.65 * np.linspace(0, 1, m - i) ** 0.6)
            if b % 2 == 1: put(L, clap, at, 0.35 if mood == "house" else 0.2); put(R, clap, at + 0.004, 0.35 if mood == "house" else 0.2)
            put(L, hat, at + beat / 2, 0.35); put(R, hat, at + beat / 2 + 0.002, 0.3)
            if mood == "house":
                put(L, hat, at + beat / 4 * 3, 0.12); put(R, hat, at + beat / 4, 0.12)
            # offbeat bass
            bn = int(beat / 2 * SR); f = mtof(key_root - 24 + ch[0])
            bs = (np.sin(2 * np.pi * f * np.arange(bn) / SR) + 0.3 * saw(f, bn)) * _env(bn, 0.004, 0.12)
            put(L, bs, at + beat / 2, 0.55); put(R, bs, at + beat / 2, 0.55)
        if b % 4 == 0:
            # chord pad for one bar
            cn = int(4 * beat * SR); pad = np.zeros(cn)
            for k, iv in enumerate(ch):
                f = mtof(key_root + iv)
                pad += saw(f * 1.003, cn, 0.1 * k) + saw(f * 0.997, cn, 0.3 * k)
            pad *= np.minimum(1, np.arange(cn) / (0.08 * SR)) * np.minimum(1, (cn - np.arange(cn)) / (0.05 * SR))
            put(L, pad, at, 0.06); put(R, np.roll(pad, 200), at, 0.06)
            if post and mood == "house":
                # chord stabs on the "and" of 2 and 4
                sn = int(0.18 * SR)
                for off in (1.5, 3.5):
                    st = np.zeros(sn)
                    for iv in ch: st += saw(mtof(key_root + 12 + iv), sn)
                    st *= _env(sn, 0.003, 0.07); put(L, st, at + off * beat, 0.05); put(R, st, at + off * beat + 0.006, 0.05)
        b += 1
    # pads/stabs/bass are ducked by the kick; low-pass the intro, riser into the drop
    L *= np.where(np.arange(n) / SR >= drop, duck, 1); R *= np.where(np.arange(n) / SR >= drop, duck, 1)
    if drop > 0:
        dn = int(drop * SR)
        k = np.ones(64) / 64
        L[:dn] = np.convolve(L[:dn], k, "same") * 1.4; R[:dn] = np.convolve(R[:dn], k, "same") * 1.4
        rs = rng.standard_normal(dn) * np.linspace(0, 1, dn) ** 3 * 0.18
        L[:dn] += rs; R[:dn] += rs
    if mood == "chill":
        k = np.ones(24) / 24; L = np.convolve(L, k, "same") * 1.2; R = np.convolve(R, k, "same") * 1.2
    # fade the last 0.15 s so the loop is clean
    fo = int(0.15 * SR); L[-fo:] *= np.linspace(1, 0, fo); R[-fo:] *= np.linspace(1, 0, fo)
    st = np.stack([L, R], 1); st = np.tanh(st * 1.4); st /= max(1e-6, np.abs(st).max()) / 0.89
    w = wave.open(out, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((st * 32767).astype(np.int16).tobytes()); w.close(); return out
if __name__ == "__main__":
    import sys; make(float(sys.argv[1]), float(sys.argv[2]), sys.argv[3], float(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != "-" else None, sys.argv[5] if len(sys.argv) > 5 else "house")
