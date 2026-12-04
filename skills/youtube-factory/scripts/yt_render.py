"""yt_plan.json -> 유튜브 본편(1920x1080) + 자막 .srt + 쇼츠(1080x1920) + 업로드 정보.
사용: python3 yt_render.py <yt_plan.json> [출력폴더] [--no-main] [--no-shorts]
출력폴더 기본: <영상폴더>/완성/<이름>/
"""
import os, sys, json, subprocess, shutil, hashlib
from concurrent.futures import ThreadPoolExecutor
from yt_common import load_json, save_json, fmt_ts, work_dir, RF
import grade

FPS = 30
VENC = ["-c:v", "h264_videotoolbox", "-b:v", "9M", "-maxrate", "12M", "-bufsize", "18M", "-profile:v", "high", "-pix_fmt", "yuv420p"]


def has_videotoolbox():
    r = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    return "h264_videotoolbox" in r


def seg_cmd(src, ss, to, kind, out, vertical_src, venc, gf=""):
    L = to - ss
    pre = (gf + ",") if gf else ""
    if vertical_src:     # 세로 영상: 흐린 배경 위 가운데
        vf = (pre + "split[va][vb];[va]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=28:2,eq=brightness=-0.12[bg];"
              "[vb]scale=-2:1080[fg];[bg][fg]overlay=(W-w)/2:0")
    else:
        vf = pre + "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080"
    vf += f",fps={FPS},setsar=1,format=yuv420p"
    vol = 1.0 if kind == "talk" else 0.35
    af = (f"aresample=48000,aformat=channel_layouts=stereo,highpass=f=70,volume={vol},"
          f"afade=t=in:d=0.03,afade=t=out:st={max(0, L-0.05):.3f}:d=0.05")
    return ["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.3f}", "-t", f"{L:.3f}", "-i", src,
            "-f", "lavfi", "-t", f"{L:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
            "-filter_complex", f"[0:v]{vf}[v];" + f"[0:a]{af}[a]",
            "-map", "[v]", "-map", "[a]", "-t", f"{L:.3f}", *venc, "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", out], ["-map", "[v]", "-map", "1:a"]


def render_main(P, lib, outdir, tmp):
    venc = VENC if has_videotoolbox() else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    segs = P["segments"]; jobs = []
    G = P.get("grade") or {}; look = G.get("look", "travel"); gcache = {}
    if look != "none":
        ref_color = load_json(G["ref"], {}).get("measured", {}).get("color") if G.get("ref") else None
        tgt = grade.target_from(look, ref_color)
        for s in segs:                              # 클립당 한 번만 잰다 (말하는 클립은 구간이 여러 개)
            if s["clip"] not in gcache:
                c = lib["clips"][s["clip"]]; src = os.path.join(P["footage"], c["file"])
                gcache[s["clip"]] = grade.grade_filter(grade.clip_stats(src, max(0.0, c["duration"] * 0.3), c["duration"] * 0.4), tgt, G.get("strength", 0.8))
        print(f"[색 보정] 룩 {look}, 클립 {len(gcache)}개", flush=True)
    for i, s in enumerate(segs):
        c = lib["clips"][s["clip"]]
        key = hashlib.md5(f'{s["clip"]}|{s["ss"]}|{s["to"]}|{s["kind"]}'.encode()).hexdigest()[:10]
        s["_f"] = f"s{i:05d}_{key}.mp4"                     # 계획이 바뀌면 이름도 바뀌어서 옛 조각을 안 쓴다
        src = os.path.join(P["footage"], c["file"]); out = os.path.join(tmp, s["_f"])
        if os.path.exists(out) and os.path.getsize(out) > 1000: continue
        cmd, noaudio_map = seg_cmd(src, s["ss"], s["to"], s["kind"], out, c["height"] > c["width"], venc, gcache.get(s["clip"], ""))
        if not c.get("has_audio"):        # 소리 없는 클립: 무음 트랙
            fc = cmd[cmd.index("-filter_complex") + 1].split(";[0:a]")[0]
            cmd[cmd.index("-filter_complex") + 1] = fc
            k = cmd.index("-map"); cmd[k:k + 4] = noaudio_map
        jobs.append((i, cmd))

    def run(job):
        i, cmd = job
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode: raise RuntimeError(f"구간 {i} 실패: {r.stderr[-400:]}")
        return i
    done = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        for _ in ex.map(run, jobs):
            done += 1
            if done % 25 == 0 or done == len(jobs): print(f"[본편] 구간 {done}/{len(jobs)}", flush=True)
    lst = os.path.join(tmp, "list.txt")
    with open(lst, "w") as f:
        for s in segs: f.write(f"file '{s['_f']}'\n")
    raw = os.path.join(tmp, "joined.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", raw], check=True)
    out = os.path.join(outdir, f"{P['name']}_본편.mp4")
    # 전체 소리 크기 맞추기 (유튜브 기준 -14 LUFS 근처)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-c:v", "copy", "-af", "loudnorm=I=-15:TP=-1.5:LRA=11",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", out], check=True)
    return out


