"""저작권 걱정 없는 자작 배경음악 (120BPM 트로피컬 하우스, 직접 합성).
사용: python3 music.py <출력.wav> [길이초=38] [seed=7]
구성(한 마디=2초): 인트로 2마디 → 드롭A → 브레이크(라이저) → 드롭B(더 크게) → 드롭A → 마지막 히트.
첫 드롭은 항상 4.0초. 컷·자막을 박자(0.5초 단위)에 맞추면 딱 떨어진다.
"""
import sys, numpy as np, wave

SR = 44100
BPM = 120
BEAT = 60 / BPM
BAR = BEAT * 4
TOTAL = float(sys.argv[2]) if len(sys.argv) > 2 else 38.0
N = int(SR * (TOTAL + 1.5))
L = np.zeros(N); R = np.zeros(N)
rng = np.random.default_rng(int(sys.argv[3]) if len(sys.argv) > 3 else 7)

def at(t): return int(t * SR)
def add(sig, t, gl=1.0, gr=None):
    gr = gl if gr is None else gr
    i = at(t); j = min(N, i + len(sig))
    if i >= N: return
    L[i:j] += sig[:j - i] * gl; R[i:j] += sig[:j - i] * gr

def env(n, a=0.002, d=0.2):
    t = np.arange(n) / SR
    e = np.exp(-t / d)
    na = max(1, int(a * SR)); e[:na] *= np.linspace(0, 1, na)
    return e

def lp(x, cutoff):
    a = np.exp(-2 * np.pi * cutoff / SR); y = np.zeros_like(x); s = 0.0
    for i in range(len(x)):
        s = (1 - a) * x[i] + a * s; y[i] = s
    return y

def hp(x): return np.append(x[0], np.diff(x))

def note_hz(semi_from_a4): return 440.0 * 2 ** (semi_from_a4 / 12)

# --- drum samples
def kick():
    n = int(0.35 * SR); t = np.arange(n) / SR
    f = 45 + 95 * np.exp(-t * 28)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * 7) * 1.0
def clap():
    n = int(0.22 * SR); x = rng.standard_normal(n)
    x = hp(hp(x)) * 0.25
    e = env(n, 0.001, 0.07)
    for k in (0.0, 0.011, 0.022):
        e += np.roll(env(n, 0.001, 0.012), int(k * SR)) * 0.6
    return x * e * 0.55
def hat(open_=False):
    n = int((0.18 if open_ else 0.05) * SR); x = hp(hp(rng.standard_normal(n)))
    return x * env(n, 0.001, 0.06 if open_ else 0.015) * 0.10
def shaker():
    n = int(0.06 * SR); x = hp(rng.standard_normal(n))
    return x * env(n, 0.004, 0.02) * 0.05
K, C, HC, HO, SH = kick(), clap(), hat(), hat(True), shaker()

# --- tonal
def saw(f, n, detune=0.0):
    t = np.arange(n) / SR
    out = np.zeros(n)
    for d in (-detune, 0, detune):
        ph = (t * f * (1 + d)) % 1.0
        out += 2 * ph - 1
    return out / 3
def pluck(f, dur=0.32, bright=4200):
    n = int(dur * SR)
    x = saw(f, n, 0.006) + 0.5 * np.sign(np.sin(2 * np.pi * f * np.arange(n) / SR))
    x = lp(x, bright) * env(n, 0.002, 0.16)
    return x * 0.22
def bass(f, dur=0.22):
    n = int(dur * SR); t = np.arange(n) / SR
    x = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t)
    x = np.tanh(1.6 * x) * env(n, 0.004, 0.12)
    return x * 0.42
def pad(freqs, dur):
    n = int(dur * SR); x = sum(saw(f, n, 0.01) for f in freqs) / len(freqs)
    x = lp(x, 1800)
    e = np.minimum(1, np.arange(n) / (0.05 * SR)) * np.minimum(1, (n - np.arange(n)) / (0.1 * SR))
    return x * e * 0.10

