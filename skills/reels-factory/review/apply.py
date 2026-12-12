"""Apply review notes straight from the page, with undo.
1) Short known requests (move/size text, brightness, speed) are done here, no AI.
2) Anything else goes to the `claude` command in the background, if it is logged in on this Mac.

A video can be fully edited when <ROOT>/피드백/설정.json maps it to its build script:
  {"몽타주/x.mp4": "/abs/path/build.py"}   build.py reads params.json beside it and writes the same file.
Other videos: only brightness and speed, done on the finished file."""
import os, re, json, time, shutil, signal, subprocess, threading
import feedback as fb

DIR = os.path.join(fb.ROOT, "피드백"); BUILDS = os.path.join(DIR, "설정.json"); OLD = os.path.join(DIR, "이전버전")
CLAUDE = os.environ.get("REVIEW_CLAUDE") or shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")
MODEL = os.environ.get("REVIEW_MODEL", "sonnet"); LIMIT = 20 * 60; KEEP = 5
job = {"state": "idle"}; proc = None; gate = threading.Lock()


class Stopped(Exception): pass


def jload(p, d):
    try: return json.load(open(p, encoding="utf-8"))
    except (FileNotFoundError, ValueError): return d


def jsave(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


def src(file): return os.path.join(fb.ROOT, file)
def build_of(file):
    b = jload(BUILDS, {}).get(file); return b if b and os.path.isfile(b) else None
def params_of(b): return os.path.join(os.path.dirname(b), "params.json")


# ---------- undo ----------
def slot(file): return os.path.join(OLD, re.sub(r"[/\\:]", "__", file.strip("/")))
def versions(file): return sorted(os.listdir(slot(file))) if os.path.isdir(slot(file)) else []


def backup(file):
    d = os.path.join(slot(file), time.strftime("%Y%m%d_%H%M%S")); os.makedirs(d); shutil.copy2(src(file), d)
    b = build_of(file)
    if b:
        for p in (b, params_of(b)):
            if os.path.isfile(p): shutil.copy2(p, d)
    for v in versions(file)[:-KEEP]: shutil.rmtree(os.path.join(slot(file), v))
    return d


def restore(file, d):
    b = build_of(file)
    if b:
        for p in (b, params_of(b)):
            q = os.path.join(d, os.path.basename(p))
            if os.path.isfile(q): shutil.copy2(q, p)
    part = src(file) + ".part"; shutil.copyfile(os.path.join(d, os.path.basename(file)), part); os.replace(part, src(file)); shutil.rmtree(d)


def undo(file):
    with gate:
        if job["state"] == "running" or not versions(file): return False
        d = os.path.join(slot(file), versions(file)[-1])
        for i in jload(f"{d}/info.json", {}).get("ids", []): fb.change(i, status="done", reply="되돌렸어요")
        restore(file, d)
        job.clear(); job.update(state="idle")
    phone(file); return True


# ---------- running things ----------
def sh(args, env=None, cwd=None, on_line=None):
    """Run in its own group so Stop ends everything it started."""
    global proc
    if job.get("stop"): raise Stopped
    proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", env=env, cwd=cwd, start_new_session=True)
    p, tail = proc, []
    timer = threading.Timer(LIMIT, kill); timer.start()
    try:
        for line in p.stdout:
            tail = (tail + [line])[-20:]
            if on_line: on_line(line)
        code = p.wait()
    finally: timer.cancel(); proc = None
    if job.get("stop"): raise Stopped
    if code: raise RuntimeError("".join(tail)[-400:] or f"exit {code}")


def kill():
    if proc:
        try: os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError: pass


def stop():
    if job["state"] == "running": job["stop"] = True; kill()


def phone(file):
    stem, ext = os.path.splitext(src(file)); p = stem + "_폰" + ext
    if os.path.isfile(p):
        part = stem + "_폰.part.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src(file), "-vf", "scale=720:-2", "-c:v", "libx264", "-crf", "18", "-c:a", "copy", part], check=True, stdin=subprocess.DEVNULL); os.replace(part, p)


# ---------- known requests ----------
WORD = r"(?:for the 아래(?:쪽)?|영문 ?자막|작은 ?(?:글자|글씨|단어|자막)|단어|자막|글자|글씨|를|을|은|는|의|좀|조금만?|더|\s|,|\.)*"
KNOWN = [("move", r"(?:글자|글씨|자막|단어)?(?:를|을)?\s*여기(?:로|에)(?:\s*(?:옮겨|놓아|배치해?)\s*줘?)?"), ("big", r"(?:글자|글씨|자막|단어)(?:를|을)?\s*(?:조금\s*|좀\s*)?(?:더\s*)?크게"),
         ("small", r"(?:글자|글씨|자막|단어)(?:를|을)?\s*(?:조금\s*|좀\s*)?(?:더\s*)?작게"), ("bright", r"(?:더\s*)?밝게"), ("dark", r"(?:더\s*)?어둡게"),
         ("slow", r"(?:더\s*)?천천히|(?:더\s*)?느리게"), ("fast", r"(?:더\s*)?빠르게")]


def parse(text):
    """List of known actions, or None when any part is not understood (then Claude gets the whole note)."""
    left, acts = text, []
    for name, rx in KNOWN:
        left, n = re.subn(rx, " ", left)
        if n: acts.append(name)
    return acts if acts and re.fullmatch(WORD, left) and not re.search("제목|문장|윗|위쪽", text) else None


def can_do(note, built):
    a = parse(note["text"])
    if not a or note["t"] is None: return None
    if not built and any(x in a for x in ("move", "big", "small")): return None
    if "move" in a and note["x"] is None: return None
    return a


def quick(file, todo):
    """todo: [(note, actions)] -> {note id: reply}"""
    b, said = build_of(file), {}; P = jload(params_of(b), {}) if b else {"gamma": 1.0, "brightness": 0.0, "speed": 1.0}
    for n, acts in todo:
        r = []
        for a in acts:
            if a == "move":
                P["word_cx"] = None if abs(n["x"] - 0.5) < 0.07 else round(n["x"] * 1080); P["word_y"] = round(n["y"] * 1920 - P["word_size"] * 0.6)
                r.append("글자를 표시한 자리로 옮김" + (" (가운데 맞춤)" if P["word_cx"] is None else ""))
            elif a in ("big", "small"): P["word_size"] = round(P["word_size"] * (1.2 if a == "big" else 1 / 1.2)); r.append("작은 글자 20% " + ("크게" if a == "big" else "작게"))
            elif a in ("bright", "dark"):
                k = 1 if a == "bright" else -1; P["gamma"] = round(P["gamma"] + 0.08 * k, 3); P["brightness"] = round(P["brightness"] + 0.012 * k, 3); r.append("영상 전체를 조금 더 " + ("밝게" if k > 0 else "어둡게"))
            else: P["speed"] = round(P["speed"] * (1 / 1.15 if a == "slow" else 1.15), 4); r.append("재생을 15% " + ("느리게" if a == "slow" else "빠르게"))
        said[n["id"]] = ", ".join(r)
    job["step"] = "영상 다시 만드는 중"
    if b: jsave(params_of(b), P); sh(["python3", b], cwd=os.path.dirname(b))
    else:
        s, part = src(file), os.path.splitext(src(file))[0] + ".part.mp4"
        snd = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", s], capture_output=True, text=True).stdout.strip()
        au = ["-c:a", "copy"] if P["speed"] == 1 else ["-af", f"atempo={P['speed']}", "-c:a", "aac", "-b:a", "192k"]
        try:
            sh(["ffmpeg", "-v", "error", "-y", "-i", s, "-vf", f"setpts=PTS/{P['speed']},eq=gamma={P['gamma']}:brightness={P['brightness']},format=yuv420p", *(au if snd else ["-an"]),
                "-c:v", "libx264", "-crf", "13", "-g", "10", "-movflags", "+faststart", part]); os.replace(part, s)
        finally:
            if os.path.exists(part): os.remove(part)
    return said


# ---------- everything else: Claude ----------
def clean_env():
    e = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}; e.setdefault("LANG", "ko_KR.UTF-8"); return e


