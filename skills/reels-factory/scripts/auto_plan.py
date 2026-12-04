"""Claude 없이 자동으로 plan.json 초안 만들기 (무인 모드용).
사용: python3 auto_plan.py <영상폴더> <이름> <plan.json 저장경로> [ref.json]

library.json(index.py 결과)의 품질 점수와 촬영 시각만으로 컷·자막·스티커·날짜를 정한다.
레퍼런스 ref.json 이 있으면 길이·컷 평균 길이·훅 길이를 그 값에 맞춘다.
Claude 모드에서는 이 초안을 Claude가 보고 고친다.
"""
import os, sys, random, datetime
import numpy as np
from common import load_json, save_json, work_dir

DAY_LINES = [("오늘도 기분 좋은 하루", "시작해볼까?"), ("걷기만 해도", "신나는 하루"), ("이 순간 놓치기 싫어서", "계속 찍게 돼"),
             ("여기 분위기", "무슨 일이야?"), ("하늘이 다 했다", "진짜로"), ("구석구석 다 예뻐서", "한참 구경했어"),
             ("시간 가는 줄", "몰랐어 ㅋㅋ"), ("이 풍경", "계속 보고 싶다"), ("소소하지만", "확실한 행복")]
NIGHT_LINES = [("밤이 되니까", "더 반짝반짝"), ("야경 보러 나왔다가", "말을 잃었어"), ("불빛이 너무 예뻐서", "발이 안 떨어져"),
               ("오늘 밤은", "신나게!")]
DAY_NOTES = ["분위기 맛집 ✨", "여기 최고 👍", "기록 완료 📷", "날씨 요정 ☀", "또 오고 싶다 🥹", "행복 충전 💛"]
NIGHT_NOTES = ["야경 맛집 🌙", "반짝반짝 ✨", "밤공기 최고 💜", "텐션 MAX 🔥"]
DAY_EMOJI = ["✨", "☀", "🌴", "💛", "📷", "🫶"]
NIGHT_EMOJI = ["🌙", "✨", "💜", "🎉", "🌃"]
COLORS = ["#FF5FA2", "#2FA8FF", "#14C38E", "#9B5CFF", "#FFB800"]
SPOTS = [(270, 330, -6), (790, 330, 7), (780, 650, 8), (260, 700, -8), (860, 880, 10), (230, 560, -9)]


def clip_windows(c):
    """(score, start, end) 후보 구간. 선명도·밝기·안정성 평균으로 점수."""
    q = np.array(c["q"]) if c.get("q") else None
    out = []
    for a, b in c.get("good") or [[0.3, max(0.3, c["duration"] - 0.3)]]:
        if q is not None and len(q):
            i0, i1 = int(a * 2), max(int(a * 2) + 1, int(b * 2))
            seg = q[i0:i1]
            sharp = float(np.median(seg[:, 0])); br = float(np.mean(seg[:, 2])); mot = float(np.mean(seg[:, 1]))
            s = np.log1p(sharp) * (1.0 if 40 < br < 220 else 0.6) / (1 + mot / 25)
        else:
            s, br = 1.0, 120
        out.append((s, a, b, br))
    return sorted(out, reverse=True)


