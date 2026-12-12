"""Review notes shared by the review page and Claude.

python3 feedback.py list [--all]            open notes (--all: done ones too)
python3 feedback.py shot <id> <out.jpg>     the noted frame, with the marked spot circled
python3 feedback.py done <id> "what changed"
"""
import os, sys, json, time, fcntl, tempfile, subprocess, uuid
from contextlib import contextmanager

ROOT = os.path.realpath(os.path.expanduser(os.environ.get("REVIEW_ROOT", "~/Desktop/릴스/_게시")))
STORE = os.path.join(ROOT, "피드백", "피드백.json")


@contextmanager
def locked():
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with open(STORE + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


def load():
    try:
        with open(STORE, encoding="utf-8") as f: return json.load(f)
    except FileNotFoundError: return []


def save(notes):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(STORE))
    with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(notes, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STORE)


def add(file, t, text, x=None, y=None, **more):
    n = {"id": uuid.uuid4().hex[:6], "file": file, "t": t, "x": x, "y": y, "text": text, "status": "open",
         "created": time.strftime("%Y-%m-%d %H:%M"), "reply": "", "done_at": "", **more}
    with locked(): notes = load(); notes.append(n); save(notes)
    return n


def change(nid, **kw):
    with locked():
        notes = load(); hit = next((n for n in notes if n["id"] == nid), None)
        if hit: hit.update(kw); save(notes)
    return hit


def remove(nid):
    with locked():
        notes = load(); left = [n for n in notes if n["id"] != nid]
        if len(left) != len(notes): save(left)
    return len(left) != len(notes)


def clock(t): return "전체" if t is None else f"{int(t // 60)}:{t % 60:05.2f}"


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "list":
        shown = [n for n in load() if "--all" in sys.argv or n["status"] == "open"]
        for n in sorted(shown, key=lambda n: (n["file"], n["t"] or 0)):
            spot = "" if n["x"] is None else f"  위치 x={n['x']:.0%} y={n['y']:.0%}"
            print(f"[{n['id']}] {'✓' if n['status'] == 'done' else '·'} {n['file']}  {clock(n['t'])}{spot}\n      {n['text']}" + (f"\n      레퍼런스: {n['ref']}" + (f"  (레시피: {n['recipe']})" if n.get("recipe") else "  (아직 레시피 없음)") if n.get("ref") else ""))
        print(f"{len(shown)}개")
    elif cmd == "shot":
        from PIL import Image, ImageDraw
        n = next(n for n in load() if n["id"] == sys.argv[2]); src = os.path.join(ROOT, n["file"])
        seek = [] if n["t"] is None else ["-ss", str(n["t"])]
        subprocess.run(["ffmpeg", "-v", "error", "-y", *seek, "-i", src, "-frames:v", "1", "-q:v", "2", sys.argv[3]], check=True)
        if n["x"] is not None:
            im = Image.open(sys.argv[3]).convert("RGB"); w, h = im.size; r = w * 0.025; cx, cy = n["x"] * w, n["y"] * h
            ImageDraw.Draw(im).ellipse((cx - r, cy - r, cx + r, cy + r), outline="#ff3b30", width=max(4, w // 150)); im.save(sys.argv[3], quality=92)
        print(sys.argv[3])
    elif cmd == "done":
        n = change(sys.argv[2], status="done", reply=sys.argv[3] if len(sys.argv) > 3 else "", done_at=time.strftime("%Y-%m-%d %H:%M"))
        print("완료" if n else "그런 메모가 없음"); sys.exit(0 if n else 1)
    else: sys.exit(__doc__)
