"""Local review page: watch a reel, pause, leave a note; Claude reads the notes. Opens only on this Mac.
python3 server.py [port]   (REVIEW_ROOT = folder of finished videos)"""
import os, sys, io, json, base64, mimetypes, re, subprocess, threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import feedback as fb, apply as ap, look, refs, subs, suggest, post, style, fonts

HERE = os.path.dirname(os.path.abspath(__file__)); PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 5188
VID, IMG = (".mp4", ".mov"), (".jpg", ".jpeg", ".png")
OPENED = os.path.join(fb.ROOT, "피드백", "열어본파일.json"); dialog = threading.Lock()
TOPS = (("", "내 영상"),) if os.environ.get("REVIEW_SIMPLE") else (("몽타주", "릴스"), ("앱업로드", "올릴 것"))      # REVIEW_SIMPLE: every video anywhere in the folder
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}


def files():
    out = []
    for top, label in TOPS:
        base = os.path.join(fb.ROOT, top)
        for d, subs, names in os.walk(base):
            subs[:] = sorted(s for s in subs if not s.startswith(("_", ".")) and not s.endswith("_ws") and s != "피드백")
            for n in sorted(names):
                stem, ext = os.path.splitext(n); ext = ext.lower()
                if n.startswith(".") or stem.endswith(("_폰", " 2")) or ext not in VID + IMG: continue
                p = os.path.join(d, n); rel = os.path.relpath(p, fb.ROOT)
                sub = os.path.relpath(d, base)
                out.append({"file": rel, "name": stem, "group": label if sub == "." else sub, "kind": "video" if ext in VID else "photo",
                            "v": int(os.path.getmtime(p))})
    have = {f["file"] for f in out}
    for p in ap.jload(OPENED, []):      # picked in the file window; nothing else outside the folder is ever served
        if p not in have and os.path.isfile(src := os.path.join(fb.ROOT, p)):
            stem, ext = os.path.splitext(os.path.basename(p))
            out.append({"file": p, "name": stem, "group": "파일창에서 연 것", "kind": "video" if ext.lower() in VID else "photo", "v": int(os.path.getmtime(src))})
    sts = look.states(); tips = ap.jload(suggest.IDEAS, {}); caps = ap.jload(post.STORE, {})
    for f in out: st = look.current(f["file"], sts.get(f["file"])) if f["file"] in sts else None; f["color"] = st["color"] if st else look.ZERO; f["raw"] = bool(st); f["subs"] = st.get("subs", []) if st else []; f["ideas"] = tips.get(f["file"])
    made = ap.jload(style.STORE, {})
    for f in out: f["edit"] = made.get(f["file"])
    for f in out: f["post"] = post.get(f["file"], caps)
    for f in out: b = ap.build_of(f["file"]); f["full"] = bool(b); P = ap.jload(ap.params_of(b), {}) if b else {}; f["text"] = P.get("text"); f["fonts"] = P.get("fonts") or {}; v = ap.versions(f["file"]); f["undo"] = len(v); f["old"] = v[-1] if v else ""
    return out


