"""촬영 묶음 정리: 폴더에 쏟아 넣은 영상·사진·스크린샷·음악을 종류별 폴더로 나누고 이름을 붙인다.
사용: python3 sort.py <폴더> [whisper모델=small]

  말하는장면/  영상 중 사람이 말하는 것 (받아쓰기로 판단)
  풍경/        말 없는 영상 (B-roll)
  사진/        카메라 사진
  스크린샷/    화면 캡처
  음악/        30초 이상 소리 파일
  효과음/      30초 미만 소리 파일
  기타/        그 밖의 파일
이름: 2026-10-31_1829_<꼬리표 또는 장소 또는 종류>.확장자  (같은 이름이면 _2, _3)
꼬리표(tags·place)가 library.json 에 있으면(Claude 모드에서 장면을 보고 붙임) 그걸 이름에 쓴다.
되돌리기용 기록: <폴더>/정리기록.txt (옛 이름 → 새 이름)
"""
import os, sys, json, shutil, subprocess, datetime, re
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import load_json, probe, VIDEO_EXT

PHOTO = (".jpg", ".jpeg", ".heic", ".png", ".webp", ".dng")
AUDIO = (".mp3", ".m4a", ".wav", ".aac", ".aif", ".aiff", ".flac", ".caf")
DIRS = {"talk": "말하는장면", "broll": "풍경", "photo": "사진", "shot": "스크린샷", "music": "음악", "sfx": "효과음", "etc": "기타"}
SCREEN_RATIOS = {round(h / w, 2) for w, h in [(1179, 2556), (1290, 2796), (1170, 2532), (1284, 2778), (1125, 2436), (828, 1792),
                                              (750, 1334), (1080, 2340), (1080, 2400), (1440, 3200), (2880, 1800), (1512, 982)]}


def created(path):
    out = subprocess.run(["mdls", "-raw", "-name", "kMDItemContentCreationDate", path], capture_output=True, text=True).stdout.strip()
    try:
        return datetime.datetime.strptime(out[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc).astimezone()
    except ValueError:
        return datetime.datetime.fromtimestamp(os.path.getmtime(path))


def photo_kind(path):
    name = os.path.basename(path).lower()
    if "screenshot" in name or "스크린샷" in name or "screen shot" in name: return "shot"
    try:
        from PIL import Image
        im = Image.open(path); exif = im.getexif()
        if exif.get(271) or exif.get(272): return "photo"         # 카메라 제조사·모델이 있으면 사진
        if path.lower().endswith(".png") and round(max(im.size) / min(im.size), 2) in SCREEN_RATIOS: return "shot"
    except Exception:
        pass
    return "shot" if path.lower().endswith(".png") else "photo"


def safe_label(s):
    s = re.sub(r"[\\/:*?\"<>|\n]+", " ", s).strip()
    return re.sub(r"\s+", "-", s)[:24] or "기타"


def main():
    folder = os.path.abspath(sys.argv[1]); model = sys.argv[2] if len(sys.argv) > 2 else "small"
    files = [f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f)) and not f.startswith(".") and f not in ("정리기록.txt", "진행상황.txt")
             and os.path.splitext(f)[0].strip() not in ("지금만들어", "지금 만들어", "make")]
    vids = [f for f in files if f.lower().endswith(VIDEO_EXT)]
    lib = {"clips": {}}
    if vids:   # 영상: 목록화 + 받아쓰기로 말하는 장면 구분
        subprocess.run([sys.executable, os.path.join(HERE, "index.py"), folder], check=True)
        yt = os.path.expanduser("~/.claude/skills/youtube-factory/scripts/yt_transcribe.py")
        if os.path.exists(yt): subprocess.run([sys.executable, yt, folder, model], check=True)
        lib = load_json(os.path.join(folder, "릴스작업", "library.json"), lib)
    log, counts = [], {}
    for f in sorted(files):
        p = os.path.join(folder, f); oext = os.path.splitext(f)[1]; ext = oext.lower(); key = os.path.splitext(f)[0]
        label = None
        if ext in VIDEO_EXT:
            c = lib["clips"].get(key, {})
            kind = "talk" if c.get("talk") else "broll"
            label = c.get("place") or "-".join((c.get("tags") or [])[:2]) or None
            when = None
            if c.get("created"):
                try: when = datetime.datetime.fromisoformat(c["created"].replace("Z", "+00:00"))
                except ValueError: when = None
            when = when or created(p)
        elif ext in PHOTO:
            kind = photo_kind(p); when = created(p)
        elif ext in AUDIO:
            try: d = probe(p)["duration"]
            except Exception: d = 0
            kind = "music" if d >= 30 else "sfx"; when = created(p); label = safe_label(key)
        else:
            kind = "etc"; when = created(p); label = safe_label(key)
        d = os.path.join(folder, DIRS[kind]); os.makedirs(d, exist_ok=True)
        base = f"{when:%Y-%m-%d_%H%M}_{safe_label(label or DIRS[kind])}"
        new, k = base + oext, 2
        while os.path.exists(os.path.join(d, new)): new = f"{base}_{k}{oext}"; k += 1
        shutil.move(p, os.path.join(d, new)); log.append(f"{f} → {DIRS[kind]}/{new}"); counts[DIRS[kind]] = counts.get(DIRS[kind], 0) + 1
    with open(os.path.join(folder, "정리기록.txt"), "a", encoding="utf-8") as fh:
        fh.write(f"# {datetime.datetime.now():%Y-%m-%d %H:%M}\n" + "\n".join(log) + "\n")
    shutil.rmtree(os.path.join(folder, "릴스작업"), ignore_errors=True)
    print("[정리] " + ", ".join(f"{k} {v}개" for k, v in counts.items()))


if __name__ == "__main__":
    main()
