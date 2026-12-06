"""인스타 릴스 올리기 (Meta 공식 Instagram API, 인스타 로그인 방식). 비밀번호·매크로·스크래핑 없음.

준비(사용자가 직접, 한 번):
 1. 인스타 계정을 '프로페셔널(크리에이터 또는 비즈니스)' 계정으로 바꾼다 (인스타 앱 설정).
 2. developers.facebook.com 에서 앱 만들기 → 'Instagram' 제품 추가 → 'Instagram 로그인으로 API 설정'
    → 내 인스타 계정 추가 → 권한 instagram_business_basic, instagram_business_content_publish
    → '액세스 토큰 생성' (60일짜리).
 3. 터미널에서  python3 ig.py setup   → 토큰을 붙여 넣는다(화면에 안 보임). ~/.config/reels-poster/instagram.json (권한 600)
 4. python3 ig.py whoami   → 계정 이름이 나오면 끝.
토큰은 60일마다 python3 ig.py refresh (post.py 가 20일마다 자동으로 해 둠).
"""
import os, sys, time, getpass
import requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import secret_path, load_json, save_json, cfg

SECRET = lambda: secret_path("instagram.json")


def base():
    c = cfg()["instagram"]
    host = os.environ.get("RP_IG_BASE") or f"https://{c['graph_host']}"
    return f"{host}/{c['api_version']}"


def creds():
    d = load_json(SECRET())
    if not d or not d.get("token"):
        raise SystemExit("인스타 연결 전이에요: python3 ig.py setup")
    return d


def setup():
    tok = getpass.getpass("인스타 액세스 토큰 붙여넣기 (화면에 안 보여요): ").strip()
    if not tok:
        raise SystemExit("토큰이 비었어요.")
    r = requests.get(f"{base()}/me", params={"fields": "user_id,username,account_type", "access_token": tok}, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"토큰이 맞지 않아요: {r.text[:200]}")
    me = r.json()
    save_json(SECRET(), {"token": tok, "user_id": me.get("user_id") or me.get("id"),
                         "username": me.get("username"), "saved": int(time.time())}, secret=True)
    print(f"연결됐어요: @{me.get('username')} ({me.get('account_type', '')})")


def whoami():
    d = creds()
    r = requests.get(f"{base()}/me", params={"fields": "user_id,username,account_type", "access_token": d["token"]}, timeout=30)
    r.raise_for_status()
    print("인스타:", "@" + r.json().get("username", "?"))
    return r.json()


def refresh(force=False):
    d = creds()
    if not force and time.time() - d.get("saved", 0) < 20 * 86400:
        return
    host = os.environ.get("RP_IG_BASE") or f"https://{cfg()['instagram']['graph_host']}"
    r = requests.get(f"{host}/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": d["token"]}, timeout=30)
    r.raise_for_status()
    d["token"] = r.json()["access_token"]; d["saved"] = int(time.time())
    save_json(SECRET(), d, secret=True)
    print("인스타 토큰을 새로 받았어요 (60일 연장).")


def publish(video, caption, wait_max=900):
    """릴스 한 편 올리기. 반환: (media_id, permalink)."""
    d = creds()
    tok, uid = d["token"], d["user_id"]
    r = requests.post(f"{base()}/{uid}/media", data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption,
        "share_to_feed": "true" if cfg()["instagram"]["share_to_feed"] else "false", "access_token": tok}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"컨테이너 만들기 실패: {r.text[:300]}")
    j = r.json()
    cid = j["id"]
    uri = j.get("uri") or os.environ.get("RP_IG_UPLOAD", "https://rupload.facebook.com/ig-api-upload") + \
        f"/{cfg()['instagram']['api_version']}/{cid}"
    size = os.path.getsize(video)
    with open(video, "rb") as f:
        r = requests.post(uri, data=f, headers={"Authorization": f"OAuth {tok}", "offset": "0",
                                                "file_size": str(size)}, timeout=3600)
    if r.status_code != 200:
        raise RuntimeError(f"영상 보내기 실패: {r.text[:300]}")
    t0 = time.time()
    while True:
        s = requests.get(f"{base()}/{cid}", params={"fields": "status_code,status", "access_token": tok}, timeout=30).json()
        code = s.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED") or time.time() - t0 > wait_max:
            raise RuntimeError(f"인스타 처리 실패: {s}")
        time.sleep(float(os.environ.get("RP_POLL", "10")))
    r = requests.post(f"{base()}/{uid}/media_publish", data={"creation_id": cid, "access_token": tok}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"게시 실패: {r.text[:300]}")
    mid = r.json()["id"]
    link = requests.get(f"{base()}/{mid}", params={"fields": "permalink", "access_token": tok}, timeout=30).json().get("permalink", "")
    return mid, link


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "setup": setup()
    elif cmd == "whoami": whoami()
    elif cmd == "refresh": refresh(force=True)
    else: sys.exit(__doc__)
