"""Starts the review app from this folder: checks what it needs, prepares it once, then runs the local server."""
import os, sys, shutil, subprocess

HERE = os.path.dirname(os.path.abspath(__file__)); TOP = os.path.dirname(HERE); VENV = os.path.join(HERE, ".venv"); PORT = sys.argv[1] if len(sys.argv) > 1 else "5188"
os.environ["PATH"] += ":/opt/homebrew/bin:/usr/local/bin:" + os.path.expanduser("~/.local/bin")


def stop(m): print("\n[준비가 더 필요해요] " + m, flush=True); sys.exit(1)


if sys.platform != "darwin": stop("이 앱은 맥에서만 돼요.")
if sys.version_info < (3, 9): stop("파이썬 3.9 이상이 필요해요.")
if not (shutil.which("ffmpeg") and shutil.which("ffprobe")): stop("영상 도구 ffmpeg 가 없어요. 터미널에서 brew install ffmpeg 를 실행해 주세요. (brew 가 없으면 https://brew.sh)")
py = sys.executable
if subprocess.run([py, "-c", "import PIL"], capture_output=True).returncode:
    py = os.path.join(VENV, "bin", "python3")
    if not os.path.isfile(py) or subprocess.run([py, "-c", "import PIL"], capture_output=True).returncode:
        print("처음 한 번만 준비해요 (그림 도구 Pillow 받기)...", flush=True)
        if subprocess.run([sys.executable, "-m", "venv", VENV]).returncode or subprocess.run([py, "-m", "pip", "install", "-q", "Pillow"]).returncode: stop("Pillow 를 받지 못했어요. 인터넷을 확인하고 다시 시작해 주세요.")
root = os.path.join(TOP, "내 영상"); os.makedirs(root, exist_ok=True); topic = os.path.join(TOP, "주제.txt"); text = open(topic, encoding="utf-8").read().strip()[:300] if os.path.isfile(topic) else ""
env = {**os.environ, "REVIEW_SIMPLE": "1", "PYTHONDONTWRITEBYTECODE": "1", "REVIEW_FONTS": os.path.join(HERE, "fonts"), "REVIEW_TOPIC": f"계정 소개: {text}" if text else "계정의 주제는 영상을 보고 파악한다."}
env.setdefault("REVIEW_ROOT", root)
os.execve(py, [py, os.path.join(HERE, "review", "server.py"), PORT], env)
