"""유튜브 쇼츠 올리기 (YouTube Data API v3, 구글 공식). 비밀번호는 쓰지 않는다.

준비(사용자가 직접, 한 번): 구글 클라우드 콘솔에서 프로젝트 → YouTube Data API v3 사용 →
OAuth 클라이언트(데스크톱 앱) 만들기 → JSON 내려받기. 그다음 터미널에서:
  python3 yt.py setup <내려받은 client_secret.json>   # ~/.config/reels-poster/ 로 복사(권한 600)
  python3 yt.py auth      # 브라우저가 열리면 본인이 구글 로그인·허용 → 열쇠 저장
  python3 yt.py whoami    # 연결된 채널 이름 확인

주의: 구글 심사(audit)를 받지 않은 프로젝트로 올린 영상은 '비공개'로 잠긴다(구글 정책).
그 경우 예약 공개가 안 되므로 유튜브 스튜디오에서 직접 공개로 바꾸거나, 심사를 신청해야 한다.
"""
import os, sys, json, time, base64, hashlib, secrets, shutil, urllib.parse, webbrowser
import http.server, threading
import requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import secret_path, load_json, save_json, cfg

AUTH_URL = os.environ.get("RP_YT_AUTH", "https://accounts.google.com/o/oauth2/v2/auth")
TOKEN_URL = os.environ.get("RP_YT_TOKEN", "https://oauth2.googleapis.com/token")
API = os.environ.get("RP_YT_API", "https://www.googleapis.com/youtube/v3")
UPLOAD = os.environ.get("RP_YT_UPLOAD", "https://www.googleapis.com/upload/youtube/v3/videos")
SCOPES = "https://www.googleapis.com/auth/youtube"   # 올리기 + 채널 소개·배너·썸네일 수정 (예전 열쇠면 yt.py auth 다시)
CLIENT = lambda: secret_path("youtube_client.json")
TOKEN = lambda: secret_path("youtube_token.json")


def client():
    d = load_json(CLIENT())
    if not d:
        raise SystemExit("유튜브 연결 전이에요: python3 yt.py setup <client_secret.json> 을 먼저 하세요.")
    return d.get("installed") or d.get("web") or d


def setup(src):
    d = load_json(os.path.expanduser(src))
    if not d or not (d.get("installed") or d.get("web")):
        raise SystemExit("구글 OAuth 클라이언트 JSON 이 아니에요 (데스크톱 앱 유형으로 만드세요).")
    shutil.copyfile(os.path.expanduser(src), CLIENT())
    os.chmod(CLIENT(), 0o600)
    print("저장했어요. 이제 python3 yt.py auth")


