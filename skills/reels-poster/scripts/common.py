"""reels-poster 공통: 경로, 설정, 게시 큐.

- 열쇠(토큰)는 ~/.config/reels-poster/ 에만 둔다 (권한 600, iCloud·깃허브에 올리지 않는다).
- 게시 큐와 게시표는 ~/Desktop/릴스/_게시/ 에 둔다.
"""
import os, json, datetime, subprocess

CONF_DIR = os.path.expanduser(os.environ.get("REELS_POSTER_CONF", "~/.config/reels-poster"))
HOME_DIR = os.path.expanduser(os.environ.get("REELS_POSTER_HOME", "~/Desktop/릴스/_게시"))
QUEUE = os.path.join(HOME_DIR, "queue.json")
TABLE = os.path.join(HOME_DIR, "게시표.txt")
LOG = os.path.join(HOME_DIR, "게시기록.txt")
DAYS = "월화수목금토일"
PLATFORMS = ("instagram", "youtube")

DEFAULT_CFG = {
    # 올릴 시각 칸 (한국 시각). 한 칸에 한 편, 두 플랫폼에 같이 올린다.
    "slots": ["월 09:00", "화 18:30", "수 12:00", "목 09:00", "금 20:00", "토 11:00", "일 19:00"],
    "timezone_offset": "+09:00",
    "platforms": {"instagram": True, "youtube": True},
    "instagram": {"graph_host": "graph.instagram.com", "api_version": "v21.0", "share_to_feed": True},
    "youtube": {"privacy_after_publish": "public", "category_id": "19", "made_for_kids": False},
}


def load_json(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(p, d, secret=False):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    if secret:
        os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def cfg():
    c = json.loads(json.dumps(DEFAULT_CFG))
    user = load_json(os.path.join(CONF_DIR, "config.json"), {}) or {}
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(c.get(k), dict):
            c[k].update(v)
        else:
            c[k] = v
    return c


def secret_path(name):
    os.makedirs(CONF_DIR, exist_ok=True)
    os.chmod(CONF_DIR, 0o700)
    return os.path.join(CONF_DIR, name)


def now():
    return datetime.datetime.now()


def parse_when(s):
    return datetime.datetime.strptime(s, "%Y-%m-%d %H:%M")


def iso_with_tz(s):
    return parse_when(s).strftime("%Y-%m-%dT%H:%M:00") + cfg()["timezone_offset"]


def probe(path):
    """길이(초), 가로, 세로, 크기(MB)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", path],
                         capture_output=True, text=True).stdout
    d = json.loads(out or "{}")
    s = (d.get("streams") or [{}])[0]
    return {"duration": round(float(d.get("format", {}).get("duration", 0)), 1),
            "width": s.get("width"), "height": s.get("height"),
            "mb": round(os.path.getsize(path) / 1e6, 1)}


def load_queue():
    return load_json(QUEUE, {"items": []})


def save_queue(q):
    save_json(QUEUE, q)
    write_table(q)


def log(msg):
    os.makedirs(HOME_DIR, exist_ok=True)
    line = f"{now():%Y-%m-%d %H:%M} {msg}"
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


STATE_KO = {"draft": "캡션 확인 전", "ready": "승인 대기", "approved": "승인됨",
            "scheduled": "예약됨", "posted": "올라감", "failed": "실패", "skipped": "건너뜀"}


def write_table(q):
    os.makedirs(HOME_DIR, exist_ok=True)
    rows = sorted(q["items"], key=lambda i: i.get("when") or "9999")
    with open(TABLE, "w", encoding="utf-8") as f:
        f.write("게시표 (자동으로 다시 써져요. 고치지 말고 Claude 에게 말해 주세요)\n")
        f.write("상태: 캡션 확인 전 → 승인 대기 → 승인됨 → 예약됨/올라감\n\n")
        for it in rows:
            w = it.get("when")
            d = parse_when(w) if w else None
            when = f"{d:%m/%d}({DAYS[d.weekday()]}) {d:%H:%M}" if d else "시각 미정     "
            st = "  ".join(f"{ {'instagram': '인스타', 'youtube': '유튜브'}[p]}:{STATE_KO.get(it['status'].get(p, 'draft'), '?')}"
                           for p in PLATFORMS if p in it["status"])
            f.write(f"{when}  {it['name']:<24} {st}\n")
        f.write("\n" + "\n".join(pace_notes(q)) + "\n")


def pace_notes(q):
    """업로드 빈도 점검 (refs/업로드빈도_성장전략: 주 7~14편이 가장 좋고, 14편 넘으면 역효과, 공백은 금물)."""
    t = now()
    left = [parse_when(i["when"]) for i in q["items"] if i.get("when")
            and parse_when(i["when"]) >= t and any(s not in ("posted", "skipped") for s in i["status"].values())]
    notes = []
    if not left:
        return ["⚠ 앞으로 올릴 릴스가 없어요. 오래 쉬면 팔로워가 줄어요 → 새 릴스를 만들어 주세요."]
    last = max(left)
    days = (last.date() - t.date()).days
    notes.append(f"앞으로 {len(left)}편, {last:%m/%d}까지 약 {days}일 치가 남았어요 (목표: 하루 1편, 주 7~14편).")
    if days < 14:
        notes.append("⚠ 2주 안에 게시표가 끝나요 → 새 릴스를 미리 만들어 두세요.")
    weeks = {}
    for d in left:
        k = d.isocalendar()[:2]; weeks[k] = weeks.get(k, 0) + 1
    over = [f"{w[1]}주차 {n}편" for w, n in sorted(weeks.items()) if n > 14]
    if over:
        notes.append("⚠ 한 주 14편 넘음 (오히려 덜 자라요): " + ", ".join(over))
    return notes
