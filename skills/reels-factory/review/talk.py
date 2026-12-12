"""python3 talk.py <video>   prints {"dur", "lines":[{a,b,text,words:[[word,start,end]],keep,why}]} from the speech in a video.
Needs faster-whisper; exit code 3 when it is not installed. Run as its own process: its libraries clash with others."""
import sys, os, re, json, subprocess, difflib

GAP, LONG = .6, 70


def lines(words):
    """Words -> sentences: end of sentence, a pause, or too long."""
    out, cur = [], []
    for w in words:
        if cur and (w[1] - cur[-1][2] > GAP or re.search(r"[.?!…。]$", cur[-1][0]) or sum(len(x[0]) + 1 for x in cur) > LONG): out.append(cur); cur = []
        cur.append(w)
    if cur: out.append(cur)
    return [{"a": round(c[0][1], 2), "b": round(c[-1][2], 2), "text": " ".join(x[0] for x in c), "words": c, "keep": True, "why": ""} for c in out]


def bare(s): return re.sub(r"[^\w가-힣]+", "", s.lower())


def retakes(ls):
    """When a sentence was said again right after, keep only the last try."""
    for i, x in enumerate(ls):
        a = bare(x["text"])
        for y in ls[i + 1:i + 4]:
            b = bare(y["text"])
            same = len(a) > 5 and difflib.SequenceMatcher(None, a, b).ratio() > .78
            start = len(a) > 5 and len(x["words"]) >= 2 and len(a) < len(b) * .9 and difflib.SequenceMatcher(None, a, b[:len(a)]).ratio() > .85
            if same or start: x["keep"] = False; x["why"] = "다시 말한 문장"; break
    return ls


def main(src):
    try: from faster_whisper import WhisperModel
    except ImportError: sys.exit(3)
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], check=True, capture_output=True).stdout
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768; words = []
    if len(audio) and float(np.abs(audio).max()) > .004:
        model = WhisperModel(os.environ.get("REVIEW_WHISPER", "small"), device="cpu", compute_type="int8")
        segs, _ = model.transcribe(audio, word_timestamps=True, vad_filter=True, condition_on_previous_text=False, beam_size=5)
        for s in segs:
            if s.no_speech_prob > .6 and s.avg_logprob < -1: continue      # music or noise read as words
            words += [[w.word.strip(), round(float(w.start), 2), round(float(w.end), 2)] for w in s.words or [] if w.word.strip()]
    print("JSON:" + json.dumps({"dur": round(len(audio) / 16000, 2), "lines": retakes(lines(words))}, ensure_ascii=False))


if __name__ == "__main__": main(sys.argv[1])
