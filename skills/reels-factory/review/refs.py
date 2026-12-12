"""Reference video links: tidy the pasted text and find a saved recipe (refs/<name>/ref.json) made from the same post. Never downloads anything."""
import os, re, json, glob
from urllib.parse import urlparse, parse_qs

BOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "refs")
NEW = "새 릴스"      # file name used for notes that ask for a new reel instead of a change


def tidy(text):
    """First link in the pasted text without its tracking tail -> (url, post id or ''). ValueError when there is none."""
    m = re.search(r"https?://[^\s<>\"']+", text) or re.search(r"(?:www\.|instagram\.com|youtu|tiktok\.com|vt\.tiktok)[^\s<>\"']+", text)
    if not m: raise ValueError("link")
    u = urlparse(m[0] if "://" in m[0] else "https://" + m[0]); host = (u.hostname or "").lower()
    if "." not in host or u.username: raise ValueError("link")
    is_ = lambda d: host == d or host.endswith("." + d)
    if is_("instagram.com") and (k := re.search(r"/(p|reels?|tv)/([\w-]+)", u.path)): return f"https://www.instagram.com/{'p' if k[1] == 'p' else 'reel'}/{k[2]}/", k[2]
    if is_("youtube.com") or is_("youtu.be"):
        k = re.search(r"^/(?:shorts/|embed/|live/)?([\w-]{11})$", u.path); v = k[1] if k else parse_qs(u.query).get("v", [""])[0]
        if re.fullmatch(r"[\w-]{11}", v): return (f"https://www.youtube.com/shorts/{v}" if "/shorts/" in u.path else f"https://www.youtube.com/watch?v={v}"), v
    if is_("tiktok.com") and (k := re.search(r"/video/(\d+)", u.path)): return f"https://www.tiktok.com{u.path}", k[1]
    return u._replace(fragment="").geturl(), ""


def recipe(code):
    """Name of the recipe whose source is this post, or ''."""
    if code:
        for p in sorted(glob.glob(BOOK + "/*/ref.json")):
            try: s = json.load(open(p, encoding="utf-8")).get("source", "")
            except (OSError, ValueError, AttributeError): continue
            if re.search(r"(?<![\w-])" + re.escape(code) + r"(?![\w-])", str(s)): return os.path.basename(os.path.dirname(p))
    return ""
