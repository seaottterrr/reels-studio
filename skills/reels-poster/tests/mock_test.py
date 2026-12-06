"""가짜 서버로 올리기 흐름 시험 (진짜 인스타·유튜브에 아무것도 안 보냄).
python3 tests/mock_test.py <영상.mp4>"""
import os, sys, json, threading, http.server, tempfile, subprocess, shutil, time
video = sys.argv[1]
calls = []
class H(http.server.BaseHTTPRequestHandler):
    def _body(self):
        n = int(self.headers.get("Content-Length") or 0); return self.rfile.read(n) if n else b""
    def _send(self, code, obj, headers=None):
        b = json.dumps(obj).encode(); self.send_response(code)
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        calls.append(("GET", self.path.split("?")[0]))
        if "/me" in self.path: return self._send(200, {"user_id": "1784", "username": "test_account"})
        if "/C1" in self.path: return self._send(200, {"status_code": "FINISHED"})
        if "/M1" in self.path: return self._send(200, {"permalink": "https://instagram.com/reel/TEST"})
        if "/refresh_access_token" in self.path: return self._send(200, {"access_token": "test-new"})
        self._send(404, {})
    def do_POST(self):
        b = self._body(); calls.append(("POST", self.path.split("?")[0], len(b), dict(self.headers)))
        if self.path.endswith("/media"): return self._send(200, {"id": "C1", "uri": f"http://127.0.0.1:{PORT}/rupload/C1"})
        if "/rupload/" in self.path:
            assert self.headers["file_size"] == str(len(b)) and self.headers["Authorization"].startswith("OAuth")
            return self._send(200, {"success": True})
        if self.path.endswith("/media_publish"): return self._send(200, {"id": "M1"})
        if "/yt_upload" in self.path:
            meta = json.loads(b); calls.append(("YTMETA", meta))
            return self._send(200, {}, {"Location": f"http://127.0.0.1:{PORT}/yt_put"})
        self._send(404, {})
    def do_PUT(self):
        b = self._body(); calls.append(("PUT", self.path, len(b)))
        meta = [c for c in calls if c[0] == "YTMETA"][-1][1]
        self._send(200, {"id": "YT1", "status": meta["status"]})
    def log_message(self, *a): pass
srv = http.server.HTTPServer(("127.0.0.1", 0), H); PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp(); conf = os.path.join(tmp, "conf"); home = os.path.join(tmp, "home"); os.makedirs(conf)
json.dump({"token": "test-token", "user_id": "1784", "saved": int(time.time())}, open(os.path.join(conf, "instagram.json"), "w"))
json.dump({"installed": {"client_id": "test", "client_secret": "test"}}, open(os.path.join(conf, "youtube_client.json"), "w"))
json.dump({"access_token": "test", "refresh_token": "test", "expires_in": 3600, "obtained": int(time.time())}, open(os.path.join(conf, "youtube_token.json"), "w"))
post = os.path.join(tmp, "x.post.json")
json.dump({"video": video, "checked": True, "instagram": {"caption": "Test caption.\n\n#test"},
           "youtube": {"title": "Test #Shorts", "description": "d", "tags": ["t"]}}, open(post, "w"))
import datetime
past = (datetime.datetime.now() - datetime.timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M")
future = (datetime.datetime.now() + datetime.timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
os.makedirs(home)
json.dump({"items": [
  {"name": "due_one", "post": post, "when": past, "status": {"instagram": "ready", "youtube": "ready"}, "result": {}},
  {"name": "later_one", "post": post, "when": future, "status": {"instagram": "ready", "youtube": "ready"}, "result": {}},
  {"name": "not_approved", "post": post, "when": past, "status": {"instagram": "ready", "youtube": "ready"}, "result": {}}]},
  open(os.path.join(home, "queue.json"), "w"))
env = dict(os.environ, REELS_POSTER_CONF=conf, REELS_POSTER_HOME=home, RP_IG_BASE=f"http://127.0.0.1:{PORT}",
           RP_YT_UPLOAD=f"http://127.0.0.1:{PORT}/yt_upload", RP_YT_TOKEN=f"http://127.0.0.1:{PORT}/tok", RP_POLL="0")
S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
run = lambda *a: print(subprocess.run([sys.executable, os.path.join(S, a[0]), *a[1:]], env=env, capture_output=True, text=True).stdout)
run("postqueue.py", "approve", "due_one"); run("postqueue.py", "approve", "later_one")
run("post.py")              # 연습
n_before = len(calls)
run("post.py", "--go")
q = json.load(open(os.path.join(home, "queue.json")))
st = {i["name"]: i["status"] for i in q["items"]}
print(json.dumps(st, ensure_ascii=False))
yt_metas = [c[1] for c in calls if c[0] == "YTMETA"]
assert n_before == 0, "연습 모드에서 서버 호출이 있었음"
assert st["due_one"] == {"instagram": "posted", "youtube": "posted"}
assert st["later_one"] == {"instagram": "approved", "youtube": "scheduled"}
assert st["not_approved"] == {"instagram": "ready", "youtube": "ready"}
assert yt_metas[0]["status"]["privacyStatus"] == "public" and "publishAt" not in yt_metas[0]["status"]
assert yt_metas[1]["status"]["privacyStatus"] == "private" and yt_metas[1]["status"]["publishAt"].endswith("+09:00")
assert sum(1 for c in calls if c[0] == "POST" and c[1].endswith("/media_publish")) == 1
print("모든 시험 통과 ✓", "(업로드 바이트", [c[2] for c in calls if c[0] in ("PUT",) or (c[0]=="POST" and "rupload" in c[1])], ")")
shutil.rmtree(tmp)