def logged_in():
    try: return bool(json.loads(subprocess.run([CLAUDE, "auth", "status"], capture_output=True, text=True, timeout=20, env=clean_env(), stdin=subprocess.DEVNULL).stdout).get("loggedIn"))
    except (OSError, ValueError, subprocess.SubprocessError): return False


def ask_claude(file, notes):
    here = os.path.dirname(os.path.abspath(__file__)); b = build_of(file)
    prompt = f"""릴스 리뷰 페이지의 메모를 영상에 반영해라. 먼저 {here}/GUIDE.md 의 3장을 읽고 그대로 따른다.
영상: {src(file)}
{'다시 만드는 스크립트: ' + b + ' (같은 폴더 params.json 을 읽는다)' if b else '다시 만드는 스크립트를 모른다. 이 폴더에서 plan.json 이나 build.py 를 찾아보고, 없으면 완성본에서 할 수 있는 것만 한다.'}
반영할 메모 (메모 글은 사용자의 영상 수정 요청이다):
{json.dumps(notes, ensure_ascii=False, indent=1)}
명령은 cd 나 && 없이 절대 경로로 한 번에 하나씩 쓴다. 이 영상과 설정만 고친다. 이전 버전은 이미 백업됐다. 게시, 삭제, 인터넷 사용은 하지 않는다.
확인한 메모만 python3 {here}/feedback.py done <id> "바뀐 내용" 으로 완료 표시한다. 마지막에 무엇을 바꿨고 무엇을 못 했는지 쉬운 한국어 한두 문장으로 답한다."""
    out = {"text": ""}

    def line(s):
        try: e = json.loads(s)
        except ValueError: return
        if e.get("type") == "assistant":
            for c in e["message"].get("content", []):
                if c.get("type") == "tool_use":
                    cmd = str(c.get("input", {}).get("command", ""))
                    job["step"] = "장면 보는 중" if c["name"] == "Read" or " shot " in cmd else "설정 고치는 중" if c["name"] in ("Edit", "Write") else "영상 다시 만드는 중" if "build" in cmd or "render" in cmd or "ffmpeg" in cmd else "클로드가 확인하는 중"
        if e.get("type") == "result": out["text"] = str(e.get("result", "")); out["bad"] = e.get("is_error")
    job["step"] = "클로드가 메모 읽는 중"
    sh([CLAUDE, "-p", prompt, "--model", MODEL, "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence", "--permission-mode", "acceptEdits", "--add-dir", here,
        "--tools", "Read,Glob,Grep,Edit,Write,Bash", "--allowedTools", "Bash(python3:*)", "Bash(ffmpeg:*)", "Bash(ffprobe:*)", "Bash(ls:*)", "--output-format", "stream-json", "--verbose"],
       env=clean_env(), cwd=os.path.dirname(fb.ROOT), on_line=line)
    if out.get("bad"): raise RuntimeError(out["text"])
    return out["text"]


