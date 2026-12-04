"""효과 보드: 자막 등장 효과 16가지를 시간순 장면으로, 룩 6가지를 한 장 요약으로 그린다.
사용: python3 fx_board.py <출력.png>
"""
import os, sys
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import fx
from common import load_json, FONT_DIR

TS = [0.03, 0.1, 0.2, 0.35, 0.6, 1.0]
CW, CH = 230, 150


def font(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), size)


def label_img(text, f):
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1))); b = d.textbbox((0, 0), text, font=f)
    im = Image.new("RGBA", (b[2] - b[0] + 28, b[3] - b[1] + 20), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, im.width - 1, im.height - 1], 12, fill=(255, 224, 51, 255))
    d.text((14 - b[0], 10 - b[1]), text, font=f, fill="black"); return im


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "효과보드.png"
    fb, fs, ft = font("Pretendard-Black.otf", 30), font("Pretendard-Bold.otf", 17), font("Pretendard-Black.otf", 26)
    looks = {k: v for k, v in load_json(os.path.join(HERE, "..", "styles", "looks.json"), {}).items() if not k.startswith("_")}
    left = 250; rows = len(fx.EFFECTS)
    lh = 40 + 34 * len(looks)
    W = left + CW * len(TS) + 20; H = 90 + rows * (CH + 10) + lh + 40
    sheet = Image.new("RGB", (W, H), "#101014"); d = ImageDraw.Draw(sheet)
    d.text((20, 20), "릴스공장 효과 보드", font=fb, fill="white")
    for i, t in enumerate(TS): d.text((left + i * CW + 8, 62), f"{t:.2f}초", font=fs, fill="#999")
    lab = label_img("방콕 3일차", ft)
    y = 90
    for name, (desc, fit) in fx.EFFECTS.items():
        d.text((20, y + 30), name, font=ft, fill="#FFE033")
        d.text((20, y + 66), desc, font=fs, fill="white")
        d.text((20, y + 92), f"어울림: {fit}", font=fs, fill="#888")
        for i, t in enumerate(TS):
            cv = Image.new("RGBA", (CW - 10, CH), (40, 44, 56, 255))
            fx.animate(cv, lab, name, t, (CW - 10) / 2, CH / 2, 1.0)
            sheet.paste(cv.convert("RGB"), (left + i * CW, y))
        y += CH + 10
    y += 20; d.text((20, y), "룩 (받는 폴더 안의 폴더 이름 = 룩)", font=ft, fill="white"); y += 40
    for k, v in looks.items():
        desc = v.get("desc", "")
        d.text((20, y), k, font=ft, fill="#FFE033"); d.text((180, y + 5), desc, font=fs, fill="white"); y += 34
    sheet.save(out); print("[효과 보드]", out)


if __name__ == "__main__":
    main()
