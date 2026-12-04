"""렌더 전에 계획 확인용 콘티 그림: 컷마다 첫 장면 + 시간 + 그때 나오는 자막·제목.
사용: python3 storyboard.py <plan.json> <출력.jpg>   (릴스 plan.json)
"""
import os, sys, subprocess
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from common import load_json, FONT_DIR


def main():
    P = load_json(sys.argv[1], None); out = sys.argv[2]; foot = P["footage"]
    f = ImageFont.truetype(os.path.join(FONT_DIR, "Pretendard-Bold.otf"), 15)
    fb = ImageFont.truetype(os.path.join(FONT_DIR, "Pretendard-Black.otf"), 22)
    tiles, t = [], 0.0
    files = {os.path.splitext(x)[0]: x for x in os.listdir(foot)}
    for c in P["cuts"][:40]:
        L = c["dur"]; src = os.path.join(foot, files.get(c["clip"], c["clip"] + ".MOV"))
        ss = c.get("ss", c.get("start", 0.3))
        if "ss" not in c and ss < 1:
            try: ss = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src])) * ss
            except Exception: ss = 0
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss + 0.1:.2f}", "-i", src, "-frames:v", "1", "-vf",
                              "scale=180:320:force_original_aspect_ratio=increase,crop=180:320", "-f", "image2pipe", "-vcodec", "png", "-"],
                             capture_output=True).stdout
        im = Image.open(BytesIO(raw)).convert("RGB") if raw else Image.new("RGB", (180, 320), "#333")
        tile = Image.new("RGB", (180, 400), "#111"); tile.paste(im, (0, 0)); d = ImageDraw.Draw(tile)
        mid = t + L / 2
        texts = [x["text"] for x in P.get("titles", []) if x["start"] <= mid < x["end"]]
        for m in P.get("main", []):
            if m["start"] <= mid < m["end"]:
                texts.append(" ".join(w["w"] for w in m["words"]) if m.get("words") else " ".join(l[0] for l in m["lines"]))
        d.rectangle([0, 0, 90, 20], fill="black"); d.text((4, 2), f"{t:.1f}s · {L:.1f}s", fill="#FFE033", font=f)
        y = 324
        for tx in texts[:2]:
            line = tx if len(tx) <= 11 else tx[:11] + "…"
            d.text((6, y), line, fill="white", font=f); y += 19
        tiles.append(tile); t += L
    cols = min(10, len(tiles)); rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 180, rows * 400 + 44), "black"); d = ImageDraw.Draw(sheet)
    d.text((10, 10), f"{P['name']}  ·  {t:.0f}초 · 컷 {len(P['cuts'])}개 · 룩 {P.get('look', '-')}  (확인 후 '승인' 단축어)", fill="white", font=fb)
    for i, im in enumerate(tiles): sheet.paste(im, ((i % cols) * 180, 44 + (i // cols) * 400))
    sheet.save(out, quality=82); print("[콘티]", out)


if __name__ == "__main__":
    main()
