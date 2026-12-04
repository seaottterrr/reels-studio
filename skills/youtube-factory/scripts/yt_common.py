"""youtube-factory 공용: reels-factory 의 common 을 그대로 쓴다."""
import os, sys
RF = os.path.expanduser("~/.claude/skills/reels-factory/scripts")
sys.path.insert(0, RF)
from common import probe, load_json, save_json, work_dir, VIDEO_EXT, FONT_DIR  # noqa


def fmt_ts(t, srt=False):
    h, r = divmod(max(0.0, t), 3600); m, s = divmod(r, 60)
    if srt: return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s % 1) * 1000)) % 1000:03d}"
    return f"{int(h)}:{int(m):02d}:{int(s):02d}" if h else f"{int(m)}:{int(s):02d}"
