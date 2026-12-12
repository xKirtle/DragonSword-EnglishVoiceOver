"""Even out the English dialogue's loudness across characters, at the Korean voice-over's level, without clipping.

Each ElevenLabs voice design comes out at its own level (measured Dec 2026: up to ~6 dB apart), so a scene jumps in
volume when the speaker changes. Every voice gets one gain that brings its median speech level to TARGET; acting
dynamics inside a voice are kept. TARGET is the Korean clips' median (-14.8 dB, peaks at 0 dBFS); our English has
~1-2 dB more crest, so a look-ahead peak limiter keeps every sample under CEILING (it only touches the loudest
syllables). Run by vo_batch.encode on the staged copies; work/wav itself is never changed.

  <voice-design python> -I tools/level.py gains <job.json>    -> prints {voice path: gain dB} for job["all"]
  <voice-design python> -I tools/level.py apply <job.json>    -> writes job["stage"]/<voice>.wav, levelled, for job["items"]
job: {"stage": dir, "all": [{"voice", "group"}], "items": [{"voice", "gain"}]}; group = which voice design spoke it.
Measurements are cached in work/levels.json by file modification time.
"""
import json, os, sys
import numpy as np, soundfile as sf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WAV = os.path.join(ROOT, "work", "wav")
CACHE = os.path.join(ROOT, "work", "levels.json")
TARGET = -13.0     # dB, RMS over speech frames: 2 dB over the Korean median (-14.8); at -15 English still sounded ~1 dB quieter (LUFS) in game
CEILING = -1.0     # dBFS sample peak after gain
MAX_GAIN = 9.0     # never move a voice by more than this


def measure(path):
    """(speech level dB, peak dBFS): RMS over 50 ms frames louder than 10% of the loudest frame."""
    w, sr = sf.read(path); w = w.mean(1) if w.ndim > 1 else w
    peak = float(np.abs(w).max()) if len(w) else 0.0
    hop = int(sr * 0.05); fr = w[:len(w) // hop * hop].reshape(-1, hop)
    r = np.sqrt((fr ** 2).mean(1)) if len(fr) else np.zeros(0)
    r = r[r > r.max() * 0.1] if len(r) and r.max() > 1e-5 else np.zeros(0)
    speech = 20 * np.log10(float(np.sqrt((r ** 2).mean()))) if len(r) else None
    return speech, (20 * np.log10(peak) if peak > 0 else None)


def gains(job):
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    lv = {}
    for it in job["all"]:
        p = os.path.join(WAV, it["voice"] + ".wav")
        if not os.path.exists(p): continue
        m = os.path.getmtime(p); c = cache.get(it["voice"])
        if not c or c[0] != m: c = cache[it["voice"]] = [m, *measure(p)]
        lv[it["voice"]] = (it["group"], c[1], c[2], it.get("follow"))
    json.dump(cache, open(CACHE + ".tmp", "w")); os.replace(CACHE + ".tmp", CACHE)
    by = {}
    for g, s, _, follow in lv.values():   # voice-bank clips (follow) take their voice's dialogue gain
        if g and s is not None and not follow: by.setdefault(g, []).append(s)
    voice_gain = {g: float(np.clip(TARGET - np.median(s), -MAX_GAIN, MAX_GAIN)) for g, s in by.items() if len(s) >= 5}
    out = {}
    for v, (g, s, peak, _) in lv.items():
        if s is None: gain = 0.0
        else: gain = voice_gain.get(g, float(np.clip(TARGET - s, -MAX_GAIN, MAX_GAIN)))   # a voice with few lines: its own
        out[v] = float(np.round(gain, 1))   # peaks are handled by the limiter in apply()
    return out


def limit(w, sr, ceiling_db=CEILING, look=0.005, release=0.05):
    """Look-ahead peak limiter: a smooth gain curve, never above what keeps every sample under the ceiling.
    The needed gain is spread over +-`look` before each peak (no click) and recovers over `release`."""
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    c = 10 ** (ceiling_db / 20)
    a = np.abs(w).max(1) if w.ndim > 1 else np.abs(w)
    need = np.minimum(1.0, c / np.maximum(a, 1e-12))
    if need.min() >= 1.0: return w
    L, R = max(1, int(sr * look)), max(1, int(sr * release))
    g = minimum_filter1d(need, 2 * L + 1 + R, origin=-(R // 2))   # hold the reduction through the release window
    g = uniform_filter1d(g, L)   # smooth: an average of values that are each <= need here, so still <= need
    g = np.minimum(g, need)
    return w * (g[:, None] if w.ndim > 1 else g)


def apply(job):
    for it in job["items"]:
        w, sr = sf.read(os.path.join(WAV, it["voice"] + ".wav"))
        dst = os.path.join(job["stage"], it["voice"] + ".wav"); os.makedirs(os.path.dirname(dst), exist_ok=True)
        x = limit(w * 10 ** (it["gain"] / 20), sr)
        ch = it.get("channels", 1)   # the game asset's channel count: a mismatch plays silent in game
        if ch > 1 and x.ndim == 1: x = np.repeat(x[:, None], ch, axis=1)
        elif ch == 1 and x.ndim > 1: x = x.mean(1)
        sf.write(dst, np.clip(x, -1, 1), sr, subtype="PCM_16")


if __name__ == "__main__":
    job = json.load(open(sys.argv[2], encoding="utf-8"))
    if sys.argv[1] == "gains": print(json.dumps(gains(job)))
    else: apply(job)
