"""python3 pack.py [out.zip]   builds the folder to hand to someone else: opens in Claude Code, "실행해줘" starts it. Nothing personal goes in."""
import os, sys, json, shutil, subprocess, tempfile, urllib.request as u

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.dirname(HERE); FONTS = os.path.expanduser("~/.claude/skills/reels-kit/assets/fonts")
CODE = ("apply.py", "feedback.py", "look.py", "post.py", "refs.py", "server.py", "style.py", "subs.py", "suggest.py", "talk.py", "index.html", "fonts.py", "trends.json", "GUIDE.md")
OFL = "https://raw.githubusercontent.com/google/fonts/main/ofl/%s/OFL.txt"
FONT = {"anton": ["Anton-Regular.ttf"], "shadowsintolight": ["ShadowsIntoLight.ttf"], "instrumentserif": ["InstrumentSerif-Regular.ttf", "InstrumentSerif-Italic.ttf"], "gowunbatang": ["GowunBatang-Bold.ttf"], "nanumpenscript": ["NanumPenScript-Regular.ttf"], "orbit": ["Orbit-Regular.ttf"],
        "pretendard": ["Pretendard-SemiBold.otf", "Pretendard-Bold.otf", "Pretendard-Black.otf"]}
out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/Downloads/reels-review.zip"))
with tempfile.TemporaryDirectory() as t:
    d = f"{t}/reels-review"; os.makedirs(f"{d}/app/review"); os.makedirs(f"{d}/app/fonts"); os.makedirs(f"{d}/.claude")
    for n in CODE: shutil.copyfile(f"{APP}/{n}", f"{d}/app/review/{n}")
    for k, names in FONT.items():
        for n in names: shutil.copyfile(f"{FONTS}/{n}", f"{d}/app/fonts/{n}")
        lic = u.urlopen(OFL % k if k != "pretendard" else "https://raw.githubusercontent.com/orioncactus/pretendard/main/LICENSE", timeout=30).read(); open(f"{d}/app/fonts/{k}-OFL.txt", "wb").write(lic)
    shutil.copyfile(f"{HERE}/start.py", f"{d}/app/start.py"); shutil.copyfile(f"{HERE}/CLAUDE.md", f"{d}/CLAUDE.md"); shutil.copyfile(f"{HERE}/README.txt", f"{d}/README.txt")
    json.dump({"version": "0.0.1", "configurations": [{"name": "review", "runtimeExecutable": "python3", "runtimeArgs": ["app/start.py", "5188"], "port": 5188}]}, open(f"{d}/.claude/launch.json", "w"), indent=2)
    if os.path.exists(out): os.remove(out)
    subprocess.run(["zip", "-qrX", out, "reels-review"], cwd=t, check=True)
print(out, round(os.path.getsize(out) / 1e6, 1), "MB")
