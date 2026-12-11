"""Measure how clear vs airy/breathy a voice is.

  python clarity.py <wav|folder|glob> [...]            (numpy + soundfile + scipy)
HNR   harmonics-to-noise ratio in dB over voiced frames: clean tone vs hiss. Higher = clearer.
AIR   share of voiced-frame energy above 5 kHz (breath/hiss lives there). Higher = airier.
A folder or glob is reported as the median over its clips.
"""
import glob, os, sys
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

SR = 22050


def measure(path):
    w, sr = sf.read(path, dtype="float32", always_2d=True)
    w = w.mean(axis=1)
    if sr != SR:
        w = resample_poly(w, SR, sr)
    n, hop = int(0.04 * SR), int(0.01 * SR)
    frames = [w[i:i + n] for i in range(0, len(w) - n, hop)]
    rms = np.array([np.sqrt((f ** 2).mean()) for f in frames])
    hnr, air = [], []
    win = np.hanning(n)
    freqs = np.fft.rfftfreq(n, 1 / SR)
    for f, e in zip(frames, rms):
        if e < 0.1 * rms.max():
            continue
        x = f - f.mean()
        c = np.correlate(x, x, "full")[n - 1:]
        lo, hi = int(SR / 500), int(SR / 60)
        r = c[lo:hi].max() / (c[0] + 1e-12)
        if r < 0.45:          # not voiced
            continue
        r = min(r, 0.9999)
        hnr.append(10 * np.log10(r / (1 - r)))
        p = np.abs(np.fft.rfft(x * win)) ** 2
        air.append(p[freqs >= 5000].sum() / (p.sum() + 1e-12))
    return (np.median(hnr) if hnr else float("nan"), np.median(air) * 100 if air else float("nan"))


def files(spec):
    if os.path.isdir(spec):
        return sorted(glob.glob(os.path.join(spec, "**", "*.wav"), recursive=True))
    return sorted(glob.glob(spec)) or [spec]


if __name__ == "__main__":
    print(f"{'HNR dB':>7} {'AIR %':>6}  clips  voice")
    for spec in sys.argv[1:]:
        name, _, spec = spec.rpartition("=") if "=" in spec else ("", "", spec)
        ms = [measure(f) for f in files(spec)]
        h = np.nanmedian([m[0] for m in ms]); a = np.nanmedian([m[1] for m in ms])
        print(f"{h:7.1f} {a:6.2f}  {len(ms):5}  {name or spec}")
