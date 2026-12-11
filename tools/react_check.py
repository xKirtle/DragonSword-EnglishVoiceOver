"""Score short reaction clips so bad takes are caught without listening.

  python react_check.py <wav> [<wav> ...]          (numpy + soundfile; e.g. the voice-design venv)
Prints, per clip: bursts (separate sounds), voiced (share of the audible part with a clear pitch),
attack (how fast it reaches full loudness) and a verdict for an exhale such as "Haah...".
A good exhale is ONE burst and short (calibration in exhale_ok).
"""
import sys
import numpy as np
import soundfile as sf

HOP = 0.02


def analyse(path):
    w, sr = sf.read(path, dtype="float32", always_2d=True)
    w = w.mean(axis=1); hop = int(sr * HOP)
    frames = w[: len(w) // hop * hop].reshape(-1, hop)
    e = np.sqrt((frames ** 2).mean(axis=1))
    if not len(e) or e.max() == 0:
        return dict(bursts=0, voiced=0.0, attack=0.0, dur=len(w) / sr)
    on = e > 0.2 * e.max()
    # merge gaps shorter than 100 ms, drop blips shorter than 60 ms
    segs, start, gap = [], None, 0
    for i, v in enumerate(on):
        if v:
            if start is None: start = i
            gap = 0
        elif start is not None:
            gap += 1
            if gap > 5:
                if i - gap - start + 1 >= 3: segs.append((start, i - gap))
                start, gap = None, 0
    if start is not None and len(on) - start >= 3: segs.append((start, len(on) - 1))
    # voicing: normalised autocorrelation peak in the 70-500 Hz pitch range, over 40 ms windows
    voiced = []
    for i in np.where(on)[0]:
        x = w[i * hop: i * hop + 2 * hop]
        if len(x) < 2 * hop: continue
        x = x - x.mean(); c = np.correlate(x, x, "full")[len(x) - 1:]
        lo, hi = int(sr / 500), int(sr / 70)
        voiced.append(c[lo:hi].max() / (c[0] + 1e-9) > 0.5)
    pk = int(e.argmax()); first = int(np.argmax(on))
    attack = (pk - first) * HOP
    return dict(bursts=len(segs), voiced=float(np.mean(voiced)) if voiced else 0.0, attack=attack, dur=len(w) / sr)


def exhale_ok(m):
    # calibrated on the approved Lute sigh (1 burst, 1.2 s) vs the rejected "Heh... Hah!" takes (2 bursts, 1.3-2.2 s);
    # the voiced share did not separate them, so it is reported but not used
    return m["bursts"] == 1 and m["dur"] <= 1.8


if __name__ == "__main__":
    for f in sys.argv[1:]:
        m = analyse(f)
        print(f"{'OK ' if exhale_ok(m) else 'BAD'}  bursts {m['bursts']}  voiced {m['voiced']:.2f}  attack {m['attack']:.2f}s  {m['dur']:.2f}s  {f}")
