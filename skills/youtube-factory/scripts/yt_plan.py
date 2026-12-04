"""긴 유튜브 영상 + 쇼츠 자동 계획.  사용: python3 yt_plan.py <영상폴더> <이름> <yt_plan.json>
(index.py, yt_transcribe.py 를 먼저 돌린다)

- 말하는 클립: 말한 부분만 남기고(쉬는 구간 컷), 같은 말을 다시 한 앞 테이크는 뺀다.
- 풍경 클립: 가장 좋은 구간 3초 안팎(긴 클립은 2컷).
- 순서: 촬영 시각순. 챕터: 날짜가 바뀌거나 40분 넘게 비면 새 챕터 (최소 3개).
- 쇼츠: 말이 빽빽하고 소리가 살아 있는 25~55초 구간 3개 (모자라면 풍경 하이라이트).
Claude 모드에서는 이 초안을 Claude가 고친다(챕터 제목, 쇼츠 선택·제목, 자막 오타, 제목·설명).
"""
import os, sys, difflib, datetime
import numpy as np
from yt_common import load_json, save_json, work_dir, fmt_ts

PAD_IN, PAD_OUT, JOIN_GAP = 0.12, 0.22, 0.7
WEEK = "월화수목금토일"


def _txt(ws): return "".join(w["w"] for w in ws).replace(" ", "")


def sentences(tr):
    """문장 단위로 쪼갠 단어 묶음 (환청 문장은 버림)"""
    out = []
    for s in tr["segments"]:
        if s["nsp"] >= 0.6 or s["lp"] <= -1.0 or len(s["text"]) < 2: continue
        cur = []
        for w in s["words"]:
            cur.append(w)
            if w["w"][-1:] in ".?!": out.append(cur); cur = []
        if cur: out.append(cur)
    return out


def drop_retakes(sents):
    """다시 말한 문장: 앞 문장의 겹치는 꼬리(또는 문장 전체)를 버린다."""
    keep = []
    for ws in sents:
        b = _txt(ws)
        if keep and ws[0]["s"] - keep[-1][-1]["e"] < 8 and len(b) >= 4:
            prev = keep[-1]
            best = None                                      # 앞 문장 꼬리 중 새 문장 앞부분과 가장 닮은 곳
            for k in range(len(prev)):
                tail = _txt(prev[k:])
                if len(tail) < 4 or len(tail) > len(b) * 1.2: continue
                r = difflib.SequenceMatcher(None, tail, b[:len(tail) + 3]).ratio()
                if r > 0.72 and (best is None or r > best[0]): best = (r, k)
            if best: del prev[best[1]:]
            if not prev: keep.pop()
        keep.append(ws)
    return [w for ws in keep for w in ws]


def spans_from(words, dur):
    """단어 시각으로 말한 구간 묶기 -> [(ss, to, [words])]"""
    out = []
    for w in words:
        if out and w["s"] - out[-1][2][-1]["e"] <= JOIN_GAP: out[-1][2].append(w)
        else: out.append([None, None, [w]])
    res = []
    for _, _, ws in out:
        ss, to = max(0.0, ws[0]["s"] - PAD_IN), min(dur, ws[-1]["e"] + PAD_OUT)
        if to - ss < 0.5: continue
        if res and ss - res[-1][1] < 0.35: res[-1] = (res[-1][0], to, res[-1][2] + ws)
        else: res.append((ss, to, ws))
    return res


def sub_chunks(words, maxc=18, maxd=3.0):
    """단어 -> 자막 덩어리 [{s,e,text}] (원본 클립 초)"""
    out, cur = [], []
    for w in words:
        if cur and (len("".join(x["w"] for x in cur) + w["w"]) > maxc or w["e"] - cur[0]["s"] > maxd or w["s"] - cur[-1]["e"] > 0.45):
            out.append(cur); cur = []
        cur.append(w)
        if w["w"][-1:] in ".?!": out.append(cur); cur = []
    if cur: out.append(cur)
    merged = []
    for c in out:
        if merged and len("".join(x["w"] for x in c)) <= 3 and c[0]["s"] - merged[-1][-1]["e"] < 0.4 and \
                len("".join(x["w"] for x in merged[-1] + c)) <= maxc + 6:
            merged[-1] = merged[-1] + c
        else: merged.append(c)
    out = merged
    return [{"s": c[0]["s"], "e": c[-1]["e"], "text": " ".join(x["w"] for x in c).strip(" ,."),
             "words": [{"w": x["w"].strip(" ,."), "s": x["s"], "e": x["e"]} for x in c if x["w"].strip(" ,.")]} for c in out]


