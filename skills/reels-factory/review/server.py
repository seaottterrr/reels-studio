"""Local review page: watch a reel, pause, leave a note; Claude reads the notes. Opens only on this Mac.
python3 server.py [port]   (REVIEW_ROOT = folder of finished videos)"""
import os, sys, json, mimetypes, re
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, unquote
import feedback as fb

HERE = os.path.dirname(os.path.abspath(__file__)); PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 5188
VID, IMG = (".mp4", ".mov"), (".jpg", ".jpeg", ".png")
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}


def files():
    out = []
    for top, label in (("몽타주", "릴스"), ("앱업로드", "올릴 것")):
        base = os.path.join(fb.ROOT, top)
        for d, subs, names in os.walk(base):
            subs[:] = sorted(s for s in subs if not s.startswith(("_", ".")) and not s.endswith("_ws"))
            for n in sorted(names):
                stem, ext = os.path.splitext(n); ext = ext.lower()
                if n.startswith(".") or stem.endswith(("_폰", " 2")) or ext not in VID + IMG: continue
                p = os.path.join(d, n); rel = os.path.relpath(p, fb.ROOT)
                sub = os.path.relpath(d, base)
                out.append({"file": rel, "name": stem, "group": label if sub == "." else sub, "kind": "video" if ext in VID else "photo",
                            "v": int(os.path.getmtime(p))})
    return out


class App(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass

    def ok_host(self):
        o = self.headers.get("Origin")
        if self.headers.get("Host") in HOSTS and (not o or urlparse(o).netloc in HOSTS): return True
        self.reply({"error": "forbidden"}, 403); return False

    def reply(self, obj, code=200, ctype="application/json; charset=utf-8"):
        b = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if not self.ok_host(): return
        path = unquote(urlparse(self.path).path)
        if path == "/": return self.reply(open(f"{HERE}/index.html", "rb").read(), ctype="text/html; charset=utf-8")
        if path == "/api/state": return self.reply({"files": files(), "notes": fb.load()})
        if path.startswith("/media/"): return self.media(path[7:])
        self.reply({"error": "not found"}, 404)

    def media(self, rel):
        p = os.path.realpath(os.path.join(fb.ROOT, rel))
        if not p.startswith(fb.ROOT + os.sep) or not p.lower().endswith(VID + IMG) or not os.path.isfile(p): return self.reply({"error": "not found"}, 404)
        size = os.path.getsize(p); a, b, code = 0, size - 1, 200
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and (m[1] or m[2]):
            a, b = (int(m[1]), min(int(m[2] or size - 1), size - 1)) if m[1] else (max(0, size - int(m[2])), size - 1); code = 206
            if a > b:
                self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.send_header("Content-Length", "0"); self.end_headers(); return
        self.send_response(code); self.send_header("Content-Type", mimetypes.guess_type(p)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", str(b - a + 1))
        if code == 206: self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.end_headers()
        try:
            with open(p, "rb") as f:
                f.seek(a); left = b - a + 1
                while left > 0:
                    c = f.read(min(1 << 18, left))
                    if not c: break
                    self.wfile.write(c); left -= len(c)
        except (BrokenPipeError, ConnectionResetError): self.close_connection = True

    def do_POST(self):
        if not self.ok_host(): return
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20000 or "application/json" not in self.headers.get("Content-Type", ""): self.close_connection = True; return self.reply({"error": "bad request"}, 400)
        try:
            d = json.loads(self.rfile.read(n)); act = urlparse(self.path).path
            if act == "/api/add":
                text = str(d["text"]).strip()[:2000]
                if not text or d["file"] not in {f["file"] for f in files()}: raise ValueError
                num = lambda k, hi: None if d.get(k) is None else min(max(float(d[k]), 0), hi)
                return self.reply(fb.add(d["file"], num("t", 86400), text, num("x", 1), num("y", 1)))
            if act == "/api/edit":
                text = str(d["text"]).strip()[:2000]
                if not text: raise ValueError
                r = fb.change(d["id"], text=text, status="open", reply="", done_at="")
            elif act == "/api/reopen": r = fb.change(d["id"], status="open", done_at="")
            elif act == "/api/delete": r = fb.remove(d["id"])
            else: return self.reply({"error": "not found"}, 404)
            return self.reply({"ok": True}) if r else self.reply({"error": "not found"}, 404)
        except (KeyError, ValueError, TypeError): self.reply({"error": "bad request"}, 400)


if __name__ == "__main__":
    print(f"릴스 리뷰: http://localhost:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), App).serve_forever()
