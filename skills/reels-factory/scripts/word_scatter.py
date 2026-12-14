"""One unfinished sentence on top + small words that pop in one by one and stay (refs/한문장_단어흩뿌리기).

python3 word_scatter.py <in.mp4> <out.mp4> <spec.json>
spec = {
  "head": [[["You ", 0], ["start", 1], [" ice baths", 0]], ...],   # lines of (text, italic)
  "head_y": 170, "head_size": 88, "head_gap": 1.12, "head_color": "#F4EFE3",
  "head_at": 0.0, "head_step": 0.12,                                # line-by-line appear
  "words": [["the quiet", 120, 720], ...],                          # text, x (left), y (top) on 1080x1920
  "word_size": 40, "word_at": 1.2, "word_every": 0.8, "word_font": "Pretendard-SemiBold.otf",
  "word_blink": [[0, 0.2]]                 # optional: on-windows (s) after each word's start, then gone
  "text_end": 10.0,                                                 # optional: all text gone from here, clean picture to the end
  "word_swap": true,                                                # optional: one spot, next word replaces the last with no gap (x null = centred on "word_cx", default middle)
}                                                                   # without either the words stay and pile up
Fonts from reels-kit/assets/fonts. Output keeps the input length; silent stereo track added (music in the app).
"""
import os, sys, json, subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter

FD = os.path.expanduser("~/.claude/skills/reels-kit/assets/fonts")
W, H = 1080, 1920


def shadowed(layer, blur=6, alpha=0.55):
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    sh.putalpha(layer.split()[3].filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * alpha)))
    return Image.alpha_composite(sh, layer)


def head_pngs(spec, tmp):
    name = spec.get("head_font", "InstrumentSerif-Regular.ttf"); reg = ImageFont.truetype(f"{FD}/{name}", spec.get("head_size", 88))
    ita = ImageFont.truetype(f"{FD}/InstrumentSerif-Italic.ttf", spec.get("head_size", 88)) if name == "InstrumentSerif-Regular.ttf" else reg
    col = spec.get("head_color", "#F4EFE3"); y = spec.get("head_y", 170)
    step = spec.get("head_size", 88) * spec.get("head_gap", 1.12); out = []
    for i, line in enumerate(spec["head"]):
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        tw = sum(d.textlength(t, font=ita if it else reg) for t, it in line); x = (W - tw) / 2
        for t, it in line:
            f = ita if it else reg; d.text((x, y + i * step), t, font=f, fill=col); x += d.textlength(t, font=f)
        p = f"{tmp}/head{i}.png"; shadowed(im, 7, 0.6).save(p)
        out.append((p, spec.get("head_at", 0.0) + i * spec.get("head_step", 0.12)))
    return out


def word_pngs(spec, tmp):
    f = ImageFont.truetype(f"{FD}/{spec.get('word_font', 'Pretendard-SemiBold.otf')}", spec.get("word_size", 40)); out = []
    for i, (t, x, y) in enumerate(spec["words"]):
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        if x is None:       # centred on word_cx (default: middle), kept inside the frame
            w = d.textlength(t, font=f); x = min(max((spec.get("word_cx") or W / 2) - w / 2, 40), W - 40 - w)
        d.text((x, y), t, font=f, fill="white")
        p = f"{tmp}/word{i}.png"
        for _ in range(spec.get("word_shadow", 1)): im = shadowed(im, 6, 0.75)   # raise on bright backgrounds
        im.save(p)
        out.append((p, spec.get("word_at", 1.2) + i * spec.get("word_every", 0.8)))
    return out


def run(src, out, spec):
    tmp = os.path.splitext(out)[0] + "_ws"; os.makedirs(tmp, exist_ok=True); part = f"{tmp}/part.mp4"
    layers = head_pngs(spec, tmp) + word_pngs(spec, tmp)
    args = ["ffmpeg", "-v", "error", "-y", "-i", src]
    for p, _ in layers: args += ["-loop", "1", "-i", p]
    args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    fc, last, nh, blink = [], "0:v", len(spec["head"]), spec.get("word_blink")
    for k, (_, t) in enumerate(layers):
        on = f"gte(t,{t:.3f})"
        if blink and k >= nh: on = "+".join(f"gte(t,{t + a:.3f})*lt(t,{t + b:.3f})" for a, b in blink)
        if spec.get("word_swap") and nh <= k < len(layers) - 1: on += f"*lt(t,{layers[k + 1][1]:.3f})"
        if spec.get("text_end"): on = f"({on})*lt(t,{spec['text_end']:.3f})"
        fc.append(f"[{last}][{k + 1}:v]overlay=0:0:shortest=1:enable='{on}'[v{k}]"); last = f"v{k}"
    fc.append(f"[{last}]format=yuv420p[vo]")
    args += ["-filter_complex", ";".join(fc), "-map", "[vo]", "-map", f"{len(layers) + 1}:a", "-shortest",
             "-c:v", "libx264", "-crf", os.environ.get("WS_CRF", "14"), "-g", "10", "-pix_fmt", "yuv420p",
             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
             "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", part]
    subprocess.run(args, check=True); os.replace(part, out)   # review page never sees a half-written file


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], json.load(open(sys.argv[3])))
