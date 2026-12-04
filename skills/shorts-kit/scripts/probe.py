"""클립 폴더를 훑어 정보표와 장면 띠(contact sheet)를 만든다.

사용: python3 probe.py <영상폴더> [--frames 10]
결과: <영상폴더>/쇼츠작업/clips.json      (이름, 길이, 해상도, 촬영 날짜·시각, 소리 유무)
      <영상폴더>/쇼츠작업/sheets/전체.jpg  (클립마다 가운데 장면 1장, 이름표 포함)
      <영상폴더>/쇼츠작업/sheets/<이름>.jpg (클립 하나를 N등분한 장면 띠, 초 표시)
"""
import json, os, subprocess, sys
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont

EXT = (".mov", ".mp4", ".m4v")
SKIP = ("완성", "쇼츠작업", "릴스작업", "피부보정")
KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.expanduser("~/.claude/skills/reels-kit/assets/fonts/Pretendard-Bold.otf")


def ff(*a):
    return subprocess.run(["ffprobe", "-v", "error", *a], capture_output=True, text=True).stdout


def parse_when(s):
    """'2026-10-31T18:29:21+0700'(아이폰, 현지 시각) 또는 '...Z'(UTC) → 적힌 시각 그대로 datetime."""
    try:
        return datetime.fromisoformat(s.strip()[:19]) if s else None
    except Exception:
        return None


def info(p):
    j = json.loads(ff("-show_entries", "format=duration:format_tags:stream=codec_type,width,height:stream_tags=rotate",
                      "-show_entries", "stream_side_data=rotation", "-of", "json", p) or "{}")
    fmt = j.get("format", {}); tags = fmt.get("tags", {})
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), {})
    w, h = v.get("width", 0), v.get("height", 0)
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        rot = int(sd.get("rotation", 0) or 0)
    if abs(rot) == 90: w, h = h, w
    when = tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time")
    dt = parse_when(when)
    return {
        "file": os.path.basename(p),
        "dur": round(float(fmt.get("duration", 0) or 0), 2),
        "w": w, "h": h,
        "orient": "세로" if h > w else "가로",
        "audio": any(s.get("codec_type") == "audio" for s in j.get("streams", [])),
        "date": dt.strftime("%Y-%m-%d") if dt else None,
        "time": dt.strftime("%H:%M") if dt else None,
    }


def grab(p, t, w=216):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", p, "-frames:v", "1",
                        "-vf", f"scale={w}:-2", "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True)
    from io import BytesIO
    try:
        return Image.open(BytesIO(r.stdout)).convert("RGB")
    except Exception:
        return Image.new("RGB", (w, w * 16 // 9), (40, 40, 40))


def label(im, text, size=22):
    d = ImageDraw.Draw(im); f = ImageFont.truetype(FONT, size)
    tw = d.textlength(text, font=f)
    d.rectangle((0, 0, tw + 12, size + 10), fill=(0, 0, 0))
    d.text((6, 3), text, font=f, fill=(255, 230, 50))


def main():
    folder = os.path.abspath(os.path.expanduser(sys.argv[1]))
    n = int(sys.argv[sys.argv.index("--frames") + 1]) if "--frames" in sys.argv else 10
    work = os.path.join(folder, "쇼츠작업"); sheets = os.path.join(work, "sheets")
    os.makedirs(sheets, exist_ok=True)
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith(EXT) and not f.startswith("."))
    clips = []
    thumbs = []
    for f in files:
        p = os.path.join(folder, f); c = info(p); clips.append(c)
        d = c["dur"] or 1
        frames = [grab(p, d * (i + 0.5) / n) for i in range(n)]
        fw, fh = frames[0].size
        strip = Image.new("RGB", (fw * n, fh), (0, 0, 0))
        for i, fr in enumerate(frames):
            fr = fr.resize((fw, fh)); label(fr, f"{d * (i + 0.5) / n:.1f}s", 18); strip.paste(fr, (i * fw, 0))
        strip.save(os.path.join(sheets, os.path.splitext(f)[0] + ".jpg"), quality=80)
        mid = frames[n // 2].resize((fw, fh)); label(mid, f"{os.path.splitext(f)[0]} {d:.0f}s", 18)
        thumbs.append(mid)
        print(f"{f:22s} {c['dur']:6.1f}s {c['w']}x{c['h']} {c['orient']} {c['date'] or '-'} {c['time'] or ''} {'소리' if c['audio'] else '무음'}")
    if thumbs:
        cols = 8; fw, fh = thumbs[0].size; rows = (len(thumbs) + cols - 1) // cols
        sheet = Image.new("RGB", (fw * cols, fh * rows), (0, 0, 0))
        for i, t in enumerate(thumbs):
            sheet.paste(t.resize((fw, fh)), ((i % cols) * fw, (i // cols) * fh))
        sheet.save(os.path.join(sheets, "전체.jpg"), quality=82)
    json.dump(clips, open(os.path.join(work, "clips.json"), "w"), ensure_ascii=False, indent=1)
    total = sum(c["dur"] for c in clips)
    print(f"\n클립 {len(clips)}개, 합계 {total:.0f}초 → {work}")


if __name__ == "__main__":
    main()