def write_srt(P, path):
    items = []
    for s in P["segments"]:
        for sb in s.get("subs", []):
            a = s["t"] + max(0.0, sb["s"] - s["ss"]); b = s["t"] + min(s["to"] - s["ss"], sb["e"] - s["ss"] + 0.25)
            if sb["text"].strip(): items.append([a, b, sb["text"].strip()])
    for x, y in zip(items, items[1:]): x[1] = min(x[1], y[0] - 0.02)     # 다음 자막과 겹치지 않게
    n, lines = 0, []
    for a, b, txt in items:
        if b - a < 0.3: continue
        n += 1; lines += [str(n), f"{fmt_ts(a, True)} --> {fmt_ts(b, True)}", txt, ""]
    open(path, "w", encoding="utf-8").write("\n".join(lines)); return n


LOOKS = load_json(os.path.join(RF, "..", "styles", "looks.json"), {})


def render_shorts(P, outdir, look="헤드라인", label="쇼츠"):
    """쇼츠·말하는 릴스: 단어별 자막 + 룩의 제목 카드·효과음·색 보정"""
    LK = LOOKS.get(look) or LOOKS.get("헤드라인", {})
    cap = dict(LK.get("caption") or {})
    if cap.get("mix"): cap = {"style": "round", "font": "round", "color": "#FFFFFF", "stroke": 6, "stroke_color": "#FF5FA2", "effect": "pop", "y": 1300}
    cap.setdefault("hl", "#FFE033")
    chunk = cap.pop("chunk", None)
    lib = load_json(os.path.join(work_dir(P["footage"]), "library.json"), {"clips": {}})
    brolls = [k for k, c in lib["clips"].items() if not c.get("talk") and c.get("good")] if LK.get("split") else []
    outs = []
    for k, sh in enumerate(P.get("shorts", [])):
        name = f"{P['name']}_{label}{k+1}" if len(P.get("shorts", [])) > 1 or label == "쇼츠" else f"{P['name']}_{label}"
        idx = range(sh["from"], sh["to"]) if "from" in sh else sh["pick"]
        cuts, main, t = [], [], 0.0
        for i in idx:
            s = P["segments"][i]; L = round(s["to"] - s["ss"], 2)
            cut = {"clip": s["clip"], "ss": s["ss"], "dur": L, "zoom": 0.04 if s["kind"] == "talk" else None}
            if brolls and s["kind"] == "talk":                # 위 화면: 풍경 클립을 돌려 가며
                b = brolls[len(cuts) % len(brolls)]; cut["top"] = {"clip": b, "ss": lib["clips"][b]["good"][0][0]}
            cuts.append(cut)
            subs = s.get("subs", [])
            if chunk:                                         # 2~3단어씩 다시 끊기
                re_ = []
                for sb in subs:
                    cur = []
                    for w in sb.get("words", []):
                        if cur and len("".join(x["w"] for x in cur + [w])) > chunk:
                            re_.append({"s": cur[0]["s"], "e": cur[-1]["e"], "text": " ".join(x["w"] for x in cur), "words": cur}); cur = []
                        cur.append(w)
                    if cur: re_.append({"s": cur[0]["s"], "e": cur[-1]["e"], "text": " ".join(x["w"] for x in cur), "words": cur})
                subs = re_
            for sb in subs:
                a = t + max(0.0, sb["s"] - s["ss"]); b = t + min(L, sb["e"] - s["ss"] + 0.2)
                if b - a < 0.25: continue
                e = {"start": round(a, 2), "end": round(b, 2), **{kk: v for kk, v in cap.items() if kk not in ("mix", "effects")}}
                if sb.get("words"):
                    e["words"] = [{"w": w["w"], "s": round(t + max(0.0, w["s"] - s["ss"]), 2)} for w in sb["words"]]
                    e["mode"] = "highlight"
                else:
                    e["lines"] = [[sb["text"], 0]]
                main.append(e)
            t += L
        for x, y in zip(main, main[1:]): x["end"] = min(x["end"], y["start"])    # 자막끼리 겹치지 않게
        T = LK.get("title") or {"style": "bold", "font": "bold", "size": 80, "color": "#111111", "box": "#FFFFFF", "effect": "stamp", "y": 420}
        titles = [{"text": sh["title"].rstrip("…"), "start": 0.0, "end": round(min(t, 3.0 if sh["kind"] != "broll" else t), 2), **T}]
        sfx = [{"at": 0.05, "name": (LK.get("sfx") or {}).get("title") or "pop", "vol": 0.4}]
        rp = {"name": name, "footage": P["footage"], "output": os.path.join(outdir, name + ".mp4"), "cuts": cuts, "main": main,
              "titles": titles, "stickers": [], "date_badge": {"enabled": sh["kind"] == "broll"}, "look": look,
              "audio": {"ambient": 1.0 if sh["kind"] != "broll" else 0.35, "music": None, "sfx": sfx},
              "grade": {"look": {"잔잔": "film", "시네마": "film", "다이어리": "warm"}.get(look, "vivid"), "strength": 0.8}}
        pp = os.path.join(work_dir(P["footage"]), name + ".plan.json"); save_json(pp, rp)
        r = subprocess.run([sys.executable, os.path.join(RF, "render.py"), pp], capture_output=True, text=True)
        if r.returncode: print(f"[{name}] 실패: {r.stderr[-400:]}"); continue
        for ln in r.stdout.splitlines():
            if ln.startswith("[안전") or ln.startswith("    "): print(ln)
        print(f"[{name}] {t:.0f}초 · {sh['title']}", flush=True); outs.append(rp["output"])
    return outs


