"""인스타 앱에서 올릴 묶음 만들기 (트렌딩 음악은 앱에서만 붙일 수 있어서).

사용: python3 appbundle.py <plan.json> <게시 시각 "YYYY-MM-DD HH:MM"> <캡션.txt>
 → ~/Desktop/릴스/_게시/앱업로드/<MMDD_HHMM>_<이름>/
      01_영상.mp4  (4:5, 최고 화질 원본 그대로 복사)
      02.jpg …     (캐러셀 사진, 순서대로)
      캡션.txt     (위치·음악 고르는 법 포함)
아이폰으로 옮기기: 폴더째 AirDrop, 또는 사진 앱 앨범에 넣어 iCloud 동기화.
"""
import os, sys, re, json, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from common import HOME_DIR, parse_when


def main():
    if len(sys.argv) < 4: sys.exit(__doc__)
    plan = json.load(open(sys.argv[1], encoding="utf-8")); when = parse_when(sys.argv[2])
    name, foot = plan["name"], plan["footage"]
    done = os.path.join(foot, "완성")
    out = os.path.join(HOME_DIR, "앱업로드", f"{when:%m%d_%H%M}_{name}")
    if os.path.isdir(out): shutil.rmtree(out)
    os.makedirs(out)
    shutil.copy2(os.path.join(done, f"{name}_4x5.mp4"), os.path.join(out, "01_영상.mp4"))
    cdir = os.path.join(done, f"{name}_캐러셀")
    for i, f in enumerate(sorted(x for x in os.listdir(cdir) if re.fullmatch(r"\d{2}\.jpg", x)), start=2):
        shutil.copy2(os.path.join(cdir, f), os.path.join(out, f"{i:02d}.jpg"))
    shutil.copy2(sys.argv[3], os.path.join(out, "캡션.txt"))
    print(out)
    for f in sorted(os.listdir(out)): print("  ", f)


if __name__ == "__main__":
    main()
