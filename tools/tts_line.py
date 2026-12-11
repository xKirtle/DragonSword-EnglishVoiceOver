"""Generate English voice lines with IndexTTS-2.5 and write game-ready WAVs (44.1 kHz, mono, 16-bit).

Run inside the IndexTTS environment:
  cd <indextts_dir>
  uv run python <this file> --jobs jobs.jsonl --out <wav root>

jobs.jsonl: one JSON object per line:
  {"voice": "Sound/Voice/Quest_Voice/C1_MQ001/Dialog_voc_1000101_050_Lute",  # game asset path
   "text": "What's this paper doing here... Huh? This is...",
   "speaker": "voices/lute.wav",            # reference voice for the character
   "emotion": "path/to/ko_clip.wav",        # optional: emotion reference (e.g. the Korean line)
   "emo_alpha": 0.6, "duration_factor": 1.0,
   "emo_vector": [happy, angry, sad, afraid, disgusted, melancholic, surprised, calm],  # optional, for lines with no Korean clip
   "takes": 4,                               # optional: retry until react_check passes (reaction lines)
   "max_seconds": 12.0,                      # optional: retry a take longer than this (runaway generation)
   "segments": [{"text": "...", "emo_vector": [...]}], "gap": 0.3,   # optional: speak in pieces, see synth()
   "sidecar": {...}}                         # optional: written as <voice>.json once the WAV is in place
WAVs land at <wav root>/<voice>.wav, the layout tools/VOEncoder/encode.ps1 expects.
"""
import argparse, re, json, os, sys, time
import numpy as np
import soundfile as sf
import torch
import torchaudio.functional as AF

sys.path.insert(0, os.getcwd())
from indextts.infer_v2_5 import IndexTTS2  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import react_check  # noqa: E402

GAME_RATE = 44100
MIN_EMO_ACTIVE = 0.25
MAX_TRIES = 5          # takes tried when a line comes out longer than its job's max_seconds  # seconds of audible sound an emotion reference needs to be worth following


