"""Layer several voices saying the same line into one crowd clip.

  python crowd_mix.py <out.wav> <part.wav> [<part.wav> ...]      (numpy + soundfile)
Each part starts up to MAX_OFFSET late and gets a random level, so the result sounds like a crowd
shouting together, not a choir in sync. Seeded by the output name, so a rebuild gives the same mix.
"""
import hashlib, sys
import numpy as np, soundfile as sf

MAX_OFFSET = 0.15      # seconds
LEVELS = (0.55, 1.0)   # random gain range per voice
PEAK = 0.89


def mix(out, parts):
    rng = np.random.default_rng(int(hashlib.sha1(out.encode()).hexdigest()[:8], 16))
    tracks, sr = [], None
    for p in parts:
        w, s = sf.read(p, dtype="float32", always_2d=True)
        if sr is None: sr = s
        assert s == sr, f"{p}: sample rate {s} != {sr}"
        w = w.mean(1) / (np.abs(w).max() or 1)
        tracks.append(np.concatenate([np.zeros(int(rng.uniform(0, MAX_OFFSET) * sr), np.float32), w * rng.uniform(*LEVELS)]))
    y = np.zeros(max(map(len, tracks)), np.float32)
    for t in tracks: y[:len(t)] += t
    sf.write(out, y * (PEAK / (np.abs(y).max() or 1)), sr, subtype="PCM_16")


if __name__ == "__main__":
    mix(sys.argv[1], sys.argv[2:])
