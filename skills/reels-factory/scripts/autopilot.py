"""무인 공장: iCloud 받는 폴더들을 지켜보다가 영상이 다 올라오면 알아서 만든다. launchd 가 5분마다 실행.
수동 실행: python3 autopilot.py [config.json]

일(job) 세 가지 (config.json 의 jobs)
 reels   : 릴스. 받는 폴더 안의 룩 이름 폴더(다이어리/잔잔/헤드라인/시네마/비비드/스플릿토크)에 넣으면 그 룩.
           말하는 영상이 많으면 '말하는 릴스'(단어별 자막), 아니면 풍경 릴스(손글씨·스티커).
 youtube : 유튜브 본편(가로, 챕터·자막 .srt) + 쇼츠 3개 + 업로드 정보.
 sort    : 촬영 묶음 정리 (말하는장면/풍경/사진/스크린샷/음악/효과음, 이름 붙이기). 그 폴더 안에서 바로 정리.
공통: refdir(레퍼런스 폴더, 여러 개면 '내 스타일'로 합침), work(맥 안 작업 폴더), mode(claude/auto),
      whisper_model, approve_first(true 면 콘티를 먼저 보내고 '승인' 파일을 기다림),
      upload_slots(['월 09:00', ...] 업로드 칸. 릴스마다 업로드정보.txt·이번주_업로드표.txt·성과기록.csv)
"""
import os, sys, json, time, shutil, subprocess, fcntl, datetime, glob, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import load_json, save_json, VIDEO_EXT

YT = os.path.expanduser("~/.claude/skills/youtube-factory/scripts")
CFG_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/릴스공장/config.json")
CFG = load_json(CFG_PATH, None)
if not CFG: sys.exit(f"설정 파일 없음: {CFG_PATH}")
X = lambda p: os.path.expanduser(p)
if "jobs" not in CFG:   # 예전 설정 호환
    CFG["jobs"] = [{"kind": "reels", "inbox": CFG["inbox"], "outbox": CFG["outbox"],
                    "quiet_minutes": CFG.get("quiet_minutes", 15), "min_clips": CFG.get("min_clips", 5)}]
REFDIR, WORK = X(CFG.get("refdir", "")), X(CFG["work"])
STATE_P = os.path.join(WORK, "state.json")
PY = sys.executable
TRIGGER = ("지금만들어", "지금 만들어", "make")
LOOKS = [k for k in load_json(os.path.join(HERE, "..", "styles", "looks.json"), {}) if not k.startswith("_")]
OUTBOX = None


def log(msg, outbox=None):
    line = f"{datetime.datetime.now():%m/%d %H:%M} {msg}"
    print(line, flush=True)
    ob = outbox or OUTBOX
    if not ob: return
    os.makedirs(ob, exist_ok=True)
    p = os.path.join(ob, "진행상황.txt")
    old = open(p, encoding="utf-8").read().splitlines()[-80:] if os.path.exists(p) else []
    with open(p, "w", encoding="utf-8") as f: f.write("\n".join(old + [line]) + "\n")


def icloud_fetch(d):
    if "Mobile Documents" in d and os.path.isdir(d): subprocess.run(["brctl", "download", d], capture_output=True)


def videos(d):
    return sorted(f for f in os.listdir(d) if f.lower().endswith(VIDEO_EXT) and not f.startswith("."))


def files_any(d):
    return sorted(f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)) and not f.startswith(".")
                  and f not in ("정리기록.txt", "진행상황.txt") and os.path.splitext(f)[0].strip() not in TRIGGER)


