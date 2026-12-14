"""Apply review notes straight from the page, with undo.
1) Short known requests (move/size text, brightness, speed) are done here, no AI.
2) Anything else goes to the `claude` command in the background, if it is logged in on this Mac.

A video can be fully edited when <ROOT>/피드백/설정.json maps it to its build script:
  {"몽타주/x.mp4": "/abs/path/build.py"}   build.py reads params.json beside it and writes the same file.
Other videos: only colour and speed, done from a kept original (look.py)."""
import os, re, json, time, shutil, signal, subprocess, threading
import feedback as fb, look, fonts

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
    d = os.path.join(slot(file), time.strftime("%Y%m%d_%H%M%S") + f"_{time.time_ns() // 1000000 % 1000:03d}"); os.makedirs(d); look.clone(src(file), os.path.join(d, os.path.basename(file)))
    st = look.current(file)
    if st: look.clone(look.raw(file), f"{d}/raw"); jsave(f"{d}/look.json", st)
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
    part = src(file) + ".part"; shutil.copyfile(os.path.join(d, os.path.basename(file)), part); os.replace(part, src(file))
    st = jload(f"{d}/look.json", None)
    if st: look.clone(f"{d}/raw", look.raw(file)); st["sig"] = look.sig(src(file))
    look.put(file, st); shutil.rmtree(d)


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
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src(file), "-vf", "scale=720:-2", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "18", "-c:a", "copy", part], check=True, stdin=subprocess.DEVNULL); os.replace(part, p)


# ---------- known requests ----------
WORD = r"(?:for the 아래(?:쪽)?|영문 ?자막|작은 ?(?:글자|글씨|단어|자막)|단어|자막|글자|글씨|를|을|은|는|의|좀|더|\s|,|\.)*"
T, AMT = r"(?:글자|글씨|자막|단어)(?:를|을)?\s*", r"(?P<amt>조금만?|약간|살짝|많이|훨씬)?\s*(?:더\s*)?"
PLACE = r"(?:여기|이쪽|이 ?자리|이 ?위치|동그라\S{1,2}(?:\s*(?:위치|자리|뮈치|안))?|표시한\s*(?:곳|자리|위치|데))"
KNOWN = [("move", r"(?P<amt>)(?:글자|글씨|자막|단어)?(?:를|을)?\s*"+PLACE+r"(?:으로|로|에)(?:\s*(?:옮겨|놓아|배치해?)\s*줘?)?"), ("big", T + AMT + "크게"), ("small", T + AMT + "작게"),
         ("bright", AMT + "밝게"), ("dark", AMT + "어둡게"), ("slow", AMT + "(?:천천히|느리게)"), ("fast", AMT + "빠르게")]
STEP = {"size": (1.08, 1.2, 1.4), "light": (6, 12, 24), "speed": (1.07, 1.15, 1.35)}


def parse(text):
    """List of (action, step 0-2), or None when any part is not understood (then Claude gets the whole note)."""
    left, acts = text, []
    for name, rx in KNOWN:
        for m in re.finditer(rx, left): acts.append((name, 1 if not m["amt"] else 2 if m["amt"] in ("많이", "훨씬") else 0))
        left = re.sub(rx, " ", left)
    return acts if acts and re.fullmatch(WORD, left) and not re.search("제목|문장|윗|위쪽", text) else None


def can_do(note, built):
    if note.get("ref"): return None
    a = parse(note["text"])
    if not a: return None
    names = {x for x, _ in a}
    if note["t"] is None and names - {"bright", "dark"}: return None
    if not built and names & {"move", "big", "small"}: return None
    if "move" in names and note["x"] is None: return None
    return a


