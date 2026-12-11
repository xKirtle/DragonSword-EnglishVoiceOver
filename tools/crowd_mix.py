"""Layer several voices saying the same line into one crowd clip.

  python crowd_mix.py <out.wav> <part.wav> [<part.wav> ...]      (numpy, soundfile, librosa)

A part named ..__<voice>__p<N>[__t<K>].wav is take K of phrase N of the line: each phrase is aligned on its own and the phrases are
joined with a GAP, so the voices stay together through the whole line, not just at its start and end.
Parts without __p<N> are one phrase.
Per phrase: each part is trimmed to its speech, a part far longer than the others (a runaway generation)
is dropped, the rest are time-stretched to a common length, and each starts up to MAX_OFFSET late at a
random level, so it sounds like a crowd and not a choir. Seeded by the output name: a rebuild gives the
same mix.
"""
import hashlib, os, re, sys
import numpy as np, soundfile as sf, librosa

MAX_OFFSET = float(os.environ.get("CROWD_MAX_OFFSET", 0.4))   # seconds: people join in a moment apart
LEVELS = (0.6, 1.0)    # random gain range per voice
RUNAWAY = 1.5          # a part longer than this x the median, or shorter than median / this, is dropped
GAP = 0.25             # seconds between phrases
PEAK = 0.89


def speech(w, sr):
    """Cut leading and trailing silence."""
    a = np.abs(w); n = int(sr * .05)
    env = np.convolve(a, np.ones(n) / n, "same")
    on = np.where(env > 0.02 * a.max())[0]
    return w[max(on[0] - n, 0):on[-1] + n] if len(on) else w


N_FFT, HOP = 2048, 256
MAX_RATE = 3.0         # the warp may not speed up or slow down a stretch of speech more than this


def feats(w, sr):
    m = librosa.feature.mfcc(y=w, sr=sr, n_mfcc=20, n_fft=N_FFT, hop_length=HOP)[1:]   # drop loudness (c0)
    return (m - m.mean(1, keepdims=True)) / (m.std(1, keepdims=True) + 1e-6)          # normalise away the voice


def warp_to(src, ref, sr):
    """Time-warp src so each of its sounds lands where the same sound is in ref (DTW on MFCCs), keeping pitch."""
    _, path = librosa.sequence.dtw(X=feats(ref, sr), Y=feats(src, sr), metric="cosine")
    path = path[::-1]                                     # (ref frame, src frame), in time order
    n_ref = 1 + len(ref) // HOP
    t = np.zeros(n_ref)
    for i in range(n_ref):                                # src position for every ref frame: mean of its matches
        m = path[path[:, 0] == min(i, path[-1, 0]), 1]
        t[i] = m.mean() if len(m) else t[i - 1]
    k = 9; t = np.convolve(np.pad(t, k // 2, mode="edge"), np.ones(k) / k, "valid")   # smooth over ~0.1 s
    for i in range(1, len(t)):                            # monotone, with a bounded rate
        t[i] = np.clip(t[i], t[i - 1] + 1 / MAX_RATE, t[i - 1] + MAX_RATE)
    S = librosa.stft(src, n_fft=N_FFT, hop_length=HOP)
    t = np.clip(t, 0, S.shape[1] - 2)
    # phase vocoder with a variable read position (librosa's own only takes a fixed rate)
    phi = np.linspace(0, np.pi * HOP, S.shape[0])
    acc = np.angle(S[:, 0]); out = np.empty((S.shape[0], len(t)), complex)
    for j, s in enumerate(t):
        a, f = int(s), s - int(s)
        mag = (1 - f) * np.abs(S[:, a]) + f * np.abs(S[:, a + 1])
        out[:, j] = mag * np.exp(1j * acc)
        dp = np.angle(S[:, a + 1]) - np.angle(S[:, a]) - phi
        acc += phi + (dp - 2 * np.pi * np.round(dp / (2 * np.pi)))
    return librosa.istft(out, hop_length=HOP, n_fft=N_FFT, length=len(ref)).astype(np.float32)


def cost(a, b, sr):
    """How different two takes sound once their timing is lined up (mean DTW step cost)."""
    D, path = librosa.sequence.dtw(X=feats(a, sr), Y=feats(b, sr), metric="cosine")
    return D[-1, -1] / len(path)


def layer(parts, rng):
    clips, sr = [], None
    for p in parts:
        w, s = sf.read(p, dtype="float32", always_2d=True)
        if sr is None: sr = s
        assert s == sr, f"{p}: sample rate {s} != {sr}"
        w = w.mean(1)
        clips.append((voice_of(p), p, speech(w / (np.abs(w).max() or 1), sr)))
    med = float(np.median([len(c) for _, _, c in clips]))
    ok = lambda c: med / RUNAWAY <= len(c) <= RUNAWAY * med   # far longer: runaway; far shorter: rushed or cut off
    for _, p, c in clips:
        if not ok(c): print(f"crowd_mix: dropped {p} ({len(c) / sr:.1f}s, median {med / sr:.1f}s)")
    clips = [x for x in clips if ok(x[2])]
    # A slip (a dropped syllable, a misread word) is one take's quirk, so the lead is the take that sounds
    # most like the other voices' takes, and each voice keeps its take closest to the lead.
    C = {}
    for i in range(len(clips)):
        for j in range(i + 1, len(clips)):
            C[i, j] = C[j, i] = cost(clips[i][2], clips[j][2], sr)
    li = min(range(len(clips)), key=lambda i: np.median([C[i, j] for j in range(len(clips)) if clips[j][0] != clips[i][0]] or [0]))
    lead = clips[li][2]
    best = {}
    for i, (v, p, c) in enumerate(clips):
        d = 0 if i == li else C[i, li]
        if v not in best or d < best[v][0]: best[v] = (d, p, c)
    keep = [c for _, _, c in best.values()]
    print(f"crowd_mix: lead {os.path.basename(clips[li][1])}; " + ", ".join(f"{v} {d:.2f}" for v, (d, _, _) in sorted(best.items())))
    tracks = []
    for c in keep:
        c = c if c is lead else warp_to(c, lead, sr)
        tracks.append(np.concatenate([np.zeros(int(rng.uniform(0, MAX_OFFSET) * sr), np.float32), c * rng.uniform(*LEVELS)]))
    y = np.zeros(max(map(len, tracks)), np.float32)
    for t in tracks: y[:len(t)] += t
    return y, sr, len(keep)


def voice_of(p):
    """<line>__<voice>[__p<N>][__t<K>].wav -> <voice>"""
    b = os.path.basename(p)[:-4].split("__")
    return b[1] if len(b) > 1 else b[0]


def mix(out, parts):
    rng = np.random.default_rng(int(hashlib.sha1(out.encode()).hexdigest()[:8], 16))
    phrases = {}
    for p in parts:
        m = re.search(r"__p(\d+)(?:__t\d+)?\.wav$", p)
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
