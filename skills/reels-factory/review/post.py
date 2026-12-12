"""The text that goes under the post (Instagram caption), and taking a finished file out to Downloads.
A file in 앱업로드/<post>/ uses that folder's 캡션.txt (one caption for the whole post); any other file uses 피드백/캡션.json."""
import os, re, json, time, shutil, subprocess, threading
import feedback as fb, look, apply as ap, suggest

STORE = os.path.join(fb.ROOT, "피드백", "캡션.json"); UP = os.path.join(fb.ROOT, "앱업로드") + os.sep
OUT = os.path.expanduser(os.environ.get("REVIEW_EXPORT", "~/Downloads")); lock = threading.Lock()
PART = re.compile(r"(── 캡션[^\n]*──\n)(.*?)(\n── 끝 ──)", re.S); MEDIA = (".mp4", ".mov", ".jpg", ".jpeg", ".png")


def folder(file):
    d = os.path.dirname(ap.src(file)); return d if (d + os.sep).startswith(UP) and d + os.sep != UP else None
def key(file): d = folder(file); return os.path.relpath(d, fb.ROOT) if d else file


def note(file):
    """(path, whole text, match) of the folder's 캡션.txt when it has the copy marks."""
    d = folder(file); p = os.path.join(d, "캡션.txt") if d else ""
    if not os.path.isfile(p): return None
    s = open(p, encoding="utf-8").read(); m = PART.search(s); return (p, s, m) if m else None


def get(file, db=None):
    e = (ap.jload(STORE, {}) if db is None else db).get(key(file), {}); n = note(file)
    return {"text": n[2][2] if n else e.get("text", ""), "ideas": e.get("ideas"), "shared": bool(folder(file))}


def put(file, text):
    text = text.replace("\r\n", "\n").strip()[:5000]
    with lock:
        n = note(file)
        if n:
            p, s, m = n; tmp = p + ".part"
            with open(tmp, "w", encoding="utf-8") as f: f.write(s[:m.start(2)] + text + s[m.end(2):])
            os.replace(tmp, p)
        db = ap.jload(STORE, {}); db.setdefault(key(file), {})["text"] = text; ap.jsave(STORE, db)


RULES = """캡션 본문과 해시태그는 모두 영어. 쉬운 단어, 짧은 문장, 사실만(장소, 무엇을 했는지, 도움이 되는 팁).
첫 줄은 "더 보기" 앞에 보이는 줄이다. 110자 안에 무엇에 관한 게시물인지 바로 알게 쓴다. 화면 글자를 똑같이 되풀이하지 않는다.
본문은 1~3문단, 마지막에 부탁이나 질문은 하나만. 맨 아래 해시태그 3~5개(소문자, 장소와 주제).
감성적인 말, 명언, 과장, 이모지, 긴 줄표(—), AI 티 나는 단어(journey, breathtaking, hidden gem, delve, unwind, recharge 등)는 쓰지 않는다.
건강 효과 주장(낫는다, 회복, 면역, 염증, 독소, 혈액순환, 스트레스 감소 등)은 쓰지 않는다.
사진, 파일 이름, 화면 글자, 사용자가 준 사실에 없는 장소, 가격, 온도, 시간, 횟수는 지어내지 않는다. 소리, 기분, 그날의 행동처럼 사진으로 알 수 없는 것도 쓰지 않는다. 모르는 사실은 빼고 쓴다(빈칸이나 [price] 같은 표시를 남기지 않는다). 사람의 이름이나 직업을 짐작하지 않는다."""


