"""Generate lines with CosyVoice 3 (Fun-CosyVoice3-0.5B-2512), a second TTS engine next to IndexTTS (tts_line.py).

Run with CosyVoice's own Python (config "cosyvoice_dir"\\.venv), not the project's:
    <cosyvoice_dir>\\.venv\\Scripts\\python.exe -I tools/cosy_line.py jobs.json
    ... tools/cosy_line.py --jobs jobs.jsonl --out <wav root>   (batch, as tts_line.py: vo_batch / run_fast)
    ... tools/cosy_line.py --serve     (worker for tools/studio.py, jobs as JSON lines on stdin)

Batch jobs (vo_batch.plan): {"voice": <game path>, "text", "ref_wav", "ref_text", "instruct"?, "speed"?,
"takes"?, "max_seconds"?, "sidecar"?}. The line goes to <wav root>/<voice>.wav and its sidecar next to it
(marks it done, so a stopped batch resumes); a take longer than max_seconds (the model talking on) is redone.
With "takes": N, take 1 is the line and takes 2..N go to work/alt_takes (manifest.jsonl), which the studio
imports so a better one can be picked ([laughter] is hit and miss).

jobs.json: [{"voice_dir": "voices/johnny", "text": "...", "out": "work/x.wav", "instruct": "optional"}, ...]
Paths are relative to the repository root. The voice is cloned zero-shot from the voice folder's
voice.json "reference_wav" and its transcript "reference_text" (or from "ref_wav" + "ref_text" given in the job;
without a transcript only the timbre is cloned).

Text: CosyVoice reads contractions as written ("it's" stays "it's") and understands <strong>word</strong>,
[laughter] and [breath] (in English <strong> made no audible difference in a test). Numbers are spelled out by
the wetext normalisation data (config "wetext_dir", 4 files: en/tn and zh/tn tagger.fst + verbalizer.fst).
"instruct" (optional) is a spoken-style instruction ("Speak angrily."); without it the delivery follows the
reference clip. Config "cosyvoice_llm": "rl" (default) uses the RL-tuned language model (llm.rl.pt),
which the authors rank higher; "base" uses llm.pt.
"""
import argparse, json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402

REPO = config.get("cosyvoice_dir")
MODEL = config.get("cosyvoice_model")
sys.path[:0] = [REPO, os.path.join(REPO, "third_party", "Matcha-TTS")]

import modelscope  # noqa: E402  the normalisation data is local: never ask the website (it refuses scripts)
_wetext = config.get("wetext_dir")
modelscope.snapshot_download = lambda repo, *a, **k: _wetext if repo == "pengzhendong/wetext" else repo

import torch, torchaudio  # noqa: E402
from cosyvoice.cli.cosyvoice import AutoModel  # noqa: E402

PROMPT = "You are a helpful assistant."


def load():
    cv = AutoModel(model_dir=MODEL, fp16=True)
    if (config.get("cosyvoice_llm") or "rl") == "rl":
        cv.model.llm.load_state_dict(torch.load(os.path.join(MODEL, "llm.rl.pt"), map_location="cuda"), strict=True)
        cv.model.llm.to("cuda").eval()
    return cv


GAME_RATE = 44100   # as tts_line.py: what the game's voice files use
MAX_TRIES = 4       # takes tried when a line comes out longer than max_seconds
MARKERS = re.compile(r"\[(?:pause|natural|emph|stress)[^\]]*\]")   # applied after generation (insert_pauses.py)
ALT = os.path.join(config.ROOT, "work", "alt_takes")


def run_job(cv, refs, j, out):
    """Generate one job into out (44.1 kHz, peak about -1 dBFS, like tts_line.py)."""
    if j.get("ref_wav"):
        ref, ref_text = j["ref_wav"], j.get("ref_text")
    else:
        vd = os.path.join(config.ROOT, j["voice_dir"])
        if vd not in refs:
            vj = json.load(open(os.path.join(vd, "voice.json"), encoding="utf-8"))
            refs[vd] = (os.path.join(vd, vj["reference_wav"]), vj.get("reference_text"))
        ref, ref_text = refs[vd]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    t = time.time()
    text = re.sub(r"\s+", " ", MARKERS.sub(" ", j["text"])).strip()
    speed = float(j.get("speed") or 1.0)
    if j.get("instruct"):
        gen = cv.inference_instruct2(text, f"{PROMPT} {j['instruct']}<|endofprompt|>", ref, stream=False, speed=speed)
    elif not ref_text:   # no transcript of the reference (some NPC voices): clone the timbre only
        gen = cv.inference_cross_lingual(f"{PROMPT}<|endofprompt|>{text}", ref, stream=False, speed=speed)
    else:
        gen = cv.inference_zero_shot(text, f"{PROMPT}<|endofprompt|>{ref_text}", ref, stream=False, speed=speed)
    wav = torch.cat([x["tts_speech"] for x in gen], dim=1)
    wav = torchaudio.functional.resample(wav, cv.sample_rate, GAME_RATE)
    wav = wav * min(1.0, 0.89 / (float(wav.abs().max()) or 1.0))
    torchaudio.save(out + ".part.wav", wav, GAME_RATE, encoding="PCM_S", bits_per_sample=16)
    os.replace(out + ".part.wav", out)
    print(f"[cosy_line] {os.path.relpath(out, config.ROOT)}: {time.time() - t:.1f}s", flush=True)
    return out


