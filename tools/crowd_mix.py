"""Layer several voices saying the same line into one crowd clip.

  python crowd_mix.py <out.wav> <part.wav> [<part.wav> ...]      (numpy, soundfile, librosa)

A part named ..__p<N>.wav is phrase N of the line: each phrase is aligned on its own and the phrases are
joined with a GAP, so the voices stay together through the whole line, not just at its start and end.
Parts without __p<N> are one phrase.
Per phrase: each part is trimmed to its speech, a part far longer than the others (a runaway generation)
is dropped, the rest are time-stretched to a common length, and each starts up to MAX_OFFSET late at a
random level, so it sounds like a crowd and not a choir. Seeded by the output name: a rebuild gives the
same mix.
"""
import hashlib, os, re, sys
import numpy as np, soundfile as sf, librosa

MAX_OFFSET = float(os.environ.get("CROWD_MAX_OFFSET", 0.05))   # seconds
LEVELS = (0.6, 1.0)    # random gain range per voice
RUNAWAY = 1.5          # a part longer than this x the median is dropped
GAP = 0.25             # seconds between phrases
PEAK = 0.89


def speech(w, sr):
    """Cut leading and trailing silence."""
    a = np.abs(w); n = int(sr * .05)
    env = np.convolve(a, np.ones(n) / n, "same")
    on = np.where(env > 0.02 * a.max())[0]
    return w[max(on[0] - n, 0):on[-1] + n] if len(on) else w


def layer(parts, rng):
    clips, sr = [], None
    for p in parts:
        w, s = sf.read(p, dtype="float32", always_2d=True)
        if sr is None: sr = s
        assert s == sr, f"{p}: sample rate {s} != {sr}"
        w = w.mean(1)
        clips.append((p, speech(w / (np.abs(w).max() or 1), sr)))
    med = float(np.median([len(c) for _, c in clips]))
    keep = [c for p, c in clips if len(c) <= RUNAWAY * med]
    for p, c in clips:
        if len(c) > RUNAWAY * med: print(f"crowd_mix: dropped {p} ({len(c) / sr:.1f}s, median {med / sr:.1f}s)")
    target = float(np.median([len(c) for c in keep]))
    tracks = []
    for c in keep:
        c = librosa.effects.time_stretch(c, rate=len(c) / target)
        tracks.append(np.concatenate([np.zeros(int(rng.uniform(0, MAX_OFFSET) * sr), np.float32), c * rng.uniform(*LEVELS)]))
    y = np.zeros(max(map(len, tracks)), np.float32)
    for t in tracks: y[:len(t)] += t
    return y, sr, len(keep)


def mix(out, parts):
    rng = np.random.default_rng(int(hashlib.sha1(out.encode()).hexdigest()[:8], 16))
    phrases = {}
    for p in parts:
        m = re.search(r"__p(\d+)\.wav$", p)
        phrases.setdefault(int(m.group(1)) if m else 0, []).append(p)
    ys, counts = [], []
    for i in sorted(phrases):
        y, sr, n = layer(phrases[i], rng)
        ys += [y / (np.abs(y).max() or 1), np.zeros(int(GAP * sr), np.float32)]; counts.append(n)
    y = np.concatenate(ys[:-1])
    sf.write(out, y * PEAK, sr, subtype="PCM_16")
    return counts


if __name__ == "__main__":
    print(f"crowd_mix: voices per phrase {mix(sys.argv[1], sys.argv[2:])} -> {sys.argv[1]}")
