"""reels-factory shared helpers."""
import json, os, subprocess, re

VIDEO_EXT = (".mov", ".mp4", ".m4v")
KIT = os.path.expanduser("~/.claude/skills/reels-kit/assets")
FONT_DIR = os.path.join(KIT, "fonts")
SFX_DIR = os.path.join(KIT, "sfx")
EMOJI_FONT = "/System/Library/Fonts/Apple Color Emoji.ttc"


def probe(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
                                   "-show_streams", path])
    j = json.loads(out)
    fmt = j.get("format", {}); tags = fmt.get("tags", {})
    v = next((s for s in j["streams"] if s.get("codec_type") == "video"), {})
    a = next((s for s in j["streams"] if s.get("codec_type") == "audio"), None)
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd: rot = int(sd["rotation"])
    if abs(rot) in (90, 270): w, h = h, w
    num, den = (v.get("r_frame_rate", "30/1").split("/") + ["1"])[:2]
    gps = tags.get("com.apple.quicktime.location.ISO6709") or tags.get("location")
    lat = lon = None
    if gps:
        m = re.match(r"([+-]\d+\.\d+)([+-]\d+\.\d+)", gps)
        if m: lat, lon = float(m.group(1)), float(m.group(2))
    return {
        "duration": float(fmt.get("duration", 0)),
        "width": w, "height": h,
        "fps": round(float(num) / float(den or 1), 2),
        "codec": v.get("codec_name"),
        "hdr": v.get("color_transfer") in ("arib-std-b67", "smpte2084"),
        "has_audio": a is not None,
        "created": tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time"),
        "lat": lat, "lon": lon,
    }


def load_json(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f: return json.load(f)
    return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def work_dir(footage_dir):
    d = os.path.join(footage_dir, "릴스작업"); os.makedirs(d, exist_ok=True); return d
