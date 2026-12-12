"""Colour settings for the review page. index.html has the same maths (function tone), so the preview equals the result.
Every value is -100..100, 0 = unchanged."""
import os, json, subprocess, shutil
import feedback as fb

KEYS = ("light", "contrast", "high", "shadow", "sat", "warm", "tint", "fade")
DIR = os.path.join(fb.ROOT, "피드백"); RAW = os.path.join(DIR, "원본"); STATE = os.path.join(DIR, "색감.json")
ZERO = dict.fromkeys(KEYS, 0)


def clean(c): return {k: round(min(max(float((c or {}).get(k, 0)), -100), 100)) for k in KEYS}


def tone(v, ch, c):
    """One channel (0..1) before saturation. ch: 0 red, 1 green, 2 blue."""
    w, t = c["warm"] / 100, c["tint"] / 100
    v *= (1 + .14 * w + .05 * t, 1 + .02 * w - .08 * t, 1 - .14 * w + .05 * t)[ch]
    v = min(max(v, 0), 1) ** (2 ** (-.8 * c["light"] / 100))
    k = c["contrast"] / 100
    v = v + .8 * k * (3 * v * v - 2 * v ** 3 - v) if k > 0 else .5 + (v - .5) * (1 + .5 * k)
    v += c["shadow"] / 100 * v * (1 - v) ** 3 + c["high"] / 100 * v ** 3 * (1 - v)
    f = .14 * max(c["fade"], 0) / 100
    return min(max(f + v * (1 - f), 0), 1)


def rgb(r, g, b, c):
    r, g, b = tone(r, 0, c), tone(g, 1, c), tone(b, 2, c); y = .213 * r + .715 * g + .072 * b; s = 1 + c["sat"] / 100
    return tuple(min(max(y + (x - y) * s, 0), 1) for x in (r, g, b))


def table(c, n=33): return [rgb(r / (n - 1), g / (n - 1), b / (n - 1), c) for b in range(n) for g in range(n) for r in range(n)]


# ---------- originals: colour is always put on the untouched version, never on top of itself ----------
def sig(p): s = os.stat(p); return [s.st_size, s.st_mtime_ns]
def out(file): return os.path.join(fb.ROOT, file)
def raw(file): return os.path.join(RAW, file.strip("/").replace("/", "__"))
def states():
    try: return json.load(open(STATE, encoding="utf-8"))
    except (FileNotFoundError, ValueError): return {}


def put(file, st):
    d = states(); d.pop(file, None)
    if st: d[file] = st
    os.makedirs(DIR, exist_ok=True)
    with open(STATE + ".tmp", "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(STATE + ".tmp", STATE)


def clone(a, b):
    """Copy that shares disk space on a Mac."""
    os.makedirs(os.path.dirname(b), exist_ok=True)
    if subprocess.run(["cp", "-c", a, b], capture_output=True).returncode: shutil.copyfile(a, b)


def current(file, st=None):
    """Colour now in the file, or None when the file was replaced since."""
    st = st or states().get(file)
    return st if st and os.path.isfile(raw(file)) and st["sig"] == sig(out(file)) else None


def begin(file):
    st = current(file)
    if st: return st
    clone(out(file), raw(file)); return {"color": dict(ZERO), "speed": 1.0}


def probe(p, what, stream="v:0"):
    return subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", f"stream={what}", "-of", "csv=p=0", p], capture_output=True, text=True).stdout.strip()


def render(file, st, sh):
    """original + colour + speed -> the finished file. sh runs a command and can be stopped."""
    s, o, c = raw(file), out(file), clean(st["color"]); stem, ext = os.path.splitext(o); part = stem + ".part" + ext; cube = raw(file) + ".cube"
    plain = c == ZERO
    try:
        if ext.lower() in (".jpg", ".jpeg", ".png"):
            if plain: clone(s, part)
            else:
                from PIL import Image, ImageFilter
                with Image.open(s) as im:
                    keep = {k: im.info[k] for k in ("icc_profile", "exif") if k in im.info}
                    im.convert("RGB").filter(ImageFilter.Color3DLUT(33, table(c))).save(part, **({} if ext.lower() == ".png" else {"quality": 97, "subsampling": 0}), **keep)
        elif plain and st["speed"] == 1: clone(s, part)
        else:
            if probe(s, "color_transfer") in ("arib-std-b67", "smpte2084"): raise RuntimeError("휴대폰 HDR 원본이라 여기서 바꾸면 색이 틀어져요. 완성본에서 해 주세요.")
            vf = [] if st["speed"] == 1 else [f"setpts=PTS/{st['speed']}"]
            if not plain:
                with open(cube, "w") as f: f.write("LUT_3D_SIZE 33\n" + "\n".join("%.5f %.5f %.5f" % x for x in table(c)))
                q = cube.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")
                vf += ["scale=in_color_matrix=bt709:in_range=tv", "format=gbrp10le", f"lut3d=file='{q}':interp=tetrahedral", "scale=out_color_matrix=bt709:out_range=tv"]
            au = ["-an"] if not probe(s, "index", "a") else ["-c:a", "copy"] if st["speed"] == 1 else ["-af", f"atempo={st['speed']}", "-c:a", "aac", "-b:a", "192k"]
            sh(["ffmpeg", "-v", "error", "-y", "-i", s, "-vf", ",".join(vf + ["format=yuv420p"]), *au, "-c:v", "libx264", "-crf", "13", "-g", "10",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", part])
        os.replace(part, o); put(file, {"color": c, "speed": st["speed"], "sig": sig(o)})
    finally:
        for p in (part, cube):
            if os.path.exists(p): os.remove(p)