def seconds(path):
    i = torchaudio.info(path); return i.num_frames / i.sample_rate


def flag(out_dir, j, why):
    print(f"[cosy_line] FLAG {j['voice']}: {why}", flush=True)
    with open(os.path.join(out_dir, "_flagged.txt"), "a", encoding="utf-8") as f:
        f.write(f"{j['voice']}\t{j['text']}\t{why}\n")


def batch_job(cv, refs, j, out_dir):
    """One line of a batch into <out_dir>/<voice>.wav (+ sidecar); extra takes into work/alt_takes."""
    dst = os.path.join(out_dir, j["voice"] + ".wav")
    max_s, best = j.get("max_seconds"), None
    for k in range(MAX_TRIES):   # a runaway take (talking on past the text) is redone; keep the shortest
        run_job(cv, refs, j, dst + ".try.wav")
        n = seconds(dst + ".try.wav")
        if best is None or n < best:
            best = n; os.replace(dst + ".try.wav", dst + ".best.wav")
        if not max_s or n <= max_s: break
        print(f"[cosy_line] {j['voice']}: {n:.1f}s is over {max_s:.1f}s, retrying", flush=True)
    else:
        flag(out_dir, j, f"overshoot: still {best:.1f}s after {MAX_TRIES} tries (limit {max_s:.1f}s)")
    if os.path.exists(dst + ".try.wav"): os.remove(dst + ".try.wav")
    for k in range(2, int(j.get("takes") or 1) + 1):   # extra takes to pick from in the studio
        alt = os.path.join(ALT, j["voice"] + f"__t{k}.wav")
        run_job(cv, refs, j, alt)
        with open(os.path.join(ALT, "manifest.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"v": j["voice"], "wav": alt, "text": j["text"], "label": f"batch take {k}"}) + "\n")
    os.replace(dst + ".best.wav", dst)
    if j.get("sidecar"):   # mark the line done right away, so an interrupted batch resumes here
        json.dump(j["sidecar"], open(dst[:-4] + ".json.part", "w")); os.replace(dst[:-4] + ".json.part", dst[:-4] + ".json")
    return dst


def serve(cv):
    """Studio worker (as tts_line.py --serve): stdin lines {"id", "job", "out"} -> "@@done {...}" / "@@fail {...}"."""
    refs = {}
    print("@@ready", flush=True)
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        try:
            print("@@done " + json.dumps({"id": req["id"], "path": run_job(cv, refs, req["job"], req["out"])}), flush=True)
        except Exception as e:
            import traceback; traceback.print_exc()
            print("@@fail " + json.dumps({"id": req["id"], "error": f"{type(e).__name__}: {e}"}), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs_json", nargs="?", help="a JSON list of jobs with an \"out\" path each")
    ap.add_argument("--jobs", help="batch: jobs.jsonl from vo_batch"); ap.add_argument("--out", help="batch: wav root")
    ap.add_argument("--serve", action="store_true", help="worker for tools/studio.py: jobs as JSON lines on stdin")
    a = ap.parse_args()
    cv = load()
    if a.serve:
        return serve(cv)
    refs = {}
    if a.jobs:
        jobs = [json.loads(l) for l in open(a.jobs, encoding="utf-8") if l.strip()]
        for i, j in enumerate(jobs):
            t = time.time()
            try:
                batch_job(cv, refs, j, a.out)
            except Exception as e:   # one bad line must not stop the batch; it stays undone and is retried next run
                import traceback; traceback.print_exc()
                flag(a.out, j, f"failed: {type(e).__name__}: {e}")
                continue
            print(f"[cosy_line] {i + 1}/{len(jobs)} {j['voice']} ({time.time() - t:.1f}s)", flush=True)
        return
    for j in json.load(open(a.jobs_json, encoding="utf-8")):
        run_job(cv, refs, j, os.path.join(config.ROOT, j["out"]))


if __name__ == "__main__":
    main()