def ideas(file, want=""):
    work = os.path.join(fb.ROOT, "피드백", "캡션작업"); shutil.rmtree(work, ignore_errors=True); os.makedirs(work); ap.job["step"] = "장면 뽑는 중"; d = folder(file)
    try:
        if d:      # every picture and clip of the post
            names = [n for n in sorted(os.listdir(d)) if n.lower().endswith(MEDIA) and not n.startswith(".") and not re.search(r"(_폰| \d)$", os.path.splitext(n)[0])][:12]; pics = []
            for i, n in enumerate(names): pics.append(f"{work}/{i + 1:02d}.jpg"); suggest.sheet(os.path.relpath(os.path.join(d, n), fb.ROOT), pics[-1], 1)
        else: pics = [f"{work}/frames.jpg"]; suggest.sheet(file, pics[0])
        b = ap.build_of(file); text = (ap.jload(ap.params_of(b), {}).get("text") if b else None) or {}; now = [x["text"] for x in (look.current(file) or {}).get("subs", [])]; n = note(file)
        prompt = f"""인스타그램 게시물 아래에 붙일 캡션을 3개 써라. {suggest.TOPIC}
먼저 이 그림을 Read 로 모두 본다: {', '.join(pics)} (영상은 장면을 시간순으로 붙였고, 여러 장이면 한 게시물에 함께 올리는 사진과 영상이다)
규칙: {RULES}
세 개는 서로 다르게: 1) 아주 짧게(본문 1~2문장) 2) 정보형(저장해 두고 싶은 사실과 팁) 3) 질문형(댓글을 쓰기 쉬운 질문으로 끝남)
이름: {os.path.basename(d) if d else os.path.basename(file)}
화면 글자: {json.dumps([text, now], ensure_ascii=False)}
{'이미 있는 안내와 캡션(사실을 확인하는 데만 쓴다): ' + json.dumps(n[1][:3000], ensure_ascii=False) if n else ''}
{'사용자가 준 사실과 원하는 점: ' + want if want else ''}
마지막 답은 JSON 하나만 쓴다:
{{"list": [{{"kind": "짧게|정보|질문", "text": "캡션 전체(해시태그 포함, 줄바꿈은 \\n)", "ko": "한국어 뜻을 쉬운 말로 한두 문장"}}]}}"""
        ap.job["step"] = "캡션 쓰는 중"; ans = ap.claude(prompt, ["Read"], ["Read"]); m = re.search(r"\{.*\}", ans, re.S)
        try: got = [{k: str(x.get(k) or "").strip()[:2200] for k in ("kind", "text", "ko")} for x in json.loads(m[0])["list"][:4]]
        except (TypeError, ValueError, KeyError, AttributeError): got = []
        got = [{**x, "text": re.sub(r"\s*—\s*", ", ", x["text"])} for x in got if x["text"]]
        if not got: raise RuntimeError("캡션을 읽지 못했어요. 다시 눌러 주세요.")
        with lock: db = ap.jload(STORE, {}); db.setdefault(key(file), {})["ideas"] = {"at": time.strftime("%m월 %d일 %H:%M"), "list": got}; ap.jsave(STORE, db)
        ap.job["count"] = len(got)
    finally: shutil.rmtree(work, ignore_errors=True)


def start(file, want=""):
    def body(_):
        if not ap.logged_in(): raise RuntimeError("클로드 로그인이 필요해요. 터미널에서 claude auth login 을 실행해 주세요.")
        ideas(file, want)
    return ap.run_job(file, "post", "준비 중", body, keep=False)


def export(file):
    """Copy the full-quality file (and its caption) to Downloads, never over an older one, and show it in Finder."""
    if ap.job["state"] == "running" and ap.job.get("file") == file: return None
    stem, ext = os.path.splitext(os.path.basename(ap.src(file))); d = folder(file); stem = f"{os.path.basename(d)}_{stem}" if d else stem; name, i = stem, 2
    while any(os.path.exists(os.path.join(OUT, name + e)) for e in (ext, "_캡션.txt")): name = f"{stem}_{i}"; i += 1
    to = os.path.join(OUT, name + ext); look.clone(ap.src(file), to + ".part"); os.replace(to + ".part", to); text = get(file)["text"]
    if text:
        with open(os.path.join(OUT, name + "_캡션.txt"), "w", encoding="utf-8") as f: f.write(text + "\n")
    if "REVIEW_EXPORT" not in os.environ: subprocess.run(["open", "-R", to], capture_output=True)
    return {"name": name + ext, "caption": bool(text)}