def run(cmd, timeout=None, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{os.path.basename(cmd[1]) if len(cmd) > 1 else cmd[0]} 실패: {(r.stderr or r.stdout)[-600:]}")
    return r.stdout


def claude_bin():
    for c in [CFG.get("claude_bin"), shutil.which("claude"), X("~/.local/bin/claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude"]:
        if c and os.path.exists(c): return c
    return None


def claude(prompt, cwd, timeout=3600):
    cb = claude_bin()
    if not cb: raise RuntimeError("claude 명령이 없음")
    tools = ["Read", "Write", "Edit", "Glob", "Grep", "Bash(python3:*)", "Bash(ffmpeg:*)", "Bash(ffprobe:*)", "Bash(ls:*)"]
    return run([cb, "-p", prompt, "--allowedTools", *tools], timeout=timeout, cwd=cwd)


# ---------- 레퍼런스 ----------
def active_ref(state):
    """레퍼런스 폴더: 영상 1개면 그 스타일, 여러 개면 합쳐서 '내 스타일'(브랜드). -> ref.json 경로"""
    if not REFDIR or not os.path.isdir(REFDIR): return None
    icloud_fetch(REFDIR)
    vs = [os.path.join(REFDIR, f) for f in videos(REFDIR)]
    if not vs: return None
    refs = []
    for v in sorted(vs, key=os.path.getmtime)[-5:]:
        key = f"{os.path.basename(v)}|{os.path.getsize(v)}"
        name = "ref_" + "".join(ch for ch in os.path.splitext(os.path.basename(v))[0] if ch.isalnum())[:30]
        rj = os.path.abspath(os.path.join(HERE, "..", "refs", name, "ref.json"))
        if state.setdefault("refs", {}).get(name) != key or not os.path.exists(rj):
            log(f"레퍼런스 분석 중: {os.path.basename(v)}")
            run([PY, os.path.join(HERE, "analyze_ref.py"), v, name], timeout=1800)
            state["refs"][name] = key
        refs.append(rj)
    if len(refs) == 1: return refs[0]
    # 여러 개: 측정값 중앙값으로 합친 '내 스타일'
    import statistics as st
    ms = [load_json(r, {}).get("measured", {}) for r in refs]
    base = dict(load_json(refs[-1], {}))
    M = dict(ms[-1])
    for k in ("duration", "shot_mean", "shot_median", "hook_len"):
        vals = [m[k] for m in ms if m.get(k)]
        if vals: M[k] = st.median(vals)
    cols = [m["color"] for m in ms if m.get("color")]
    if cols: M["color"] = {k: st.median(c[k] for c in cols) for k in cols[0]}
    base["measured"] = M; base["name"] = "my_brand"; base["merged_from"] = refs
    p = os.path.abspath(os.path.join(HERE, "..", "refs", "my_brand", "ref.json")); os.makedirs(os.path.dirname(p), exist_ok=True)
    save_json(p, base); return p


# ── 인스타 운영 (참고: DgW6DG4n1Cb 'Claude로 인스타 운영' 4가지 → 업로드·DM 보내기는 사람이, 나머지는 초안으로) ──
DAYS = "월화수목금토일"
DEFAULT_SLOTS = ["월 09:00", "화 18:30", "수 12:00", "목 09:00", "금 20:00", "토 11:00", "일 19:00"]


def next_slot(state):
    """다음 빈 업로드 칸(지금+1시간 이후). config 의 upload_slots 로 바꿀 수 있다."""
    slots = CFG.get("upload_slots") or DEFAULT_SLOTS
    taken = set(state.setdefault("schedule", {}).values())
    d0 = datetime.datetime.now()
    for k in range(0, 60):
        day = d0 + datetime.timedelta(days=k)
        for sl in slots:
            dw, hm = sl.split()
            if DAYS.index(dw) != day.weekday(): continue
            when = day.replace(hour=int(hm[:2]), minute=int(hm[3:]), second=0, microsecond=0)
            if when <= d0 + datetime.timedelta(hours=1): continue
            key = when.strftime("%Y-%m-%d %H:%M")
            if key not in taken: return key
    return (d0 + datetime.timedelta(days=1)).strftime("%Y-%m-%d 18:30")


def write_upload_info(batch, name, cap, outbox, state):
    """{name}_업로드정보.txt + 이번주_업로드표.txt + 성과기록.csv. 실제 올리기·DM 보내기는 사람이 한다."""
    when = state.setdefault("schedule", {}).get(name) or next_slot(state)
    state["schedule"][name] = when
    sheet = os.path.join(batch, "릴스작업", "업로드정보.txt")
    body = open(sheet, encoding="utf-8").read().strip() if os.path.exists(sheet) else (
        f"[캡션]\n{cap or '(캡션을 직접 써 주세요)'}\n\n[댓글 키워드]\n(없음)\n\n[DM 답장 초안]\n(없음)")
    dt = datetime.datetime.strptime(when, "%Y-%m-%d %H:%M")
    with open(os.path.join(outbox, f"{name}_업로드정보.txt"), "w", encoding="utf-8") as f:
        f.write(f"올릴 때: {dt:%m/%d}({DAYS[dt.weekday()]}) {dt:%H:%M}  ← 인스타 앱 '예약' 또는 Meta Business Suite 에서 예약\n\n{body}\n\n"
                "※ DM 초안은 읽고 고쳐서 직접 보내세요. 가격·약속·건강 관련 말은 사람이 정합니다.\n")
    now = datetime.datetime.now() - datetime.timedelta(days=1)
    rows = sorted((w, n) for n, w in state["schedule"].items() if datetime.datetime.strptime(w, "%Y-%m-%d %H:%M") >= now)
    with open(os.path.join(outbox, "이번주_업로드표.txt"), "w", encoding="utf-8") as f:
        f.write("앞으로 올릴 릴스 (올렸으면 줄 끝에 ✔ 를 적어 두세요)\n\n")
        for w, n in rows:
            d = datetime.datetime.strptime(w, "%Y-%m-%d %H:%M")
            f.write(f"{d:%m/%d}({DAYS[d.weekday()]}) {d:%H:%M}  {n}\n")
    perf = os.path.join(outbox, "성과기록.csv")
    if not os.path.exists(perf):
        with open(perf, "w", encoding="utf-8-sig") as f: f.write("릴스,올린날,조회수,저장,공유,새팔로워,댓글키워드수\n")
    with open(perf, encoding="utf-8-sig") as f: have = any(l.startswith(name + ",") for l in f)
    if not have:
        with open(perf, "a", encoding="utf-8") as g: g.write(f"{name},{dt:%Y-%m-%d},,,,,\n")


# ---------- 일 종류별 만들기 ----------
def make_reels(batch, name, job, state):
    ob = X(job["outbox"]); look = load_json(os.path.join(batch, ".look.json"), {}).get("look") or job.get("default_look", "다이어리")
    plan = os.path.join(batch, "릴스작업", f"{name}.plan.json")
    if os.path.exists(os.path.join(batch, ".approved")) and os.path.exists(os.path.join(batch, ".refined")) and os.path.exists(plan):
        run([PY, os.path.join(HERE, "render.py"), plan], timeout=3600)      # 승인된 계획 그대로 만들기
        return [os.path.join(batch, "완성", f"{name}.mp4")], load_json(os.path.join(batch, ".refined"), {}).get("cap", "")
    run([PY, os.path.join(HERE, "index.py"), batch], timeout=3 * 3600)
    refjson = active_ref(state)
    talk_ratio = 0.0
    if os.path.exists(os.path.join(YT, "yt_transcribe.py")):
        run([PY, os.path.join(YT, "yt_transcribe.py"), batch, CFG.get("whisper_model", "small")], timeout=3 * 3600)
        C = load_json(os.path.join(batch, "릴스작업", "library.json"), {"clips": {}})["clips"]
        tot = sum(c["duration"] for c in C.values()) or 1
        talk_ratio = sum(c["duration"] for c in C.values() if c.get("talk")) / tot
    if talk_ratio >= 0.35:      # 말하는 릴스
        if look in ("다이어리",) and not os.path.exists(os.path.join(batch, ".look.json")): look = "스플릿토크"
        log(f"말하는 영상으로 판단 → 단어별 자막 릴스 (룩 {look})", ob)
        yp = os.path.join(batch, "릴스작업", f"{name}.yt.json")
        run([PY, os.path.join(YT, "yt_plan.py"), batch, name, yp, "--reel"], timeout=600)
        if CFG.get("mode") == "claude":
            try:
                claude(f"""{yp} 는 말하는 릴스 계획이다(segments 의 subs 가 자막, shorts[0] 이 릴스 한 편). 질문하지 말고:
- 받아쓰기 오타를 고친다 (subs 의 text 와 words 의 w 둘 다). 고유명사·숫자 주의.
- shorts[0].title 을 첫 3초에 띄울 훅 제목(15자 안팎)으로 쓴다. 레퍼런스: {refjson or '없음'} (있으면 measured.structure 와 transcript.json 의 이야기 흐름을 참고)
- 필요 없는 말(혼잣말, 다시 할게요)은 segments 에서 지우고 shorts[0].to 를 맞춘다.
- 파일을 고쳐 저장만 한다. 렌더하지 않는다.""", batch, 1800)
            except Exception as e:
                log(f"Claude 다듬기 실패 → 자동 계획 그대로 ({str(e)[:80]})", ob)
        tmp_out = os.path.join(batch, "완성"); os.makedirs(tmp_out, exist_ok=True)
        run([PY, os.path.join(YT, "yt_render.py"), yp, tmp_out, "--no-main", "--reel", "--look", look], timeout=3600)
        mp4 = os.path.join(tmp_out, f"{name}_릴스.mp4"); return [mp4], ""
    args = [PY, os.path.join(HERE, "auto_plan.py"), batch, name, plan] + ([refjson] if refjson else []) + ["--look", look]
    run(args, timeout=600)
    cap = ""
    approve = CFG.get("approve_first") and not os.path.exists(os.path.join(batch, ".approved"))
    if CFG.get("mode") == "claude":
        try:
            log(f"Claude가 장면 보고 다듬는 중 (룩 {look})", ob)
            out = claude(f"""reels-factory 스킬(~/.claude/skills/reels-factory/SKILL.md)대로 이 릴스 계획을 다듬는다. 질문하지 말고 끝까지.
- 계획: {plan} (자동 초안, 룩 '{look}': ~/.claude/skills/reels-factory/styles/looks.json). 룩의 글씨·효과·스티커 양·효과음은 유지.
- 영상 폴더: {batch} (sheets/*.jpg 로 장면 확인, 필요하면 tag.py bulk 로 꼬리표)
- 레퍼런스: {refjson or '없음'}. 있으면 measured.structure(훅/전개/절정/마무리)와 rhythm 을 따르고, style.story 가 비었으면 sheet.jpg·frames·transcript.json 을 보고 채워 저장한 뒤 이야기 흐름을 따라 컷 순서와 자막 내용을 정한다.
- 자막은 장면에 맞는 문장형 한국어로 다시 쓴다 (장소·분위기, 레퍼런스 말투).
""" + ("- 렌더하지 않는다 (사용자가 콘티를 보고 승인한 뒤에 만든다). 계획 파일만 저장한다.\n" if approve else
       f'- 다 고치면 python3 {HERE}/render.py "{plan}" 로 만들고 qc.jpg 를 보고 겹침·가림이 있으면 고쳐 다시 만든다.\n')
              + f"""- {batch}/릴스작업/업로드정보.txt 를 쓴다 (형식 그대로):
[캡션]
첫 두 줄은 훅(스크롤 멈추게), 다음 2~4줄 본문, 해시태그 3개 이내.
[댓글 키워드]
이 릴스에 맞는 한 단어 + '댓글에 ○○ 남기면 ~ 보내드릴게요' 한 줄 (줄 자료가 없으면 '없음').
[DM 답장 초안]
키워드 댓글 단 사람에게 보낼 짧은 DM 초안 1개, 흔한 문의(장소·일정·비용) 답장 초안 2개. 모르는 사실은 [ ] 로 비워 둔다.
- 참고: {X(job['outbox'])}/성과기록.csv 에 숫자가 있으면 새팔로워·저장이 가장 많은 릴스의 훅 말투를 따른다.
- 마지막 줄: '인스타 캡션:' 뒤에 캡션 첫 줄.""", batch, 3600)
            cap = next((l.split("인스타 캡션:", 1)[1].strip() for l in out.splitlines()[::-1] if "인스타 캡션:" in l), "")
            save_json(os.path.join(batch, ".refined"), {"cap": cap})
            mp4 = os.path.join(batch, "완성", f"{name}.mp4")
            if not approve and os.path.exists(mp4): return [mp4], cap
        except Exception as e:
            log(f"Claude 모드 실패 → 자동으로 만듦 ({str(e)[:100]})", ob)
    if approve:
        if not os.path.exists(os.path.join(batch, ".refined")): save_json(os.path.join(batch, ".refined"), {"cap": cap})
        sb = os.path.join(ob, f"{name}_콘티.jpg")
        run([PY, os.path.join(HERE, "storyboard.py"), plan, sb], timeout=600)
        open(os.path.join(batch, ".awaiting"), "w").write(plan)
        log(f"🗒 콘티를 보냈어요: {os.path.basename(sb)} → 괜찮으면 '승인' 단축어", ob)
        return None, ""
    run([PY, os.path.join(HERE, "render.py"), plan], timeout=3600)
    return [os.path.join(batch, "완성", f"{name}.mp4")], cap


def make_youtube(batch, name, job, state):
    ob = X(job["outbox"]); look = job.get("shorts_look", "헤드라인")
    run([PY, os.path.join(HERE, "index.py"), batch], timeout=6 * 3600)
    log("받아쓰기 중 (2시간 영상이면 1~2시간 걸려요)", ob)
    run([PY, os.path.join(YT, "yt_transcribe.py"), batch, CFG.get("whisper_model", "medium")], timeout=10 * 3600)
    yp = os.path.join(batch, "릴스작업", f"{name}.yt.json")
    run([PY, os.path.join(YT, "yt_plan.py"), batch, name, yp], timeout=1800)
    refjson = active_ref(state)
    if CFG.get("mode") == "claude":
        try:
            log("Claude가 챕터·제목·쇼츠 다듬는 중", ob)
            claude(f"""{yp} 는 유튜브 본편+쇼츠 자동 계획이다 (youtube-factory). 질문하지 말고 파일만 고쳐 저장한다(렌더 금지).
- chapters: 각 챕터의 hint 와 그 구간 subs 를 읽고 제목을 내용으로 바꾼다(12자 안팎). 시작은 0초, 3개 이상, 10초 이상 간격 유지.
- 받아쓰기 오타를 고친다 (subs 의 text 와 words 의 w).
- shorts: 가장 재밌거나 쓸모 있는 25~55초 3개를 다시 고르고(from/to 는 segments 번호, 같은 클립 안 연속 구간) title 을 훅 문장으로.
- info: titles 후보 3개(검색이 되는 말 + 궁금증), description(첫 2줄 요약 + 챕터 목록 그대로), tags 8개.
- 레퍼런스 {refjson or '없음'} 이 있으면 measured.structure 와 transcript.json 의 이야기 흐름을 참고해서 앞부분에 볼거리 예고(10초 안팎, 풍경 segments 를 맨 앞에 복사)를 넣을지 정한다.
- segments 를 고치면 각 segment 의 t(본편 시각)를 처음부터 다시 계산하고 chapters 의 t 도 맞춘다.""", batch, 3600)
        except Exception as e:
            log(f"Claude 다듬기 실패 → 자동 계획 그대로 ({str(e)[:80]})", ob)
    plan = load_json(yp, {})
    if refjson: plan["grade"] = {"look": "clean", "strength": 0.7, "ref": refjson}; save_json(yp, plan)
    local_out = os.path.join(X(job.get("main_dir", "~/릴스공장/유튜브완성")), name); os.makedirs(local_out, exist_ok=True)
    log(f"본편 만드는 중 (본편 {plan.get('total', 0)/60:.0f}분)", ob)
    run([PY, os.path.join(YT, "yt_render.py"), yp, local_out, "--look", look], timeout=12 * 3600)
    outs = [os.path.join(local_out, f) for f in os.listdir(local_out)]
    if not job.get("main_to_icloud"):
        outs = [o for o in outs if not o.endswith("_본편.mp4")]
        with open(os.path.join(local_out, f"{name}_업로드정보.txt"), "a", encoding="utf-8") as f:
            f.write(f"\n[본편 위치] 맥미니 {local_out} (용량이 커서 iCloud 에 안 올림. 맥미니에서 유튜브 스튜디오로 올리세요)\n")
    return outs, ""


def make_sort(folder, job):
    run([PY, os.path.join(HERE, "sort.py"), folder, CFG.get("whisper_model", "small")], timeout=6 * 3600)


# ---------- 받는 폴더 살피기 ----------
def ready_files(qdir, state, job, sort_mode=False):
    seen = state.setdefault("seen", {}); now = time.time()
    files = files_any(qdir) if sort_mode else videos(qdir)
    trig = [f for f in os.listdir(qdir) if os.path.splitext(f)[0].strip() in TRIGGER]
    stable = []
    for f in files:
        k = os.path.join(qdir, f); sz = os.path.getsize(k); s = seen.get(k)
        if not s or s["size"] != sz: seen[k] = {"size": sz, "first": s["first"] if s else now, "changed": now}
        elif now - s["changed"] >= 60: stable.append(f)
    waiting = [f for f in os.listdir(qdir) if f.startswith(".") and f.endswith(".icloud")]
    last = max([seen[os.path.join(qdir, f)]["first"] for f in files] + [0])
    quiet = now - last >= job.get("quiet_minutes", 15) * 60
    ok = stable and len(stable) == len(files) and not waiting and ((quiet and len(stable) >= job.get("min_clips", 1)) or trig)
    if files and not ok:
        key = f"wait:{qdir}"
        if state.get(key) != len(files):
            log(f"{os.path.basename(qdir)}: {len(files)}개 받는 중 (다 올라오고 {job.get('quiet_minutes', 15)}분 조용하면 시작)")
            state[key] = len(files)
    return (stable if ok else []), trig


def main():
    global OUTBOX
    os.makedirs(WORK, exist_ok=True)
    lockf = open(os.path.join(WORK, ".lock"), "w")
    try: fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError: return
    state = load_json(STATE_P, {})

    # 0) 승인 / 수정 요청 처리
    for job in CFG["jobs"]:
        if job["kind"] != "reels": continue
        ob = X(job["outbox"])
        if not os.path.isdir(ob): continue
        appr = [f for f in os.listdir(ob) if f.startswith("승인") or f.upper().startswith("OK")]
        if appr:
            for b in glob.glob(os.path.join(WORK, "*", ".awaiting")):
                open(os.path.join(os.path.dirname(b), ".approved"), "w").write("1"); os.remove(b)
                state.setdefault("tries", {}).pop(os.path.dirname(b), None)
            for f in appr: os.remove(os.path.join(ob, f))
            OUTBOX = ob; log("승인 받음 → 만들기 시작")

        fixes = [f for f in os.listdir(ob) if f.startswith("수정") and f.endswith(".txt")]
        for fx_ in fixes:
            req = open(os.path.join(ob, fx_), encoding="utf-8").read().strip(); os.remove(os.path.join(ob, fx_))
            for b in glob.glob(os.path.join(WORK, "*", ".awaiting")):
                bd = os.path.dirname(b); plan = open(b).read().strip(); OUTBOX = ob
                log(f"수정 요청 받음: {req[:40]}")
                try:
                    if CFG.get("mode") == "claude":
                        claude(f"릴스 계획 {plan} 을 사용자 요청대로 고쳐 저장만 한다(렌더 금지, 질문 금지). 요청: {req}", bd, 1800)
                    else:
                        log("자동 모드라 수정 요청은 Claude 가 있어야 반영돼요 (콘티 그대로)")
                    sb = os.path.join(ob, f"{os.path.basename(bd)}_콘티.jpg")
                    run([PY, os.path.join(HERE, "storyboard.py"), plan, sb], timeout=600)
                    log(f"🗒 고친 콘티를 보냈어요: {os.path.basename(sb)}")
                except Exception as e:
                    log(f"❌ 수정 실패: {str(e)[:150]}")

    # 1) 받는 폴더들
    for job in CFG["jobs"]:
        inbox = X(job["inbox"]); OUTBOX = X(job.get("outbox") or job["inbox"]); os.makedirs(inbox, exist_ok=True)
        icloud_fetch(inbox)
        queues = [(inbox, None)]
        if job["kind"] == "reels":
            for lk in LOOKS:
                d = os.path.join(inbox, lk); os.makedirs(d, exist_ok=True); queues.append((d, lk))
        for qdir, lk in queues:
            if job["kind"] == "sort":
                st, trig = ready_files(qdir, state, job, sort_mode=True)
                if st:
                    log(f"정리 시작: {len(st)}개")
                    try: make_sort(qdir, job); log("✅ 정리 끝 (정리기록.txt 에 옛 이름 → 새 이름)")
                    except Exception as e: log(f"❌ 정리 실패: {str(e)[:200]}")
                    for t in trig: os.remove(os.path.join(qdir, t))
                    for k in [k for k in state.get("seen", {}) if k.startswith(qdir)]: state["seen"].pop(k)
                continue
            st, trig = ready_files(qdir, state, job)
            if not st: continue
            pre = "유튜브_" if job["kind"] == "youtube" else "릴스_"
            batch = os.path.join(WORK, pre + datetime.datetime.now().strftime("%Y-%m-%d_%H%M") + (f"_{lk}" if lk else ""))
            os.makedirs(batch, exist_ok=True)
            for f in st: shutil.move(os.path.join(qdir, f), os.path.join(batch, f)); state["seen"].pop(os.path.join(qdir, f), None)
            for t in trig: os.remove(os.path.join(qdir, t))
            save_json(os.path.join(batch, ".job.json"), job)
            if lk: save_json(os.path.join(batch, ".look.json"), {"look": lk})
            log(f"영상 {len(st)}개를 맥으로 옮김 → {os.path.basename(batch)}" + (f" (룩 {lk})" if lk else ""))
    save_json(STATE_P, state)

    # 2) 안 끝난 묶음 만들기 (실패는 2번까지 다시)
    for batch in sorted(glob.glob(os.path.join(WORK, "*_20*"))):
        if not os.path.isdir(batch) or os.path.exists(os.path.join(batch, ".done")) or os.path.exists(os.path.join(batch, ".awaiting")): continue
        job = load_json(os.path.join(batch, ".job.json"), CFG["jobs"][0]); OUTBOX = X(job["outbox"])
        tries = state.setdefault("tries", {}).get(batch, 0)
        if tries >= 2: continue
        state["tries"][batch] = tries + 1; save_json(STATE_P, state)
        name = os.path.basename(batch); t0 = time.time()
        try:
            log(f"▶ 시작: {name} (영상 {len(videos(batch))}개)")
            outs, cap = (make_youtube if job["kind"] == "youtube" else make_reels)(batch, name, job, state)
            if outs is None: save_json(STATE_P, state); continue          # 승인 기다림
            for o in outs:
                if os.path.exists(o): shutil.copy2(o, os.path.join(OUTBOX, os.path.basename(o)))
            if job["kind"] == "reels" and any(os.path.exists(o) for o in outs):
                try: write_upload_info(batch, name, cap, OUTBOX, state)
                except Exception as e: log(f"업로드정보 쓰기 실패: {str(e)[:100]}")
            elif cap:
                with open(os.path.join(OUTBOX, f"{name}_캡션.txt"), "w", encoding="utf-8") as f: f.write(cap + "\n")
            open(os.path.join(batch, ".done"), "w").write("\n".join(outs))
            log(f"✅ 완성: {', '.join(os.path.basename(o) for o in outs if os.path.exists(o))} ({(time.time()-t0)/60:.0f}분)")
        except Exception as e:
            log(f"❌ 실패: {name} - {str(e)[:200]}"); traceback.print_exc()
        save_json(STATE_P, state)


if __name__ == "__main__":
    main()