def active_seconds(path):
    """Seconds of a clip louder than a quarter of its peak level (20 ms frames)."""
    w, sr = sf.read(path, dtype="float32", always_2d=True)
    w = w.mean(axis=1); hop = int(sr * 0.02)
    e = np.sqrt(np.mean(w[: len(w) // hop * hop].reshape(-1, hop) ** 2, axis=1))
    return float((e > 0.25 * e.max()).sum() * 0.02) if len(e) and e.max() > 0 else 0.0


def trim(w, sr, margin=0.03):
    """Cut leading/trailing silence (below 1/50 of the peak, 20 ms frames), keeping a small margin."""
    hop = int(sr * 0.02); n = len(w) // hop
    if n == 0: return w
    e = np.sqrt((w[:n * hop].reshape(n, hop) ** 2).mean(axis=1)); on = np.flatnonzero(e > 0.02 * e.max())
    if not len(on): return w
    a, b = max(0, on[0] * hop - int(margin * sr)), min(len(w), (on[-1] + 1) * hop + int(margin * sr))
    return w[a:b]


def synth(tts, j, emo, out):
    """One take of the job into out. A job with "segments" ([{"text", "emo_vector"?}, ...]) is spoken piece
    by piece (each with its own emotion vector or "emo_audio" clip if given, else the job's) and joined with "gap" seconds of silence:
    the reliable way to get a real pause between sentences, or a shout on one word only."""
    def one(text, vec, path, emo_audio=None):
        text = re.sub(r"\s+", " ", re.sub(r"\[(?:pause|natural|emph|stress)[^\]]*\]", " ", text)).strip()   # markers: insert_pauses.py
        use_emo = emo_audio or (emo if vec is None else None)
        tts.infer(spk_audio_prompt=j["speaker"], text=text, lang="EN", output_path=path,
                  emo_audio_prompt=use_emo, emo_alpha=j.get("emo_alpha", 1.0) if use_emo else 1.0,
                  emo_vector=vec if vec is not None else j.get("emo_vector"),
                  duration_factor=j.get("duration_factor", 1.0), verbose=False)
    segs = j.get("segments")
    if not segs:
        return one(j["text"], None, out)
    parts, sr = [], None
    for i, sg in enumerate(segs):
        p = f"{out}.seg{i}.wav"; one(sg["text"], sg.get("emo_vector"), p, sg.get("emo_audio"))
        w, sr = sf.read(p, dtype="float32", always_2d=True); os.remove(p)
        parts.append(trim(w.mean(axis=1), sr))
    gap = np.zeros(int(sr * j.get("gap", 0.3)), dtype="float32")
    joined = [x for k, w in enumerate(parts) for x in ((gap, w) if k else (w,))]
    sf.write(out, np.concatenate(joined), sr)


def run_job(tts, j, out_dir, tmp):
    """Generate one job into <out_dir>/<voice>.wav (44.1 kHz, peak about -1 dBFS); returns that path."""
    t0 = time.time()
    emo = j.get("emotion")
    if emo and active_seconds(emo) < MIN_EMO_ACTIVE:
        # a near-silent original (a tiny breath) gives the model no emotion to follow and it improvises
        print(f"[tts_line] {j['voice']}: emotion reference nearly silent, generating without it", flush=True)
        emo = None
    # reactions ("Haah...", "Hmm...") are random: some takes come out as two sounds ("heh... hah!").
    # With "takes": N, generate until one take passes react_check; otherwise keep the best and flag it.
    takes, best = j.get("takes", 1), None
    max_s, tries, longest = j.get("max_seconds"), 0, None
    while True:   # a runaway take (the model keeps talking past the text) is retried, see max_seconds
      for take in range(takes):
          synth(tts, j, emo, tmp)
          if takes == 1:
              break
          m = react_check.analyse(tmp); score = (m["bursts"] != 1, m["dur"])
          if best is None or score < best[0]:
              best = (score, take); os.replace(tmp, tmp + ".best.wav")
          if react_check.exhale_ok(m):
              break
      if takes > 1:
          os.replace(tmp + ".best.wav", tmp)
          if best[0][0] or best[0][1] > 1.8:
              print(f"[tts_line] FLAG {j['voice']}: no clean take in {takes}", flush=True)
              with open(os.path.join(out_dir, "_flagged.txt"), "a", encoding="utf-8") as f:
                  f.write(j["voice"] + "\t" + j["text"] + "\n")
          else:
              print(f"[tts_line] {j['voice']}: clean on take {best[1] + 1}", flush=True)
      n = sf.info(tmp).duration; tries += 1
      if not max_s or n <= max_s:
          break
      if longest is None or n < longest:
          longest = n; os.replace(tmp, tmp + ".short.wav")
      if tries >= MAX_TRIES:
          os.replace(tmp + ".short.wav", tmp)
          print(f"[tts_line] FLAG {j['voice']}: still {longest:.1f}s after {tries} tries (limit {max_s:.1f}s)", flush=True)
          with open(os.path.join(out_dir, "_flagged.txt"), "a", encoding="utf-8") as f:
              f.write(j["voice"] + "\t" + j["text"] + "\tovershoot\n")
          break
      print(f"[tts_line] {j['voice']}: {n:.1f}s is over {max_s:.1f}s, retrying", flush=True)
    wav, sr = sf.read(tmp, dtype="float32", always_2d=True)
    wav = torch.from_numpy(wav.mean(axis=1))
    if sr != GAME_RATE:
        wav = AF.resample(wav, sr, GAME_RATE)
    peak = float(wav.abs().max()) or 1.0
    wav = wav * min(1.0, 0.89 / peak)  # about -1 dBFS peak, never boost
    dst = os.path.join(out_dir, j["voice"] + ".wav")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    sf.write(dst + ".part.wav", wav.numpy(), GAME_RATE, subtype="PCM_16")
    os.replace(dst + ".part.wav", dst)   # never a half-written file, even on power loss
    if j.get("sidecar"):                 # mark the line done right away, so an interrupted batch resumes here
        json.dump(j["sidecar"], open(dst[:-4] + ".json.part", "w")); os.replace(dst[:-4] + ".json.part", dst[:-4] + ".json")
    print(f"[tts_line] {j['voice']}  {len(wav) / GAME_RATE:.2f}s  ({time.time() - t0:.1f}s to generate)", flush=True)
    return dst


def serve(tts):
    """Studio worker: the model stays loaded. Each stdin line {"id", "job", "out_dir"} is answered on stdout with
    one line "@@done {"id", "path"}" or "@@fail {"id", "error"}"; anything else printed is log."""
    print("@@ready", flush=True)
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        try:
            os.makedirs(req["out_dir"], exist_ok=True)
            tmp = os.path.join(req["out_dir"], f"_tmp{os.getpid()}.wav")
            path = run_job(tts, req["job"], req["out_dir"], tmp)
            print("@@done " + json.dumps({"id": req["id"], "path": path}), flush=True)
        except Exception as e:   # one bad job must not stop the worker
            import traceback; traceback.print_exc()
            print("@@fail " + json.dumps({"id": req["id"], "error": f"{type(e).__name__}: {e}"}), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs")
    ap.add_argument("--out")
    ap.add_argument("--serve", action="store_true", help="worker for tools/studio.py: jobs as JSON lines on stdin")
    ap.add_argument("--model_dir", default="checkpoints")
    a = ap.parse_args()

    tts = IndexTTS2(cfg_path=os.path.join(a.model_dir, "config.yaml"), model_dir=a.model_dir, use_bf16=True)
    if a.serve:
        return serve(tts)
    jobs = [json.loads(l) for l in open(a.jobs, encoding="utf-8") if l.strip()]
    tmp = os.path.join(a.out, f"_tmp{os.getpid()}.wav")   # per process: run_fast.py runs several workers
    os.makedirs(a.out, exist_ok=True)
    for j in jobs:
        run_job(tts, j, a.out, tmp)
    for f in (tmp, tmp + ".short.wav"):
        if os.path.exists(f):
            os.remove(f)


if __name__ == "__main__":
    main()