def choose():
    """The Mac's own file window. Returns the picked file's key, or None when cancelled."""
    if not dialog.acquire(blocking=False): return None
    try:
        start = os.path.dirname(fb.ROOT)
        r = subprocess.run(["osascript", "-e", "on run a", "-e", "activate", "-e",
            'return POSIX path of (choose file with prompt "볼 릴스나 사진을 고르세요" of type {"public.movie", "public.image"} default location (POSIX file (item 1 of a)))', "-e", "end run", start],
            capture_output=True, text=True, timeout=600)
        p = r.stdout.rstrip("\n")
        if r.returncode or not p:
            if "-128" in r.stderr: return None
            raise RuntimeError(r.stderr)
        p = os.path.realpath(p)
        if not p.lower().endswith(VID + IMG): raise ValueError("type")
        key = os.path.relpath(p, fb.ROOT) if p.startswith(fb.ROOT + os.sep) else p
        if key not in {f["file"] for f in files()}: ap.jsave(OPENED, ([x for x in ap.jload(OPENED, []) if x != key] + [key])[-30:])
        return key
    finally: dialog.release()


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
        u = urlparse(self.path); path = u.path
        if path == "/": return self.reply(open(f"{HERE}/index.html", "rb").read(), ctype="text/html; charset=utf-8")
        if path == "/api/state": return self.reply({"files": files(), "notes": fb.load(), "job": ap.status(), "fonts": fonts.listing()})
        if path == "/media": q = parse_qs(u.query); return self.media(q.get("f", [""])[0], "raw" in q, "old" in q)
        self.reply({"error": "not found"}, 404)

    def media(self, rel, raw=False, old=False):
        p = os.path.realpath(os.path.join(fb.ROOT, rel))
        if not (p.startswith(fb.ROOT + os.sep) or rel in ap.jload(OPENED, [])) or not p.lower().endswith(VID + IMG) or not os.path.isfile(p): return self.reply({"error": "not found"}, 404)
        if raw and look.current(rel): p = look.raw(rel)      # same picture without the colour, for the preview
        if old:      # the version before the last change, for comparing
            v = ap.versions(rel); p = os.path.join(ap.slot(rel), v[-1], os.path.basename(rel)) if v else ""
            if not os.path.isfile(p): return self.reply({"error": "not found"}, 404)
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
        if n > 400000 or "application/json" not in self.headers.get("Content-Type", ""): self.close_connection = True; return self.reply({"error": "bad request"}, 400)
        try:
            d = json.loads(self.rfile.read(n)); act = urlparse(self.path).path
            num = lambda k, hi: None if d.get(k) is None else min(max(float(d[k]), 0), hi)
            if act == "/api/add":
                text = str(d["text"]).strip()[:2000]
                if not text or d["file"] not in {f["file"] for f in files()}: raise ValueError
                return self.reply(fb.add(d["file"], num("t", 86400), text, num("x", 1), num("y", 1)))
            if act == "/api/ref":
                if d["file"] != refs.NEW and d["file"] not in {f["file"] for f in files()}: raise ValueError
                url, code = refs.tidy(str(d["url"])[:2000]); want = str(d.get("text", "")).strip()[:2000]
                return self.reply(fb.add(d["file"], None, want or "이 느낌으로", ref=url, recipe=refs.recipe(code)))
            if act == "/api/open":
                try: return self.reply({"file": choose()})
                except (RuntimeError, ValueError, OSError, subprocess.SubprocessError): return self.reply({"error": "open"}, 500)
            if act == "/api/stop": ap.stop(); return self.reply({"ok": True})
            if act == "/api/color":
                if d["file"] not in {f["file"] for f in files()}: raise ValueError
                return self.reply({"ok": ap.recolor(d["file"], look.clean(d["color"]))})
            if act == "/api/subpic":      # the caption exactly as it will be drawn
                im = subs.draw(subs.clean(d)); b = io.BytesIO(); im.save(b, "PNG"); return self.reply({"w": im.width, "h": im.height, "png": base64.b64encode(b.getvalue()).decode()})
            if act in ("/api/subs", "/api/text", "/api/suggest"):
                if d["file"] not in {f["file"] for f in files()}: raise ValueError
                ok = ap.resub(d["file"], [subs.clean(x) for x in d["subs"][:30]]) if act == "/api/subs" else ap.retext(d["file"], dict(d["text"]), dict(d.get("fonts") or {})) if act == "/api/text" else suggest.start(d["file"], str(d.get("want", ""))[:300])
                return self.reply({"ok": ok})
            if act in ("/api/post", "/api/write", "/api/export"):
                if d["file"] not in {f["file"] for f in files()}: raise ValueError
                if act == "/api/write": return self.reply({"ok": post.start(d["file"], str(d.get("want", ""))[:600])})
                try:
                    if act == "/api/post": post.put(d["file"], str(d["text"])); return self.reply({"ok": True})
                    return self.reply(post.export(d["file"]) or {"busy": True})
                except OSError as e: return self.reply({"error": str(e)[:200]}, 500)
            if act in ("/api/listen", "/api/style", "/api/stylepic"):
                if d["file"] not in {f["file"] for f in files() if f["kind"] == "video"}: raise ValueError
                if act == "/api/listen": return self.reply({"ok": style.listen(d["file"])})
                o = style.clean(d)
                if act == "/api/style": return self.reply({"ok": style.start(d["file"], o)})
                try: jpg, on = style.preview(d["file"], o, num("t", 86400) or 0, 1080 if d.get("big") else 240); return self.reply({"jpg": base64.b64encode(jpg).decode(), "on": on})
                except (RuntimeError, OSError, subprocess.SubprocessError) as e: return self.reply({"error": str(e)[-200:]}, 500)
            if act in ("/api/apply", "/api/undo"):
                if d["file"] not in {f["file"] for f in files()}: raise ValueError
                return self.reply({"ok": (ap.start if act == "/api/apply" else ap.undo)(d["file"])})
            if act == "/api/edit":
                text = str(d["text"]).strip()[:2000]
                if not text: raise ValueError
                r = fb.change(d["id"], text=text, t=num("t", 86400), x=num("x", 1), y=num("y", 1), status="open", reply="", done_at="")
            elif act == "/api/reopen": r = fb.change(d["id"], status="open", done_at="")
            elif act == "/api/delete": r = fb.remove(d["id"])
            else: return self.reply({"error": "not found"}, 404)
            return self.reply({"ok": True}) if r else self.reply({"error": "not found"}, 404)
        except (KeyError, ValueError, TypeError, AttributeError): self.reply({"error": "bad request"}, 400)


if __name__ == "__main__":
    print(f"릴스 리뷰: http://localhost:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), App).serve_forever()
