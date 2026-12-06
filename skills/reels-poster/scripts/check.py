"""게시 글 점검. 사용: python3 check.py <지역폴더> [이름 ...]

플랫폼 규칙(길이·해시태그·세로 영상·시간)과, 설치된 instagram-agent 도구
(ig-caption/caption.py: 피드에 보이는 125자, ig-human/detect.py: AI 티 단어·기호)를 돌린다.
통과하면 post.json 의 "checked": true. 실패 이유는 "problems" 에 적힌다.
"""
import os, sys, glob, json, subprocess, re, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_json, save_json, probe

IG = os.path.expanduser("~/.claude/plugins/cache/instagram-agent-skill/instagram-agent/1.0.0/skills")
KOREAN = re.compile(r"[가-힣]")


def run_json(args):
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=60).stdout
        return json.loads(out)
    except Exception:
        return None


def check_post(post):
    probs, notes = [], []
    v = post.get("video", "")
    if not os.path.exists(v):
        return [f"영상 파일 없음: {v}"], notes
    info = probe(v)
    if not (info["height"] and info["width"] and info["height"] > info["width"]):
        probs.append(f"세로 영상이 아님 ({info['width']}x{info['height']})")
    # Instagram
    cap = (post.get("instagram") or {}).get("caption", "").strip()
    if not cap:
        probs.append("인스타 캡션이 비어 있음")
    else:
        if KOREAN.search(cap):
            probs.append("인스타 캡션에 한글이 있음 (규칙: 영어)")
        if not 3 <= info["duration"] <= 900:
            probs.append(f"인스타 릴스 길이 범위(3초~15분) 밖: {info['duration']}초")
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write(cap); tmp = f.name
        cj = run_json([sys.executable, os.path.join(IG, "ig-caption", "caption.py"), tmp, "--json"])
        dj = run_json([sys.executable, os.path.join(IG, "ig-human", "detect.py"), tmp, "--json"])
        os.unlink(tmp)
        if cj:
            for c in cj.get("checks", []):
                if c["status"] == "FAIL":
                    probs.append(f"캡션 {c['check']}: {c['detail']}")
                elif c["status"] == "WARN":
                    notes.append(f"캡션 {c['check']}: {c['detail']}")
        else:
            notes.append("ig-caption 도구를 못 찾음 (점검 일부 건너뜀)")
        if dj:
            ch = dj.get("checks", {})
            for k in ("SLOP DENSITY", "FINGERPRINT"):     # 짧은 캡션은 나머지 셋이 의미 없음
                if k in ch and ch[k]["score"] < 80:
                    probs.append(f"AI 티 {k}: {ch[k]['detail']}")
    # YouTube
    yt = post.get("youtube") or {}
    t, d, tags = yt.get("title", "").strip(), yt.get("description", ""), yt.get("tags", [])
    if not t:
        probs.append("유튜브 제목이 비어 있음")
    else:
        if len(t) > 100: probs.append(f"유튜브 제목 100자 넘음 ({len(t)})")
        if "<" in t or ">" in t: probs.append("유튜브 제목에 < > 는 못 씀")
        if KOREAN.search(t + d): probs.append("유튜브 제목/설명에 한글이 있음 (규칙: 영어)")
        if info["duration"] > 180: probs.append(f"쇼츠는 3분 이하: {info['duration']}초")
        if len(d) > 5000: probs.append("유튜브 설명 5000자 넘음")
        if sum(len(x) + 1 for x in tags) > 500: probs.append("유튜브 태그 합계 500자 넘음")
        if "#shorts" not in (t + " " + d).lower(): notes.append("#Shorts 가 없음 (넣는 게 좋음)")
    return probs, notes


def main(region, names=None):
    work = os.path.join(os.path.abspath(os.path.expanduser(region)), "게시작업")
    ok = 0
    files = sorted(glob.glob(os.path.join(work, "*.post.json")))
    for p in files:
        name = os.path.basename(p)[:-len(".post.json")]
        if names and name not in names:
            continue
        post = load_json(p, {})
        probs, notes = check_post(post)
        post["checked"] = not probs
        post["problems"], post["notes"] = probs, notes
        save_json(p, post)
        ok += not probs
        print(f"{'통과' if not probs else '고칠 것'}  {name}")
        for x in probs: print(f"   ✗ {x}")
        for x in notes: print(f"   · {x}")
    print(f"\n{ok}/{len(files)}편 통과")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:] or None)