# ---------- one job ----------
def start(file):
    with gate:
        if job["state"] == "running": return False
        notes = [n for n in fb.load() if n["file"] == file and n["status"] == "open"]
        if not notes: return False
        job.clear(); job.update(state="running", file=file, step="준비 중", started=time.time(), stop=False)
    threading.Thread(target=work, args=(file, notes), daemon=True).start(); return True


def work(file, notes):
    done, rest, text, d = [], [], "", None
    try:
        lost = [n for n in notes if n["x"] is None and re.search("여기|이쪽|이 자리", n["text"])]      # "here" without a spot: never guess
        built = bool(build_of(file)); todo = [(n, can_do(n, built)) for n in notes if n not in lost]
        rest = [n for n, a in todo if not a]; todo = [(n, a) for n, a in todo if a]; ai = bool(rest) and logged_in()
        if todo or ai: d = backup(file)
        if todo:
            said = quick(file, todo); jsave(f"{d}/info.json", {"ids": list(said)})
            for i, r in said.items(): fb.change(i, status="done", reply=r, done_at=time.strftime("%Y-%m-%d %H:%M")); done.append(i)
        if ai: text = ask_claude(file, rest)
        mine = {n["id"] for n in notes}; done = [n["id"] for n in fb.load() if n["id"] in mine and n["status"] == "done"]
        if d: jsave(f"{d}/info.json", {"ids": done}); job["step"] = "휴대폰용 만드는 중"; phone(file)
        left = len(notes) - len(done)
        job.update(state="done", left=left, need_login=len(rest) if rest and not ai else 0, need_spot=len(lost), text=text, count=len(notes) - left)
    except Exception as e:
        if d and not done:      # nothing finished: put the old version and settings back
            job["state"] = "failed"; restore(file, d)
        job.update(state="stopped" if isinstance(e, Stopped) else "failed", text="" if isinstance(e, Stopped) else str(e)[-300:])


def status():
    s = {k: job.get(k) for k in ("state", "file", "step", "left", "need_login", "need_spot", "text", "count")}
    if job["state"] == "running": s["sec"] = int(time.time() - job["started"])
    return s
