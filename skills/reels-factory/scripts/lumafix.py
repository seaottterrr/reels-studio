"""Even out brightness between neighbouring cuts so fast montages don't strobe.
smooth(segs, win=5, amount=0.75, max_step=10): measures each segment's mean luma, builds a moving-average target,
pulls each segment `amount` of the way toward it with a gamma curve (re-encodes in place), and finally makes sure
no two neighbours differ by more than max_step."""
import subprocess, re, os, math, statistics
def yavg(p):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-vf", "scale=64:-2,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"], capture_output=True, text=True).stdout
    v = [float(x) for x in re.findall(r"YAVG=([\d.]+)", r)]; return statistics.mean(v) if v else 128
def smooth(segs, win=5, amount=0.75, max_step=10):
    y = [yavg(s) for s in segs]; n = len(y); h = win // 2
    tgt = [statistics.mean(y[max(0, i - h):i + h + 1]) for i in range(n)]
    want = [yi + amount * (ti - yi) for yi, ti in zip(y, tgt)]
    for i in range(1, n):  # cap the step between neighbours
        want[i] = min(max(want[i], want[i - 1] - max_step), want[i - 1] + max_step)
    for s, yi, wi in zip(segs, y, want):
        if abs(wi - yi) < 1.5: continue
        g = math.log(max(wi, 8) / 255) / math.log(max(yi, 8) / 255)   # gamma that moves the mean to wi
        tmp = s + ".tmp.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", s, "-vf", f"lutyuv=y='clip(255*pow(val/255\\,{g:.4f})\\,0\\,255)'",
                        "-c:v", "libx264", "-crf", "12", "-g", "10", "-pix_fmt", "yuv420p", tmp], check=True)
        os.replace(tmp, s)
    return list(zip([round(v) for v in y], [round(v) for v in want]))

def gammas_for(ys, win=5, amount=0.75, max_step=10):
    """Same smoothing as smooth(), but returns one gamma per cut (1.0 = untouched) to put in a filter graph."""
    n = len(ys); h = win // 2
    tgt = [statistics.mean(ys[max(0, i - h):i + h + 1]) for i in range(n)]
    want = [y + amount * (t - y) for y, t in zip(ys, tgt)]
    for i in range(1, n):
        want[i] = min(max(want[i], want[i - 1] - max_step), want[i - 1] + max_step)
    out = []
    for y, w in zip(ys, want):
        g = 1.0 if abs(w - y) < 1.5 else math.log(max(w, 8) / 255) / math.log(max(y, 8) / 255)
        out.append(min(1.6, max(0.6, g)))
    return out, [round(w) for w in want]

def measure_chain(path, ss, L, chain):
    """Mean luma of a cut after its own filter chain (sampled 4x a second at 64 px)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{L:.3f}", "-i", path, "-vf",
                        f"{chain},fps=4,scale=64:-2,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"],
                       capture_output=True, text=True).stdout
    v = [float(x) for x in re.findall(r"YAVG=([\d.]+)", r)]; return statistics.mean(v) if v else 110