# chords (A minor: Am F C G), semitones from A4
CH = [[-12, -9, -5], [-16, -12, -9], [-21, -17, -14], [-14, -10, -7]]
ROOT = [-24, -28, -21, -26]
# hook melody, 2 bars in 16th steps (A minor pentatonic: A C D E G)
MEL = {0: 7, 3: 7, 6: 5, 8: 3, 10: 0, 12: 3, 14: 5,
       16: 7, 19: 10, 22: 7, 24: 5, 26: 3, 28: 0, 30: 3}

S16 = BEAT / 4
NB = max(4, int(TOTAL / (60 / BPM * 4)))
BRK = max(3, int(NB * 0.58))          # 브레이크 위치(전체의 약 60%)
def section(bar):
    if bar < 2: return "intro"
    if bar < BRK: return "A"
    if bar < BRK + 1: return "break"
    if bar < BRK + 5: return "B"
    return "A"

nbars = int(TOTAL / BAR)
duck = np.ones(N)
for bar in range(nbars):
    t0 = bar * BAR; sec = section(bar); ci = bar % 4
    full = sec in ("A", "B")
    # pads always (soft in intro)
    add(pad([note_hz(s) for s in CH[ci]], BAR), t0, 0.9 if full else 0.7, 1.0 if full else 0.8)
    for b in range(4):
        tb = t0 + b * BEAT
        if full:
            add(K, tb, 0.95)
            k = at(tb); kk = min(N, k + int(0.25 * SR))
            duck[k:kk] = np.minimum(duck[k:kk], 0.35 + 0.65 * np.linspace(0, 1, kk - k) ** 0.7)
            if b in (1, 3): add(C, tb, 0.9, 1.0)
            add(HO, tb + BEAT / 2, 0.8, 1.0)
            add(bass(note_hz(ROOT[ci])), tb + BEAT / 2)
            for s in (1, 3): add(SH, tb + s * S16, 1.0, 0.7)
        else:
            add(HC, tb + BEAT / 2, 0.6, 0.8)
    # melody: every bar in A/B/intro (intro filtered darker), doubled octave in B
    half = (bar % 2) * 16
    for step in range(16):
        st = half + step
        if st in MEL:
            f = note_hz(MEL[st])
            bright = 1500 if sec == "intro" else (6000 if sec == "B" else 4200)
            p = pluck(f, bright=bright)
            tt = t0 + step * S16
            add(p, tt, 0.75, 0.95)
            add(p * 0.35, tt + 3 * S16, 0.95, 0.4)       # dotted echo, panned
            if sec == "B": add(pluck(f * 2, 0.25, 7000) * 0.45, tt, 0.6, 0.6)
    # risers + snare rolls into drops
    if sec in ("intro", "break") and (bar == 1 or sec == "break"):
        n = int(BAR * SR); t = np.arange(n) / SR
        noise = hp(rng.standard_normal(n)) * (t / BAR) ** 2 * 0.12
        sweep = np.sin(2 * np.pi * np.cumsum(200 + 1400 * (t / BAR) ** 2) / SR) * (t / BAR) ** 2 * 0.06
        add(noise + sweep, t0)
        for s in range(8, 16):                      # snare roll, 16ths then 32nds, rising
            add(C * (0.25 + 0.06 * (s - 8)), t0 + s * S16)
        for s in range(24, 32):
            add(C * 0.55, t0 + s * S16 / 2)

# final hit
endt = nbars * BAR
add(K, endt, 1.0); add(C, endt, 0.8)
add(pad([note_hz(s) for s in CH[0]], 1.4), endt, 1.0)
add(pluck(note_hz(-12), 1.2, 3000), endt, 0.9)

# sidechain: apply duck to non-drum content approximately by ducking whole mix lightly
L *= 0.75 + 0.25 * duck; R *= 0.75 + 0.25 * duck
mix = np.stack([L, R], 1)
mix = np.tanh(mix * 1.3)
mix /= np.max(np.abs(mix)) / 0.89
fade = int(1.2 * SR); mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
out = sys.argv[1]
with wave.open(out, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix * 32767).astype("<i2").tobytes())
print("wrote", out, f"{len(mix)/SR:.1f}s", "bars", nbars)
