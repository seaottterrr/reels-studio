"""게시 큐. 사용:
  python3 postqueue.py add <지역폴더> [이름 ...]     점검 통과한 글을 빈 시각 칸에 넣는다 (상태: 승인 대기)
  python3 postqueue.py approve <이름|all> [instagram|youtube]   ← 사용자가 채팅에서 '올려'라고 한 것만
  python3 postqueue.py unapprove <이름|all>
  python3 postqueue.py move <이름> "2026-12-08 18:30"
  python3 postqueue.py remove <이름>
  python3 postqueue.py list
  python3 postqueue.py preview [이름]   올리기 직전 확인 (이름 없으면 다음 차례)
게시표: ~/Desktop/릴스/_게시/게시표.txt
"""
import os, sys, glob, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_json, load_queue, save_queue, cfg, now, parse_when, DAYS, PLATFORMS, TABLE, log


def next_slot(taken, after):
    slots = []
    for s in cfg()["slots"]:
        day, hm = s.split()
        slots.append((DAYS.index(day), hm))
    d = after.replace(second=0, microsecond=0)
    for i in range(0, 120):
        day = (d + datetime.timedelta(days=i)).date()
        for wd, hm in sorted(slots, key=lambda x: x[1]):
            if day.weekday() != wd:
                continue
            when = f"{day:%Y-%m-%d} {hm}"
            if parse_when(when) > after and when not in taken:
                return when
    raise SystemExit("빈 칸을 못 찾았어요 (slots 설정 확인)")


def find(q, name):
    hits = q["items"] if name == "all" else [i for i in q["items"] if i["name"] == name]
    if not hits:
        raise SystemExit(f"큐에 없음: {name}")
    return hits


def main(a):
    q = load_queue()
    cmd = a[0] if a else "list"
    on = [p for p in PLATFORMS if cfg()["platforms"].get(p)]
    if cmd == "add":
        work = os.path.join(os.path.abspath(os.path.expanduser(a[1])), "게시작업")
        names = set(a[2:])
        have = {i["name"] for i in q["items"]}
        taken = {i["when"] for i in q["items"] if i.get("when")}
        after = now() + datetime.timedelta(hours=2)
        added = 0
        for p in sorted(glob.glob(os.path.join(work, "*.post.json"))):
            name = os.path.basename(p)[:-len(".post.json")]
            if (names and name not in names) or name in have:
                continue
            if not load_json(p, {}).get("checked"):
                print(f"건너뜀(점검 전/실패): {name}"); continue
            when = next_slot(taken, after); taken.add(when)
            q["items"].append({"name": name, "post": p, "when": when,
                               "status": {pl: "ready" for pl in on}, "result": {}})
            added += 1
        save_queue(q); print(f"{added}편 추가")
    elif cmd == "approve":
        pls = [a[2]] if len(a) > 2 else on
        for it in find(q, a[1]):
            for pl in pls:
                if it["status"].get(pl) == "ready":
                    it["status"][pl] = "approved"
            log(f"승인: {it['name']} {pls}")
        save_queue(q)
    elif cmd == "unapprove":
        for it in find(q, a[1]):
            for pl, st in it["status"].items():
                if st == "approved":
                    it["status"][pl] = "ready"
        save_queue(q)
    elif cmd == "move":
        it = find(q, a[1])[0]; parse_when(a[2]); it["when"] = a[2]; save_queue(q)
    elif cmd == "remove":
        q["items"] = [i for i in q["items"] if i["name"] != a[1]]; save_queue(q)
    elif cmd == "preview":      # 올리기 직전 확인용: 무엇이 어디에 어떤 글로 올라가는지
        its = find(q, a[1]) if len(a) > 1 else [i for i in sorted(q["items"], key=lambda i: i["when"])
                                                  if any(s in ("ready", "approved") for s in i["status"].values())][:1]
        for it in its:
            p = load_json(it["post"], {})
            print(f"■ {it['name']}   올릴 시각 {it['when']}\n영상: {p.get('video')}\n")
            print(f"[인스타 캡션]\n{p.get('instagram', {}).get('caption', '')}\n")
            y = p.get("youtube", {})
            print(f"[유튜브] {y.get('title', '')}\n{y.get('description', '')}\n태그: {', '.join(y.get('tags', []))}\n")
            print("점검:", "통과" if p.get("checked") else "통과 전", *(f"\n  ✗ {x}" for x in p.get("problems", [])))
        return
    save_queue(q) if cmd == "list" else None
    print(open(TABLE, encoding="utf-8").read())


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    main(sys.argv[1:])
