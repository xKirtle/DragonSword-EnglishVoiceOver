"""Studio worker that finishes takes: applies [pause]/[natural]/[emph]/[stress] markers and transcribes with Whisper.

Run with the voice-design Python (it has Whisper and the aligner); tools/studio.py starts it:
    <voicedesign_dir>\\.venv\\Scripts\\python.exe -I tools/score_worker.py
stdin lines {"id", "path", "text"} (text with markers) ->
    "@@done {"id", "ok": false}"                         the take failed a marker's check: drop it
    "@@done {"id", "ok": true, "heard", "wer", "seconds"}"
    "@@fail {"id", "error"}"
The models load on first use, so the worker starts in a second.
"""
import csv, json, os, re, sys, traceback
import librosa, soundfile as sf, torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asr_check, config, insert_pauses  # noqa: E402

_asr = _al = None


def respellings():
    f = os.path.join(config.ROOT, "voices", "pronounce_cosy.csv")
    return [(r["word"], r["say"]) for r in csv.DictReader(open(f, encoding="utf-8"))] if os.path.exists(f) else []


def finish(path, text):
    global _asr, _al
    if insert_pauses.MARK.search(text):
        _al = _al or insert_pauses.Aligner()
        if not insert_pauses.process(_al, path, text):
            return {"ok": False}
    if _asr is None:
        from transformers import pipeline
        _asr = pipeline("automatic-speech-recognition", model=config.get("whisper_model"), dtype=torch.float16, device="cuda")
    plain = insert_pauses.strip(text).replace("|", " ")
    plain = re.sub(r"</?(?:strong|laughter)>", "", plain)            # CosyVoice tags
    plain = re.sub(r"(?:\[[A-Z]{1,2}[0-2]?\])+", " ", plain)        # CMU phonemes ([AA1][R][IY0][AH0]): not checkable
    plain = re.sub(r"\[[a-z_-]+\]", " ", plain)                     # [laughter], [breath], ...
    for word, say in respellings():                                  # "Ahria" is how we write Aria for CosyVoice
        plain = re.sub(rf"\b{re.escape(say)}\b", word, plain)
    audio = librosa.load(path, sr=16000)[0]
    heard = _asr({"raw": audio, "sampling_rate": 16000}, return_timestamps=len(audio) > 30 * 16000,   # long-form past 30 s
                 generate_kwargs={"language": "english", "task": "transcribe"})["text"].strip()
    return {"ok": True, "heard": heard, "wer": asr_check.wer(plain, heard), "seconds": round(sf.info(path).duration, 2)}


def main():
    print("@@ready", flush=True)
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        try:
            print("@@done " + json.dumps(dict(finish(req["path"], req["text"]), id=req["id"])), flush=True)
        except Exception as e:
            traceback.print_exc()
            print("@@fail " + json.dumps({"id": req["id"], "error": f"{type(e).__name__}: {e}"}), flush=True)


if __name__ == "__main__":
    main()