def auth():
    c = client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write("연결됐어요. 이 창은 닫아도 돼요.".encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    print("브라우저에서 본인 구글 계정으로 로그인하고 '허용'을 눌러 주세요.\n(안 열리면 이 주소를 직접 여세요)\n" + url)
    webbrowser.open(url)
    t = threading.Thread(target=srv.handle_request); t.start(); t.join(timeout=600)
    srv.server_close()
    if got.get("state") != state or "code" not in got:
        raise SystemExit(f"연결 실패: {got.get('error', '응답 없음')}")
    r = requests.post(TOKEN_URL, data={
        "code": got["code"], "client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
        "redirect_uri": redirect, "grant_type": "authorization_code", "code_verifier": verifier}, timeout=30)
    r.raise_for_status()
    tok = r.json(); tok["obtained"] = int(time.time())
    save_json(TOKEN(), tok, secret=True)
    print("연결됐어요."); whoami()


def access_token():
    tok = load_json(TOKEN())
    if not tok:
        raise SystemExit("유튜브 연결 전이에요: python3 yt.py auth")
    if time.time() > tok.get("obtained", 0) + tok.get("expires_in", 0) - 120:
        c = client()
        r = requests.post(TOKEN_URL, data={"client_id": c["client_id"], "client_secret": c.get("client_secret", ""),
                                           "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"}, timeout=30)
        r.raise_for_status()
        tok.update(r.json()); tok["obtained"] = int(time.time())
        save_json(TOKEN(), tok, secret=True)
    return tok["access_token"]


def whoami():
    r = requests.get(f"{API}/channels", params={"part": "snippet", "mine": "true"},
                     headers={"Authorization": f"Bearer {access_token()}"}, timeout=30)
    r.raise_for_status()
    items = r.json().get("items", [])
    print("채널:", items[0]["snippet"]["title"] if items else "(채널 없음)")
    return items


def upload(video, meta, publish_at_iso=None):
    """publish_at_iso 가 있으면 비공개로 올리고 그 시각에 공개 예약. 반환: 영상 id."""
    yc = cfg()["youtube"]
    status = {"privacyStatus": "private" if publish_at_iso else yc["privacy_after_publish"],
              "selfDeclaredMadeForKids": bool(yc["made_for_kids"])}
    if publish_at_iso:
        status["publishAt"] = publish_at_iso
    body = {"snippet": {"title": meta["title"], "description": meta.get("description", ""),
                        "tags": meta.get("tags", []), "categoryId": str(yc["category_id"])},
            "status": status}
    size = os.path.getsize(video)
    h = {"Authorization": f"Bearer {access_token()}", "Content-Type": "application/json; charset=UTF-8",
         "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"}
    r = requests.post(UPLOAD, params={"uploadType": "resumable", "part": "snippet,status"},
                      headers=h, data=json.dumps(body), timeout=60)
    r.raise_for_status()
    loc = r.headers["Location"]
    with open(video, "rb") as f:
        r = requests.put(loc, data=f, headers={"Authorization": h["Authorization"], "Content-Type": "video/mp4",
                                               "Content-Length": str(size)}, timeout=3600)
    r.raise_for_status()
    d = r.json()
    return d["id"], d.get("status", {})


def _h():
    return {"Authorization": f"Bearer {access_token()}"}


def channel_update(path):
    """채널 소개·키워드·국가·언어 바꾸기. path: {"description","keywords","country","defaultLanguage"}"""
    want = load_json(os.path.expanduser(path))
    r = requests.get(f"{API}/channels", params={"part": "brandingSettings", "mine": "true"}, headers=_h(), timeout=30)
    r.raise_for_status(); it = r.json()["items"][0]
    bs = it.get("brandingSettings", {}); ch = bs.setdefault("channel", {})
    for k in ("description", "keywords", "country", "defaultLanguage", "unsubscribedTrailer"):
        if k in want: ch[k] = want[k]
    body = {"id": it["id"], "brandingSettings": {"channel": ch, **({"image": bs["image"]} if "image" in bs else {})}}
    r = requests.put(f"{API}/channels", params={"part": "brandingSettings"}, headers={**_h(), "Content-Type": "application/json"},
                     data=json.dumps(body), timeout=30)
    if r.status_code >= 400: raise SystemExit(f"채널 수정 실패: {r.text[:400]}")
    print("채널 소개를 바꿨어요.")


def banner(img):
    """배너 이미지(2048x1152 이상, 6MB 이하) 올려서 채널 배너로."""
    with open(os.path.expanduser(img), "rb") as f:
        r = requests.post("https://www.googleapis.com/upload/youtube/v3/channelBanners/insert",
                          headers={**_h(), "Content-Type": "image/jpeg"}, data=f.read(), timeout=120)
    if r.status_code >= 400: raise SystemExit(f"배너 올리기 실패: {r.text[:400]}")
    url = r.json()["url"]
    r = requests.get(f"{API}/channels", params={"part": "brandingSettings", "mine": "true"}, headers=_h(), timeout=30)
    it = r.json()["items"][0]; bs = it.get("brandingSettings", {})
    bs.setdefault("image", {})["bannerExternalUrl"] = url
    r = requests.put(f"{API}/channels", params={"part": "brandingSettings"}, headers={**_h(), "Content-Type": "application/json"},
                     data=json.dumps({"id": it["id"], "brandingSettings": {"channel": bs.get("channel", {}), "image": bs["image"]}}), timeout=30)
    if r.status_code >= 400: raise SystemExit(f"배너 적용 실패: {r.text[:400]}")
    print("배너를 바꿨어요.")


def upload_long(video, meta_path, privacy="private"):
    """긴 영상 올리기. meta: {"title","description","tags","thumbnail","lang"}. 반환: 영상 id."""
    m = load_json(os.path.expanduser(meta_path)); lang = m.get("lang", "en")
    body = {"snippet": {"title": m["title"][:100], "description": m.get("description", "")[:5000], "tags": m.get("tags", []),
                        "categoryId": str(m.get("category", 19)), "defaultLanguage": lang, "defaultAudioLanguage": lang},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    size = os.path.getsize(video)
    r = requests.post(UPLOAD, params={"uploadType": "resumable", "part": "snippet,status"},
                      headers={**_h(), "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Length": str(size),
                               "X-Upload-Content-Type": "video/mp4"}, data=json.dumps(body), timeout=60)
    r.raise_for_status(); loc = r.headers["Location"]
    with open(video, "rb") as f:
        r = requests.put(loc, data=f, headers={**_h(), "Content-Type": "video/mp4", "Content-Length": str(size)}, timeout=7200)
    r.raise_for_status(); vid = r.json()["id"]
    print(f"올렸어요: https://youtu.be/{vid} ({r.json().get('status', {}).get('privacyStatus')})")
    if m.get("thumbnail"):
        with open(os.path.expanduser(m["thumbnail"]), "rb") as f:
            t = requests.post("https://www.googleapis.com/upload/youtube/v3/thumbnails/set", params={"videoId": vid},
                              headers={**_h(), "Content-Type": "image/jpeg"}, data=f.read(), timeout=120)
        print("썸네일:", "적용" if t.status_code < 400 else f"실패(채널 전화 인증이 필요할 수 있어요) {t.text[:200]}")
    return vid


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "setup" and len(sys.argv) > 2: setup(sys.argv[2])
    elif cmd == "auth": auth()
    elif cmd == "whoami": whoami()
    elif cmd == "channel" and len(sys.argv) > 2: channel_update(sys.argv[2])
    elif cmd == "banner" and len(sys.argv) > 2: banner(sys.argv[2])
    elif cmd == "upload-long" and len(sys.argv) > 3:
        upload_long(sys.argv[2], sys.argv[3], sys.argv[sys.argv.index("--privacy") + 1] if "--privacy" in sys.argv else "private")
    else: sys.exit(__doc__)
