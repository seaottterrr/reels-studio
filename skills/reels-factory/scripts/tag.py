"""클립 꼬리표 달기 / 조회.
  python3 tag.py <영상폴더> set <클립> "태그1,태그2" "한 줄 설명" ["장소"]
  python3 tag.py <영상폴더> bulk tags.json      # {"IMG_3696": {"tags": [...], "desc": "...", "place": "..."}}
  python3 tag.py <영상폴더> list [태그]          # 태그로 찾기
  python3 tag.py <영상폴더> used <클립,...> <릴스이름>   # 사용 기록
"""
import os, sys
from common import load_json, save_json, work_dir


def main():
    folder = os.path.abspath(sys.argv[1]); cmd = sys.argv[2]
    lp = os.path.join(work_dir(folder), "library.json"); lib = load_json(lp, None)
    if lib is None: sys.exit("library.json 없음: 먼저 index.py 실행")
    C = lib["clips"]
    if cmd == "set":
        k = sys.argv[3]; C[k]["tags"] = [t.strip() for t in sys.argv[4].split(",") if t.strip()]
        C[k]["desc"] = sys.argv[5] if len(sys.argv) > 5 else C[k].get("desc", "")
        if len(sys.argv) > 6: C[k]["place"] = sys.argv[6]
    elif cmd == "bulk":
        for k, v in load_json(sys.argv[3], {}).items():
            if k in C: C[k].update({kk: vv for kk, vv in v.items() if kk in ("tags", "desc", "place")})
    elif cmd == "used":
        for k in sys.argv[3].split(","):
            if k in C and sys.argv[4] not in C[k]["used_in"]: C[k]["used_in"].append(sys.argv[4])
    elif cmd == "list":
        want = sys.argv[3] if len(sys.argv) > 3 else None
        for k in sorted(C):
            c = C[k]
            if want and want not in c["tags"]: continue
            good = " ".join(f"{a}-{b}" for a, b in c["good"][:4])
            print(f"{k}  {c['duration']:5.1f}s  {(c.get('created') or '')[:10]}  [{','.join(c['tags'])}]  {c.get('place','')}  "
                  f"{c.get('desc','')}  good:{good}  used:{len(c['used_in'])}")
        return
    save_json(lp, lib); print("저장:", lp)


if __name__ == "__main__":
    main()