def when(c):
    """촬영 시각: 정렬용(UTC 기준 초)과 표시용(현지 시각) 둘 다"""
    cr = c.get("created")
    if not cr: return None, None
    try:
        dt = datetime.datetime.fromisoformat(cr.replace("Z", "+00:00"))
    except ValueError:
        dt = datetime.datetime.fromisoformat(cr[:19])
    return (dt.timestamp() if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc).timestamp()), dt


def part_of_day(h):
    return "새벽" if h < 6 else "아침" if h < 11 else "낮" if h < 17 else "저녁" if h < 20 else "밤"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    folder, name, out = os.path.abspath(args[0]), args[1], args[2]
    reel_mode = "--reel" in sys.argv          # 릴스 한 편: 말 + 풍경을 촬영 순서대로 (3분 이내)
    wd = work_dir(folder); lib = load_json(os.path.join(wd, "library.json"), None)
    if not lib: sys.exit("library.json 없음")
    C = lib["clips"]
    order = sorted(C, key=lambda k: (when(C[k])[0] or 0, k))

    segments = []
    for k in order:
        c = C[k]
        if c.get("talk"):
            tr = load_json(os.path.join(wd, "transcripts", k + ".json"), {"segments": []})
            for ss, to, ws in spans_from(drop_retakes(sentences(tr)), c["duration"]):
                segments.append({"clip": k, "ss": round(ss, 2), "to": round(to, 2), "kind": "talk",
                                 "subs": sub_chunks(ws), "text": " ".join(w["w"] for w in ws)})
        else:
            wins = sorted(c.get("good") or [[0.3, max(0.8, c["duration"] - 0.3)]], key=lambda w: -(w[1] - w[0]))
            n = 2 if c["duration"] > 20 and len(wins) > 1 else 1
            for a, b in sorted(wins[:n]):
                L = min(3.5, b - a)
                if L < 1.0: continue
                st = a + (b - a - L) * 0.4
                segments.append({"clip": k, "ss": round(st, 2), "to": round(st + L, 2), "kind": "broll"})
    if not segments: sys.exit("쓸 장면이 없음")

    # 출력 시각 + 챕터
    t, chapters, prev_dt = 0.0, [], None
    for s in segments:
        s["t"] = round(t, 2); t += s["to"] - s["ss"]
        dt = when(C[s["clip"]])[1]
        if dt and (prev_dt is None or dt.date() != prev_dt.date() or abs((dt - prev_dt).total_seconds()) > 2400):
            chapters.append({"t": s["t"], "title": f"{dt.month}월 {dt.day}일 ({WEEK[dt.weekday()]}) {part_of_day(dt.hour)}"})
        prev_dt = dt or prev_dt
    TOTAL = t
    if not chapters or chapters[0]["t"] > 0: chapters.insert(0, {"t": 0.0, "title": "시작"})
    chapters = [c for i, c in enumerate(chapters) if i == 0 or c["t"] - chapters[i - 1]["t"] >= 10]
    while len(chapters) < 3 and TOTAL > 60:                     # 유튜브 챕터는 3개 이상 필요
        gaps = [(b["t"] if j + 1 < len(chapters) else TOTAL) - a["t"] for j, (a, b) in enumerate(zip(chapters, chapters[1:] + [chapters[-1]]))]
        j = int(np.argmax(gaps)); mid = chapters[j]["t"] + gaps[j] / 2
        s = min(segments, key=lambda x: abs(x["t"] - mid))
        chapters.insert(j + 1, {"t": s["t"], "title": chapters[j]["title"] + " 2"}); chapters.sort(key=lambda c: c["t"])
    chapters[0]["t"] = 0.0
    for ch in chapters:                                          # 말이 있으면 첫 문장 일부를 제목에 붙임
        first = next((s for s in segments if s["t"] >= ch["t"] and s["kind"] == "talk"), None)
        if first and first["t"] - ch["t"] < 60: ch["hint"] = first["text"][:30]

    # 쇼츠 후보: 같은 클립 안 연속된 말 구간 25~55초
    shorts, used = [], set()
    talks = [i for i, s in enumerate(segments) if s["kind"] == "talk"]
    cands = []
    for i in talks:
        L, j, words, chars = 0.0, i, 0, 0
        while j < len(segments) and segments[j]["clip"] == segments[i]["clip"] and segments[j]["kind"] == "talk" and L < 55:
            L += segments[j]["to"] - segments[j]["ss"]; chars += len(segments[j]["text"]); j += 1
            if L >= 25: cands.append((chars / L, i, j, L))
    for dens, i, j, L in sorted(cands, reverse=True):
        if any(x in used for x in range(i, j)) or len(shorts) >= 3: continue
        if any(abs(segments[i]["t"] - segments[sh["from"]]["t"]) < 120 for sh in shorts): continue
        used.update(range(i, j))
        shorts.append({"from": i, "to": j, "title": segments[i]["text"][:16].strip() + "…", "kind": "talk"})
    if len(shorts) < 3:
        br = [i for i, s in enumerate(segments) if s["kind"] == "broll"]
        if len(br) >= 6:
            pick = sorted(br, key=lambda i: -max((w[1] - w[0]) for w in (C[segments[i]["clip"]].get("good") or [[0, 1]])))[:10]
            shorts.append({"pick": sorted(pick), "title": "풍경 하이라이트", "kind": "broll"})

    if reel_mode:
        # 3분(180초) 안이면 전체를 한 편으로, 넘으면 말이 가장 빽빽한 60~90초 + 그 앞뒤 풍경
        if TOTAL <= 180:
            shorts = [{"from": 0, "to": len(segments), "title": next((s["text"][:16] for s in segments if s["kind"] == "talk"), "오늘의 기록"), "kind": "mix"}]
        else:
            best, bi = -1, (0, len(segments))
            for i in range(len(segments)):
                L, ch, j = 0.0, 0, i
                while j < len(segments) and L < 90:
                    L += segments[j]["to"] - segments[j]["ss"]; ch += len(segments[j].get("text", "")); j += 1
                if L >= 45 and ch / L > best: best, bi = ch / L, (i, j)
            shorts = [{"from": bi[0], "to": bi[1], "title": next((s["text"][:16] for s in segments[bi[0]:bi[1]] if s["kind"] == "talk"), "오늘의 기록"), "kind": "mix"}]
    d0 = next((C[s["clip"]].get("created") for s in segments if C[s["clip"]].get("created")), None)
    day = datetime.date.fromisoformat(d0[:10]) if d0 else datetime.date.today()
    title = f"{day.month}월 {day.day}일 브이로그"
    desc = "\n".join([title, "", "⏱ 챕터"] + [f"{fmt_ts(c['t'])} {c['title']}" for c in chapters])
    plan = {"name": name, "footage": folder, "canvas": "landscape", "total": round(TOTAL, 1), "segments": segments,
            "chapters": chapters, "shorts": shorts,
            "info": {"titles": [title, f"{title} | 일상 기록", f"{day.month}월의 하루 🎥"], "description": desc,
                     "tags": ["브이로그", "vlog", "일상", "일상브이로그"]}}
    save_json(out, plan)
    nt = sum(1 for s in segments if s["kind"] == "talk")
    raw = sum(c["duration"] for c in C.values())
    print(f"[유튜브 계획] 원본 {raw/60:.0f}분 → 본편 {TOTAL/60:.1f}분 (말 {nt}구간, 풍경 {len(segments)-nt}컷), 챕터 {len(chapters)}개, 쇼츠 {len(shorts)}개 -> {out}")


if __name__ == "__main__":
    main()