def main():
    P = load_json(os.path.abspath(sys.argv[1]), None)
    args = [a for a in sys.argv[2:] if not a.startswith("--") and (sys.argv[sys.argv.index(a) - 1] != "--look")]
    outdir = args[0] if args else os.path.join(P["footage"], "완성", P["name"]); os.makedirs(outdir, exist_ok=True)
    lib = load_json(os.path.join(work_dir(P["footage"]), "library.json"), None)
    tmp = os.path.join(work_dir(P["footage"]), P["name"] + "_segs"); os.makedirs(tmp, exist_ok=True)
    if "--no-main" not in sys.argv:
        m = render_main(P, lib, outdir, tmp); print("[본편]", m, flush=True)
        shutil.rmtree(tmp, ignore_errors=True)
    n = write_srt(P, os.path.join(outdir, f"{P['name']}_자막.srt")); print(f"[자막] {n}줄")
    look = sys.argv[sys.argv.index("--look") + 1] if "--look" in sys.argv else "헤드라인"
    if "--no-shorts" not in sys.argv: render_shorts(P, outdir, look, "릴스" if "--reel" in sys.argv else "쇼츠")
    I = P["info"]
    txt = ["[제목 후보]"] + [f"- {x}" for x in I["titles"]] + ["", "[설명란] (그대로 붙여넣기: 챕터가 자동으로 생깁니다)", I["description"], "",
           "[태그]", ", ".join(I["tags"]), "", "[쇼츠 제목]"] + [f"- 쇼츠{k+1}: {s['title']}" for k, s in enumerate(P.get("shorts", []))] + \
          ["", "[자막] 유튜브 스튜디오 > 자막 > 파일 업로드 > '타이밍 포함' 으로 _자막.srt 를 올리세요."]
    open(os.path.join(outdir, f"{P['name']}_업로드정보.txt"), "w", encoding="utf-8").write("\n".join(txt) + "\n")
    print("[완성]", outdir)


if __name__ == "__main__":
    main()
