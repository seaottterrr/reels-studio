"""완성 릴스마다 게시 재료(brief)를 모으고, 플랫폼별 글 틀(<이름>.post.json)을 만든다.

사용: python3 pack.py <지역폴더> [이름 ...]
  → <지역폴더>/게시작업/brief.json  (Claude 가 읽고 글을 쓴다)
  → <지역폴더>/게시작업/<이름>.post.json  (비어 있으면 틀만. 이미 있으면 건드리지 않음)

GPS(위도·경도)는 brief 에 넣지 않는다. 화면 글자, 꼬리표, 장소 이름, 날짜만.
"""
import os, sys, glob, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_json, save_json, probe

TEMPLATE = {
    "instagram": {"caption": ""},
    "youtube": {"title": "", "description": "", "tags": []},
    "checked": False,
}


def plan_texts(plan):
    out = []
    for key in ("titles", "main"):
        for m in plan.get(key, []) or []:
            if m.get("text"):
                out.append(m["text"])
            for ln in m.get("lines", []) or []:
                out.append(ln[0] if isinstance(ln, list) else str(ln))
    for s in plan.get("stickers", []) or []:
        if s.get("text"):
            out.append(s["text"])
    return [t for t in out if t and t.strip()]


def main(region, names=None):
    region = os.path.abspath(os.path.expanduser(region))
    done = os.path.join(region, "완성")
    lib = load_json(os.path.join(region, "릴스작업", "library.json"), {"clips": {}})["clips"]
    work = os.path.join(region, "게시작업")
    os.makedirs(work, exist_ok=True)
    briefs = {}
    for mp4 in sorted(glob.glob(os.path.join(done, "*.mp4"))):
        name = os.path.splitext(os.path.basename(mp4))[0]
        if names and name not in names:
            continue
        plan = load_json(os.path.join(region, "릴스작업", f"{name}.plan.json"), {}) or {}
        clips = [c.get("clip") for c in plan.get("cuts", []) if c.get("clip")]
        places, tags, dates = [], [], []
        for cid in clips:
            c = lib.get(cid) or lib.get(cid + ".mov") or {}
            if c.get("place") and c["place"] not in places:
                places.append(c["place"])
            for t in c.get("tags", []) or []:
                if t not in tags:
                    tags.append(t)
            if c.get("created"):
                dates.append(str(c["created"])[:10])
        info = probe(mp4)
        briefs[name] = {
            "video": mp4, **info,
            "on_screen_text": plan_texts(plan),
            "places": places[:8], "scene_tags": tags[:12],
            "shot_dates": [min(dates), max(dates)] if dates else [],
            "cuts": len(clips),
        }
        p = os.path.join(work, f"{name}.post.json")
        if not os.path.exists(p):
            save_json(p, {"video": mp4, **json.loads(json.dumps(TEMPLATE))})
    save_json(os.path.join(work, "brief.json"), briefs)
    print(f"{len(briefs)}편 재료 → {work}/brief.json")
    for n, b in briefs.items():
        print(f"- {n}: {b['duration']}초 {b['width']}x{b['height']} {b['mb']}MB, 장소 {', '.join(b['places'][:3]) or '?'}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:] or None)