def quick(file, todo):
    """todo: [(note, actions)] -> {note id: reply}"""
    b, said = build_of(file), {}; P = jload(params_of(b), {}) if b else {}; old = dict(P); st = look.begin(file)
    for n, acts in todo:
        r = []
        for a, k in acts:
            if a == "move":
                P["word_cx"] = None if abs(n["x"] - 0.5) < 0.07 else round(n["x"] * 1080); P["word_y"] = round(n["y"] * 1920 - P["word_size"] * 0.6)
                r.append("글자를 표시한 자리로 옮김" + (" (가운데 맞춤)" if P["word_cx"] is None else ""))
            elif a in ("big", "small"):
                f = STEP["size"][k]; P["word_size"] = round(P["word_size"] * (f if a == "big" else 1 / f)); r.append(f"작은 글자를 {'크게' if a == 'big' else '작게'} (크기 {P['word_size']})")
            elif a in ("bright", "dark"):
                st["color"]["light"] = max(-100, min(100, st["color"]["light"] + STEP["light"][k] * (1 if a == "bright" else -1))); r.append(f"전체를 {'밝게' if a == 'bright' else '어둡게'} (밝기 {st['color']['light']:+d})")
            else:
                f = STEP["speed"][k]; f = f if a == "fast" else 1 / f
                if b: P["speed"] = round(P["speed"] * f, 4)
                else: st["speed"] = round(st["speed"] * f, 4)
                for x in st.get("subs", []):      # captions keep their place in the scene
                    x["start"] /= f; x["end"] = x["end"] and x["end"] / f
                r.append(f"재생을 {'빠르게' if a == 'fast' else '느리게'} ({(P if b else st)['speed']:.2f}배)")
        said[n["id"]] = ", ".join(r)
    job["step"] = "영상 다시 만드는 중"
    if b and P != old: jsave(params_of(b), P); rebuild(file, st)
    else: look.render(file, st, sh)
    return said


