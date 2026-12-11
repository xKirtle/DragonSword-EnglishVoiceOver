"""Listen to every generated English line with Whisper and compare what it hears with the script.

  <voicedesign_dir>\\.venv\\Scripts\\python.exe -I tools/asr_check.py
  (fix_lines.py also uses it as: asr_check.py --score <takes.json> <scores.json>)

Writes work/asr.json: {voice: {"hash", "heard", "wer"}}, where wer is the share of script words missing,
added or changed in what Whisper heard (0 = perfect). Lines whose generation hash has not changed since
the last check are skipped, so reruns only check new takes. build_line_review.py shows the results.
"""
import json, os, re, sys, difflib
import numpy as np, soundfile as sf, torch, librosa
from transformers import pipeline
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402  (config.local.json)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WAV = os.path.join(ROOT, "work", "wav")
OUT = os.path.join(ROOT, "work", "asr.json")
MODEL = config.get("whisper_model")
NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
       "8": "eight", "9": "nine", "10": "ten"}


CONTRACT = [(r"\bcan't\b", "can not"), (r"\bwon't\b", "will not"), (r"n't\b", " not"), (r"'re\b", " are"),
            (r"'m\b", " am"), (r"'ll\b", " will"), (r"'ve\b", " have"), (r"'d\b", " would"), (r"'s\b", " is"),
            (r"\balright\b", "all right"), (r"\bokay\b", "ok")]
# sounds Whisper writes inconsistently or leaves out (laughs, sighs, fillers): not words to check
FILLER = re.compile(r"^(a+h+|u+h+|o+h+|h+m+|hu+h+|e+h+|u+m+|(ha)+h?|(he)+h?|(hu)+h?|phew|ugh|whoa|wow|tsk|hah|heh|huh|mm+|ooh|aah|ah|eh|oh|uh)$")


def words(t):
    t = t.lower().replace("’", "'")
    t = re.sub(r"\b(\w)-(?=\1)", "", t)              # stammers: "g-guildmaster" -> "guildmaster"
    for a, b in CONTRACT:
        t = re.sub(a, b, t)
    ws = [NUM.get(w, w).strip("'") for w in re.findall(r"[a-z0-9']+", t)]
    return [w for w in ws if w and not FILLER.match(w)]


def wer(ref, hyp):
    r, h = words(ref), words(hyp)
    if not r:
        return 0.0
    sm = difflib.SequenceMatcher(a=r, b=h, autojunk=False)
    same = sum(b.size for b in sm.get_matching_blocks())
    return round((max(len(r), len(h)) - same) / len(r), 2)


def score_files(src, dst):
    """fix_lines.py: transcribe the takes listed in src ([[id, wav, text], ...]) -> dst {id: {heard, wer}}."""
    items = json.load(open(src, encoding="utf-8"))
    asr = pipeline("automatic-speech-recognition", model=MODEL, torch_dtype=torch.float16, device="cuda")
    audio = [{"raw": librosa.load(w, sr=16000)[0], "sampling_rate": 16000} for _, w, _ in items]
    res = asr(audio, batch_size=16, generate_kwargs={"language": "english", "task": "transcribe"})
    out = {i: {"heard": r["text"].strip(), "wer": wer(t, r["text"])} for (i, _, t), r in zip(items, res)}
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False)


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--score":
        return score_files(sys.argv[2], sys.argv[3])
    done = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    todo = []
    for d, _, fs in os.walk(WAV):
        for f in fs:
            if not f.endswith(".json") or f.startswith("_"):
                continue
            side = os.path.join(d, f)
            try:
                meta = json.load(open(side, encoding="utf-8"))
            except ValueError:
                continue
            v = os.path.relpath(side, WAV)[:-5].replace(os.sep, "/")
            if not os.path.exists(side[:-5] + ".wav") or not re.search(r"[A-Za-z]", meta.get("text", "")) \
                    or meta.get("text") == "(silent)":
                continue
            if done.get(v, {}).get("hash") != meta.get("hash"):
                todo.append((v, meta))
            else:   # rescore with the current comparison rules
                done[v]["wer"] = wer(meta["text"], done[v]["heard"])
    print(f"asr: {len(todo)} lines to check ({len(done)} already checked)", flush=True)
    if not todo:
        json.dump(done, open(OUT + ".tmp", "w", encoding="utf-8"), ensure_ascii=False); os.replace(OUT + ".tmp", OUT)
        return print(f"asr: rescored; {sum(1 for x in done.values() if x['wer'] > 0.25)} lines where Whisper heard "
                     f"noticeably different words")
    asr = pipeline("automatic-speech-recognition", model=MODEL, torch_dtype=torch.float16, device="cuda")
    B = 16
    for i in range(0, len(todo), B):
        chunk = todo[i:i + B]
        audio = [{"raw": librosa.load(os.path.join(WAV, *v.split("/")) + ".wav", sr=16000)[0], "sampling_rate": 16000}
                 for v, _ in chunk]
        res = asr(audio, batch_size=B, generate_kwargs={"language": "english", "task": "transcribe"})
        for (v, meta), r in zip(chunk, res):
            heard = r["text"].strip()
            done[v] = {"hash": meta.get("hash"), "heard": heard, "wer": wer(meta["text"], heard)}
        if (i // B) % 20 == 0 or i + B >= len(todo):
            json.dump(done, open(OUT + ".tmp", "w", encoding="utf-8"), ensure_ascii=False)
            os.replace(OUT + ".tmp", OUT)   # saved as it goes: an interrupted check resumes
            print(f"asr: {min(i + B, len(todo))} of {len(todo)}", flush=True)
    bad = sum(1 for x in done.values() if x["wer"] > 0.25)
    print(f"asr: done; {bad} lines where Whisper heard noticeably different words", flush=True)


if __name__ == "__main__":
    main()
