"""수평 확인 그림: 완성 영상에서 장면마다 한 장씩 뽑아 가로 기준선을 그어 한 장으로 붙인다.
사용: python3 levelcheck.py <plan.json>  → 릴스작업/<이름>/level_check.jpg
자동 수평 맞춤(level.py)은 데크·난간·길 같은 원근 선에 속을 수 있다(2026-12-05 다합: 반듯한 화면을 7.8도 기울임).
그래서 게시 전에 이 그림을 눈으로 보고, 틀린 컷은 plan 의 cuts[i]["level"] 에 각도(숫자) 또는 false 를 적고 다시 렌더한다.
각도: 화면이 시계 방향으로 기운 정도(+)만큼 반대로 돌린다."""
import os, sys, json, subprocess
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)


def main():
    plan = json.load(open(sys.argv[1], encoding="utf-8")); name, foot = plan["name"], plan["footage"]
    src = os.path.join(foot, "완성", f"{name}.mp4"); wd = os.path.join(foot, "릴스작업", name)
    t, tiles = 0.0, []
    for i, c in enumerate(plan["cuts"]):
        L = float(c.get("dur") or c.get("len") or 3)
        tm = t + L * 0.5; t += L
        png = os.path.join(wd, "_lv.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{tm:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=360:640", png], check=True)
        im = Image.open(png).convert("RGB"); d = ImageDraw.Draw(im)
        for y in range(80, 640, 80): d.line([(0, y), (360, y)], fill=(255, 40, 40), width=1)
        d.rectangle([0, 0, 360, 22], fill=(0, 0, 0)); d.text((6, 5), f"{i + 1}. {c['clip']}  level={c.get('level', 'auto')}", fill="white")
        tiles.append(im); os.remove(png)
    cols = 5; rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (360 * cols, 640 * rows), "white")
    for k, im in enumerate(tiles): sheet.paste(im, ((k % cols) * 360, (k // cols) * 640))
    out = os.path.join(wd, "level_check.jpg"); sheet.save(out, quality=88); print(out)


if __name__ == "__main__":
    main()
