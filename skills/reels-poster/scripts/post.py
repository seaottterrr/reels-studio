"""승인된 글만 올린다. 기본은 '연습'(아무것도 안 올리고 할 일만 보여 줌).

  python3 post.py              연습: 무엇을 언제 올릴지 보여 줌
  python3 post.py --go         실제로 올림
     - 유튜브: 승인된 편을 지금 올리고, 게시표 시각에 공개되도록 예약(유튜브가 보관).
     - 인스타: 게시표 시각이 지난 승인된 편만 올림 (인스타 API 에는 예약이 없어서,
               시각이 되면 이 명령이 다시 돌아야 함 → 타이머 install_timer.sh 또는 직접 실행)
  python3 post.py --go --now <이름>   그 편을 시각과 상관없이 지금 올림 (승인된 것만)

승인(postqueue.py approve)은 사용자가 채팅에서 분명히 '올려'라고 한 편에만 한다.
"""
import os, sys, datetime, fcntl
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_json, load_queue, save_queue, now, parse_when, iso_with_tz, log, HOME_DIR, cfg


def main(argv):
    go = "--go" in argv
    force = argv[argv.index("--now") + 1] if "--now" in argv else None
    os.makedirs(HOME_DIR, exist_ok=True)
    lock = open(os.path.join(HOME_DIR, ".lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("다른 게시가 진행 중이에요."); return
    q = load_queue()
    t = now()
    plat = cfg()["platforms"]
    if go and plat.get("instagram") and any(i["status"].get("instagram") == "approved" for i in q["items"]):
        try:
            import ig; ig.refresh()
        except SystemExit as e:
            log(f"인스타: {e}")
        except Exception as e:
            log(f"인스타 토큰 갱신 실패: {str(e)[:150]}")
    did = 0
    for it in sorted(q["items"], key=lambda i: i["when"]):
        if force and it["name"] != force:
            continue
        post = load_json(it["post"], {})
        when = parse_when(it["when"])
        due = force or when <= t
        if not post.get("checked"):
            if any(s == "approved" for s in it["status"].values()):
                log(f"보류(점검 통과 전): {it['name']}")
            continue
        # 유튜브: 승인되면 바로 올리고 공개 예약
        if plat.get("youtube") and it["status"].get("youtube") == "approved":
            pub = None if (due or when - t < datetime.timedelta(minutes=20)) else iso_with_tz(it["when"])
            if not go:
                print(f"[연습] 유튜브 ← {it['name']}  ({'지금 공개' if not pub else '공개 예약 ' + it['when']})  제목: {post['youtube']['title']}")
            else:
                try:
                    import yt
                    vid, st = yt.upload(post["video"], post["youtube"], pub)
                    it["result"]["youtube"] = {"id": vid, "url": f"https://youtube.com/shorts/{vid}",
                                               "privacy": st.get("privacyStatus"), "at": f"{t:%Y-%m-%d %H:%M}"}
                    it["status"]["youtube"] = "scheduled" if pub else "posted"
                    log(f"유튜브 {'예약' if pub else '공개'}: {it['name']} → https://youtube.com/shorts/{vid}")
                    if pub and st.get("privacyStatus") == "private" and not st.get("publishAt"):
                        log("  ⚠ 예약 정보가 빠졌어요. 구글 심사 전 프로젝트라 비공개로 잠겼을 수 있어요 → 스튜디오에서 확인")
                except SystemExit as e:
                    log(f"유튜브: {e}"); break
                except Exception as e:
                    it["status"]["youtube"] = "failed"; it["result"]["youtube"] = {"error": str(e)[:300]}
                    log(f"유튜브 실패: {it['name']}: {str(e)[:200]}")
                save_queue(q)
            did += 1
        # 인스타: 시각이 되면 올림
        if plat.get("instagram") and it["status"].get("instagram") == "approved":
            if not due:
                if not go:
                    print(f"[연습] 인스타 ← {it['name']}  {it['when']} 에 올릴 예정 (그때 post.py --go 가 돌아야 함)")
                continue
            if t - when > datetime.timedelta(hours=12) and not force:
                log(f"인스타 보류: {it['name']} 시각이 12시간 넘게 지났어요 → 시각을 다시 정해 주세요 (postqueue.py move)")
                continue
            if not go:
                print(f"[연습] 인스타 ← {it['name']}  지금 올릴 차례  캡션 첫 줄: {post['instagram']['caption'].splitlines()[0]}")
            else:
                try:
                    import ig
                    mid, link = ig.publish(post["video"], post["instagram"]["caption"])
                    it["result"]["instagram"] = {"id": mid, "url": link, "at": f"{now():%Y-%m-%d %H:%M}"}
                    it["status"]["instagram"] = "posted"
                    log(f"인스타 게시: {it['name']} → {link}")
                except SystemExit as e:
                    log(f"인스타: {e}"); break
                except Exception as e:
                    it["status"]["instagram"] = "failed"; it["result"]["instagram"] = {"error": str(e)[:300]}
                    log(f"인스타 실패: {it['name']}: {str(e)[:200]}")
                save_queue(q)
            did += 1
    save_queue(q)
    if not did:
        print("지금 할 일이 없어요 (승인된 편이 없거나 아직 시각 전).")


if __name__ == "__main__":
    if "-h" in sys.argv or "--help" in sys.argv:
        sys.exit(__doc__)
    main(sys.argv[1:])