def rebuild(file, st):
    sh(["python3", build_of(file)], cwd=os.path.dirname(build_of(file))); look.clone(src(file), look.raw(file)); look.render(file, st, sh)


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
메모에 recipe 가 있으면 {os.path.dirname(here)}/refs/<recipe>/ref.json 을 읽고 그 형식(자막, 색감, 속도, 구성)만 따른다. 남의 문장과 영상은 베끼지 않는다. ref 주소는 열지 않는다.
색감과 자막 탭의 자막은 페이지에서 따로 입힌다({DIR}/색감.json 의 color, subs). 다시 만들면 자동으로 다시 입혀지니 건드리지 않는다. 그 자막을 고쳐 달라는 메모면 subs 목록을 고친 JSON 파일을 만들어 python3 {here}/apply.py subs <파일> <json> 을 실행한다.
명령은 cd 나 && 없이 절대 경로로 한 번에 하나씩 쓴다. 이 영상과 설정만 고친다. 이전 버전은 이미 백업됐다. 게시, 삭제, 인터넷 사용은 하지 않는다.
확인한 메모만 python3 {here}/feedback.py done <id> "바뀐 내용" 으로 완료 표시한다. 마지막에 무엇을 바꿨고 무엇을 못 했는지 쉬운 한국어 한두 문장으로 답한다."""
    job["step"] = "클로드가 메모 읽는 중"
    return claude(prompt, ["Read", "Glob", "Grep", "Edit", "Write", "Bash"], ["Bash(python3:*)", "Bash(ffmpeg:*)", "Bash(ffprobe:*)", "Bash(ls:*)"])


def claude(prompt, tools, allowed, seen=None):
    """Run Claude in the background with only these tools. seen collects what its tools returned."""
    out = {"text": ""}

    def line(s):
        try: e = json.loads(s)
        except ValueError: return
        if e.get("type") == "assistant":
            for c in e["message"].get("content", []):
                if c.get("type") == "tool_use":
                    n, cmd = c["name"], str(c.get("input", {}).get("command", ""))
                    job["step"] = "비슷한 영상 찾는 중" if n.startswith("Web") else "장면 보는 중" if n == "Read" or " shot " in cmd else "설정 고치는 중" if n in ("Edit", "Write") else "영상 다시 만드는 중" if "build" in cmd or "render" in cmd or "ffmpeg" in cmd else "클로드가 확인하는 중"
        if e.get("type") == "user" and seen is not None: seen.append(json.dumps(e, ensure_ascii=False))
        if e.get("type") == "result": out["text"] = str(e.get("result", "")); out["bad"] = e.get("is_error")
    sh([CLAUDE, "-p", prompt, "--model", MODEL, "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence", "--permission-mode", "acceptEdits", "--add-dir", os.path.dirname(os.path.abspath(__file__)),
        "--tools", ",".join(tools), "--allowedTools", *allowed, "--output-format", "stream-json", "--verbose"], env=clean_env(), cwd=os.path.dirname(fb.ROOT), on_line=line)
    if out.get("bad"): raise RuntimeError(out["text"])
    return out["text"]


# ---------- one job ----------
def run_job(file, kind, step, body, keep=True):
    """One background job. body(state) changes the file; on failure the version from before comes back."""
    with gate:
        if job["state"] == "running": return False
        job.clear(); job.update(state="running", file=file, step=step, started=time.time(), stop=False, kind=kind)

    def go():
        d = None
        try:
            if keep: d = backup(file)
            body(look.begin(file) if keep else None)
            if keep: job["step"] = "휴대폰용 만드는 중"; phone(file)
            job.update(state="done")
        except Exception as e:
            if d: restore(file, d)
            job.update(state="stopped" if isinstance(e, Stopped) else "failed", text="" if isinstance(e, Stopped) else str(e)[-300:])
    threading.Thread(target=go, daemon=True).start(); return True


def recolor(file, color): return run_job(file, "color", "색감 입히는 중", lambda st: look.render(file, {**st, "color": look.clean(color)}, sh))
def resub(file, subs): return run_job(file, "sub", "자막 넣는 중", lambda st: look.render(file, {**st, "subs": subs}, sh))


def retext(file, text, faces={}):
    """Text that the build script itself draws (params.json "text"), and its typefaces (params.json "fonts": {text key: file})."""
    b = build_of(file); P = jload(params_of(b), {}) if b else {}
    if not P.get("text"): return False
    new = {k: str(text.get(k, v))[:1500].strip() for k, v in P["text"].items()}
    f = {k: next((x for x in (faces.get(k), v) if fonts.fits(x, new.get(k, ""))), "Pretendard-Black.otf") for k, v in (P.get("fonts") or {}).items()}
    return run_job(file, "text", "글자 바꿔 다시 만드는 중", lambda st: (jsave(params_of(b), {**P, "text": new, **({"fonts": f} if f else {})}), rebuild(file, st)))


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
        lost = [n for n in notes if n["x"] is None and not n.get("ref") and re.search(PLACE, n["text"])]      # "here" without a spot: never guess
        built = bool(build_of(file)); todo = [(n, can_do(n, built)) for n in notes if n not in lost]
        rest = [n for n, a in todo if not a]; todo = [(n, a) for n, a in todo if a]; new = [n for n in rest if n.get("ref") and not n.get("recipe")]      # links nobody has studied yet: needs a browser, so the chat does it
        rest = [n for n in rest if n not in new]; ai = bool(rest) and logged_in()
        if todo or ai: d = backup(file)
        if todo:
            said = quick(file, todo); jsave(f"{d}/info.json", {"ids": list(said)})
            for i, r in said.items(): fb.change(i, status="done", reply=r, done_at=time.strftime("%Y-%m-%d %H:%M")); done.append(i)
        if ai:
            st = look.current(file); text = ask_claude(file, rest)
            if st and built and not look.current(file): job["step"] = "색감 다시 입히는 중"; look.clone(src(file), look.raw(file)); look.render(file, st, sh)
        mine = {n["id"] for n in notes}; done = [n["id"] for n in fb.load() if n["id"] in mine and n["status"] == "done"]
        if d: jsave(f"{d}/info.json", {"ids": done}); job["step"] = "휴대폰용 만드는 중"; phone(file)
        left = len(notes) - len(done)
        job.update(state="done", left=left, need_login=len(rest) if rest and not ai else 0, need_spot=len(lost), need_ref=len(new), text=text, count=len(notes) - left)
    except Exception as e:
        if d and not done:      # nothing finished: put the old version and settings back
            job["state"] = "failed"; restore(file, d)
        job.update(state="stopped" if isinstance(e, Stopped) else "failed", text="" if isinstance(e, Stopped) else str(e)[-300:])


def status():
    s = {k: job.get(k) for k in ("state", "kind", "file", "step", "left", "need_login", "need_spot", "need_ref", "text", "count", "made")}
    if job["state"] == "running": s["sec"] = int(time.time() - job["started"])
    return s


if __name__ == "__main__":      # after running a build script by hand: python3 apply.py finish <file>  puts the saved colour back on
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "finish":
        f = sys.argv[2]; st = look.states().get(f)
        if st and not look.current(f): look.clone(src(f), look.raw(f)); look.render(f, st, sh)
        phone(f); print("색감:", st["color"] if st else "없음")
    elif len(sys.argv) == 4 and sys.argv[1] == "subs":
        f = sys.argv[2]; st = look.begin(f); st["subs"] = jload(sys.argv[3], []); look.render(f, st, sh); phone(f); print("자막:", len(st["subs"]), "개")
    else: sys.exit(__doc__)