def main():
    args = sys.argv[1:]; look_name = "다이어리"
    if "--look" in args:
        i = args.index("--look"); look_name = args[i + 1]; del args[i:i + 2]
    folder, name, out = os.path.abspath(args[0]), args[1], args[2]
    ref_path = os.path.abspath(args[3]) if len(args) > 3 and args[3] else None
    ref = load_json(ref_path, {}) if ref_path else {}
    LOOKS = load_json(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "styles", "looks.json"), {})
    LK = LOOKS.get(look_name) or LOOKS.get("다이어리") or {}
    m = ref.get("measured", {})
    D = min(45.0, max(20.0, m.get("duration") or 30.0))
    mean = min(3.0, max(0.6, (m.get("shot_mean") or 1.1) * (1.0 if m.get("shot_mean") else LK.get("pace", 1.0))))
    hook = min(3.5, max(1.5, m.get("hook_len") or 3.0))
    rng = random.Random(name)

    lib = load_json(os.path.join(work_dir(folder), "library.json"), None)
    if not lib: sys.exit("library.json 없음: 먼저 index.py")
    clips = []
    for k, c in lib["clips"].items():
        if c["duration"] < 1.2: continue
        w = clip_windows(c)
        if w: clips.append(dict(key=k, c=c, wins=w, best=w[0][0], night=w[0][3] < 85,
                                t=c.get("created") or "", used=len(c.get("used_in", []))))
    if not clips: sys.exit("쓸 만한 클립이 없음")
    clips.sort(key=lambda x: (x["used"] > 0, -x["best"]))           # 안 쓴 것, 좋은 것 먼저

    # 훅: 가장 좋은 장면(길게 쓸 수 있는 것)
    hook_c = next((x for x in clips if x["wins"][0][2] - x["wins"][0][1] >= hook), clips[0])
    rest = [x for x in clips if x is not hook_c]
    rhythm = m.get("rhythm") or []
    story = m.get("structure") or []
    if len(rhythm) >= 5:                                              # 레퍼런스 컷 리듬 그대로 (0.5초 단위)
        ref_durs = [max(0.5, round(r * D * 2) / 2) for r in rhythm]
        hook = min(3.5, max(1.0, ref_durs[0])); ref_durs = ref_durs[1:]
    else:
        ref_durs = None
    n_rest = len(ref_durs) if ref_durs else max(4, int(round((D - hook) / mean)))
    picks = rest[:n_rest]
    if len(picks) < n_rest:                                          # 클립이 모자라면 다른 구간으로 다시 쓴다
        picks += [dict(x, again=True) for x in rest[: n_rest - len(picks)]]
    picks.sort(key=lambda x: x["t"])
    hi = sorted(picks, key=lambda x: -x["best"])[: max(1, len(picks) // 5)]

    # 컷 길이: 0.5초 단위, 하이라이트는 길게
    base = [1.0, 1.0, 0.5, 1.5, 1.0, 0.5] if mean < 1.3 else ([1.5, 2.0, 1.0, 1.5, 2.5] if mean < 1.8 else [2.0, 2.5, 2.0, 3.0, 2.5])
    durs = ref_durs[:len(picks)] if ref_durs else [2.5 if p in hi else base[i % len(base)] for i, p in enumerate(picks)]
    target = round((D - hook) * 2) / 2
    i = 0
    while abs(sum(durs) - target) >= 0.5 and i < 400:               # 합을 목표 길이에 맞춤
        j = i % len(durs)
        if sum(durs) > target and durs[j] > 0.5: durs[j] -= 0.5
        elif sum(durs) < target and durs[j] < 3.0: durs[j] += 0.5
        i += 1

    # 레퍼런스 '절정' 구간 자리에 가장 좋은 장면을 모은다 (나머지는 촬영 순서)
    climax = next((x for x in story if x["role"] == "절정"), None)
    if climax:
        t0, slots = hook, []
        for i, L in enumerate(durs):
            mid = (t0 + L / 2) / max(1e-6, hook + sum(durs))
            if climax["rel"][0] <= mid < climax["rel"][1]: slots.append(i)
            t0 += L
        if slots:
            best = sorted(sorted(picks, key=lambda x: -x["best"])[:len(slots)], key=lambda x: x["t"])
            others = [p for p in picks if not any(p is b for b in best)]
            it_b, it_o = iter(best), iter(others)
            picks = [next(it_b) if i in slots else next(it_o) for i in range(len(picks))]

    cuts = []
    def add(p, L, again=False):
        s, a, b, _ = p["wins"][0]
        span = max(0.0, b - a - L)
        st = a + (span * 0.6 if again else span * 0.3)
        if b - a < L: st = max(0.2, min(p["c"]["duration"] - L - 0.1, a))
        # render.py 는 1 미만을 비율로 읽으므로 1초 전 시작은 비율로 적는다
        start = round(st, 2) if st >= 1 else round(min(0.95, st / p["c"]["duration"]), 3)
        cuts.append({"clip": p["key"], "dur": L, "start": start, "_night": p["night"], "_t": p["t"]})
    add(hook_c, hook)
    for p, L in zip(picks, durs): add(p, L, p.get("again"))

    # 구간 나누기: 레퍼런스 구성 경계(훅/전개/절정/마무리)에서 꼭 나누고, 그 안은 날짜가 바뀌거나 4~6초마다
    TOT = sum(c["dur"] for c in cuts)
    bounds = [x["rel"][0] * TOT for x in story[1:]]
    role_at = lambda tt: next((x["role"] for x in reversed(story) if tt >= x["rel"][0] * TOT - 0.01), "")
    t, sections, cur = 0.0, [], None
    for c in cuts:
        day = c["_t"][:10]
        crossed = cur is not None and any(cur["start"] < b <= t + 0.01 for b in bounds)
        if cur is None or crossed or (day != cur["day"] and t - cur["start"] >= 2) or t - cur["start"] >= rng.choice(LK.get("section_len", [4.5, 5.0, 5.5])):
            cur = {"start": t, "day": day, "night": [], "cuts": [], "role": role_at(t)}; sections.append(cur)
        cur["night"].append(c["_night"]); cur["cuts"].append(c); t += c["dur"]
        cur["end"] = t
    TOTAL = t
    merged = []                                                       # 2초 안 되는 구간은 앞 구간에 붙인다
    for sc in sections:
        if merged and sc["end"] - sc["start"] < 2:
            merged[-1]["end"] = sc["end"]; merged[-1]["night"] += sc["night"]; merged[-1]["cuts"] += sc["cuts"]
        else: merged.append(sc)
    sections = merged

    days = sorted({c["_t"][:10] for c in cuts if c["_t"]})
    styles = [("pen", "#FFFFFF", "#1b1b1b", "rise"), ("round", "#FFFFFF", "#FF5FA2", "pop"),
              ("write", "#FFF4D6", "#000000", "wipe"), ("round", "#FFFFFF", "#2FA8FF", "pop")]
    main, stickers = [], []
    LN = LK.get("lines") or {}                                       # 룩마다 말투가 다르면 looks.json 의 lines
    dl = [tuple(x) for x in LN.get("day", DAY_LINES)]; nl = [tuple(x) for x in LN.get("night", NIGHT_LINES)]
    rng.shuffle(dl); rng.shuffle(nl)
    CAP = LK.get("caption") or {"mix": True}
    RULES = load_json(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "styles", "presets.json"), {}).get("rules", {})
    ONE = None
    if RULES.get("one_font"):                                        # 원칙 1: 글씨체 한 가지
        ONE = CAP.get("font") or CAP.get("style") or (LK.get("title") or {}).get("font") or (LK.get("title") or {}).get("style") or "pen"
        if CAP.get("mix"): styles = [(ONE, "#FFFFFF", "#1b1b1b", "rise")]
    QUIET = -1                                                        # 원칙 5: 가운데 한 구간은 손대지 않고 둔다
    if RULES.get("untouched_cut") and len(sections) >= 4:
        mids = list(range(1, len(sections) - 1))
        QUIET = min(mids, key=lambda i: (sections[i].get("role") == "절정", abs((sections[i]["end"] - sections[i]["start"]) - 3)))
    DENS = LK.get("sticker_density", 2)
    titles, sfx = [], []
    SFX = LK.get("sfx") or {}
    for si, s in enumerate(sections):
        if si == QUIET: continue
        night = sum(s["night"]) > len(s["night"]) / 2
        if si == 0:
            lines = (f"{len(days)}일간의 기록,", "같이 볼래?") if len(days) > 1 else ("오늘의 기록,", "같이 볼래?")
            if LN.get("open"): lines = tuple(rng.choice(LN["open"]))
            st = ("write", "#FFF4D6", "#000000", "wipe")
        elif si == len(sections) - 1:
            lines = ("다음 편도 기대해줘!",); st = ("round", "#FFFFFF", "#FF5FA2", "pop")
            if LN.get("close"): lines = tuple(rng.choice(LN["close"]))
        elif s.get("role") == "절정" and not night:
            lines = (dl or [tuple(x) for x in LN.get("day", DAY_LINES)])[0]; dl = dl[1:]; st = ("round", "#FFFFFF", "#FF3FA4", "pop")
        elif night:
            lines = (nl or [tuple(x) for x in LN.get("night", NIGHT_LINES)])[0]; nl = nl[1:]
            col = rng.choice(["#FF3FA4", "#22E6B8", "#9B5CFF"]); st = ("neon", "#FFFFFF", col, "flicker")
        else:
            lines = (dl or [tuple(x) for x in LN.get("day", DAY_LINES)])[0]; dl = dl[1:]; st = styles[si % len(styles)]
        if si == 0 and LK.get("title"):                              # 훅은 제목 카드로
            T = LK["title"]
            if T.get("two_lines") and len(lines) > 1:                # 두 줄로 (둘째 줄은 조금 뒤에)
                for li, l_ in enumerate(lines[:2]):
                    titles.append({"text": l_, "start": round(0.15 + 0.7 * li, 2), "end": round(s["end"], 2),
                                   **{k: v for k, v in T.items() if k != "two_lines"}, "y": T.get("y", 520) + li * int(T.get("size", 96) * 1.15)})
            else:
                titles.append({"text": " ".join(l.strip(",") for l in lines), "start": 0.15, "end": round(s["end"], 2),
                               **{k: v for k, v in T.items() if k != "two_lines"}})
            if SFX.get("title"): sfx.append({"at": 0.15, "name": SFX["title"], "vol": SFX.get("vol", 0.4)})
        else:
            en = None
            if LK.get("en") and len(lines) > 2: en, lines = lines[2], lines[:2]   # 마지막 줄은 작은 영어 한 줄
            entry = {"start": round(s["start"], 2), "end": round(s["end"], 2),
                     "lines": [[ln, 0 if k == 0 else (0.5 if s["end"] - s["start"] < 4 else 1.0)] for k, ln in enumerate(lines)]}
            if ONE and CAP.get("mix"): st = (ONE, "#FFFFFF", "#1b1b1b", st[3] if st[0] != "neon" else "fade")
            if CAP.get("mix"):
                eff = st[3] if not CAP.get("effects") or st[0] == "neon" else rng.choice(CAP["effects"])
                entry.update({"style": st[0], "color": st[1], "stroke_color": st[2], "effect": eff, "y": CAP.get("y", 1330)})
            else:
                entry.update({k: v for k, v in CAP.items() if k not in ("mix", "effects", "hl")})
                if s.get("role") == "절정" and LK.get("title"): entry["effect"] = "zoom"
            main.append(entry)
            if en:
                E = LK["en"]
                main.append({"start": round(s["start"] + E.get("delay", 0.9), 2), "end": round(s["end"], 2), "lines": [[en, 0]],
                             "style": E.get("font", "inst_i"), "font": E.get("font", "inst_i"), "size": E.get("size", 36),
                             "color": E.get("color", "#EDE6DA"), "stroke": 0, "shadow": E.get("shadow", 120), "effect": "fade",
                             "y": entry.get("y", 1330) + E.get("y_off", 120), "follow": E.get("y_off", 120)})
                entry["extra_h"] = E.get("y_off", 120) + E.get("size", 36) // 2
            if si and SFX.get("section"): sfx.append({"at": round(s["start"], 2), "name": SFX["section"], "vol": SFX.get("vol", 0.35)})
        # 스티커: 룩의 양만큼 (0 없음, 1 이모지, 2 메모+이모지, 3 꼬리표 추가)
        if DENS <= 0: continue
        a, b = SPOTS[(si * 2) % len(SPOTS)], SPOTS[(si * 2 + 1) % len(SPOTS)]
        s0, s1 = round(s["start"] + 0.4, 2), round(s["end"], 2)
        if DENS >= 2:
            note = rng.choice(NIGHT_NOTES if night else DAY_NOTES)
            stickers.append({"start": s0, "end": s1, "x": a[0], "y": a[1], "rot": a[2],
                             "kind": "neontag" if night else ("tag" if si % 2 == 0 else "note"), "text": note,
                             "color": rng.choice(COLORS)})
        stickers.append({"start": round(s0 + 0.5, 2), "end": s1, "x": b[0], "y": b[1], "rot": b[2], "kind": "emoji",
                         "text": rng.choice(NIGHT_EMOJI if night else DAY_EMOJI), **({"effect": "swing"} if DENS >= 3 else {})})
        if DENS >= 3 and s1 - s0 > 2.5:
            c_ = SPOTS[(si * 2 + 2) % len(SPOTS)]
            stickers.append({"start": round(s0 + 1.0, 2), "end": s1, "x": c_[0], "y": c_[1], "rot": c_[2], "kind": "emoji",
                             "text": rng.choice(NIGHT_EMOJI if night else DAY_EMOJI), "effect": "bounce"})
        if SFX.get("sticker"):
            for st_ in stickers[-3:]:
                if st_["start"] >= s0 and not any(abs(x["at"] - st_["start"]) < 0.8 for x in sfx):
                    sfx.append({"at": st_["start"], "name": SFX["sticker"], "vol": SFX.get("vol", 0.35) * 0.8})

    for c in cuts: c.pop("_night"); c.pop("_t")
    GRADE = {"다이어리": "warm", "잔잔": "film", "헤드라인": "vivid", "시네마": "film", "비비드": "vivid"}
    plan = {"name": name, "footage": folder, "look": look_name, "cuts": cuts, "main": main, "stickers": stickers, "titles": titles,
            "date_badge": {"enabled": bool(days) and LK.get("date_badge", True), "format": "{Y}.{M:02d}.{D:02d} ({W})",
                           "sub": "day {day}" if len(days) > 1 else ""},
            "audio": {"ambient": 0.35, "music": None, "sfx": sorted(sfx, key=lambda x: x["at"])[:30]},
            "grade": {"look": LK.get("grade", "travel"), "strength": min(0.8, RULES.get("grade_max", 0.8)), **({"dim": LK["dim"]} if LK.get("dim") else {}), **({"ref": ref_path} if ref_path else {})}}
    if ONE:                                                           # 스티커·날짜 배지도 같은 글씨체
        plan["styles"] = {"sticker": {"tag_font": ONE, "note_font": ONE, "neon_font": ONE}, "date_badge": {"font": ONE}}
        for t_ in titles: t_["font"] = ONE; t_["style"] = ONE
    save_json(out, plan)
    print(f"[자동 계획] 룩 {look_name} · {name}: {TOTAL:.1f}s, 컷 {len(cuts)}개, 자막 {len(main)}개, 스티커 {len(stickers)}개 -> {out}")


if __name__ == "__main__":
    main()
