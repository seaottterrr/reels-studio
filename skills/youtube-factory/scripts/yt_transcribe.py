"""클립마다 받아쓰기(말 있는 클립 찾기).  사용: python3 yt_transcribe.py <영상폴더> [모델=medium] [언어=ko]
결과: 릴스작업/transcripts/<클립>.json (segments, words), library.json 의 각 클립에 speech(말한 초), talk(말하는 클립인지)."""
import os, sys, json, time, subprocess
import numpy as np
from yt_common import load_json, save_json, work_dir


def audio16k(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def main():
    folder = os.path.abspath(sys.argv[1]); model_name = sys.argv[2] if len(sys.argv) > 2 else "medium"
    lang = sys.argv[3] if len(sys.argv) > 3 else "ko"
    wd = work_dir(folder); td = os.path.join(wd, "transcripts"); os.makedirs(td, exist_ok=True)
    lp = os.path.join(wd, "library.json"); lib = load_json(lp, None)
    if not lib: sys.exit("library.json 없음: 먼저 index.py")
    model = None
    for k in sorted(lib["clips"]):
        c = lib["clips"][k]; out = os.path.join(td, k + ".json")
        if not c.get("has_audio"): c["speech"], c["talk"] = 0.0, False; continue
        if not os.path.exists(out):
            if model is None:
                from faster_whisper import WhisperModel
                model = WhisperModel(model_name, device="cpu", compute_type="int8")
            t0 = time.time(); a = audio16k(os.path.join(folder, c["file"]))
            segs, _ = model.transcribe(a, language=None if lang == "auto" else lang, word_timestamps=True, vad_filter=True,
                                       vad_parameters={"min_silence_duration_ms": 400}, condition_on_previous_text=False, beam_size=5)
            data = {"segments": []}
            for s in segs:
                words = [{"w": w.word.strip(), "s": round(w.start, 2), "e": round(w.end, 2), "p": round(w.probability, 2)} for w in (s.words or [])]
                words = [w for w in words if w["w"]]
                if not words: continue
                data["segments"].append({"start": words[0]["s"], "end": words[-1]["e"], "text": s.text.strip(),
                                         "nsp": round(s.no_speech_prob, 2), "lp": round(s.avg_logprob, 2), "words": words})
            save_json(out, data)
            print(f"[받아쓰기] {k} {c['duration']:.0f}s -> {len(data['segments'])}문장 ({time.time()-t0:.0f}s)", flush=True)
        data = load_json(out, {"segments": []})
        # 환청(무음·잡음에서 지어낸 문장) 걸러내기
        good = [s for s in data["segments"] if s["nsp"] < 0.6 and s["lp"] > -1.0 and len(s["text"]) >= 2]
        speech = sum(s["end"] - s["start"] for s in good)
        c["speech"] = round(speech, 1)
        c["talk"] = speech >= 3.0 and speech / max(1.0, c["duration"]) >= 0.25
    save_json(lp, lib)
    t = [k for k, c in lib["clips"].items() if c.get("talk")]
    print(f"완료: 말하는 클립 {len(t)}개 / 전체 {len(lib['clips'])}개")


if __name__ == "__main__":
    main()
