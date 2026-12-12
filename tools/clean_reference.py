"""Cleaned-up versions of a voice's reference clip, to pick from in the studio's Casting tab.

  <voicedesign_dir>\\.venv\\Scripts\\python.exe -I tools/clean_reference.py [voice ...]   (default: every main voice)
  ... tools/clean_reference.py --import <voice folder> <audio file> <id> <label> [text]   (e.g. an ElevenLabs design)

CosyVoice copies its reference closely: pitch, bandwidth and how the "s" sounds are rendered (the Qwen3 voice
design makes them sizzle). IndexTTS hid much of that (its Korean emotion guidance pulled every voice lower).
For each voice this writes voices/<voice>/candidates/<id>.wav and lists them in candidates.json:
  original      the reference as it is (kept, so a pick can be undone)
  deess         a de-esser: "s" sounds turned down by up to 6 dB, the rest untouched
  deess_strong  the same, up to 12 dB
  lower_18/28   (voices pitched above PITCH_HIGH Hz) de-essed and 18% / 28% lower, formants with it (Praat)
Each candidate carries its measurements (median pitch, bandwidth, sibilance); the studio makes CosyVoice
takes of each so the voice can be judged by what will actually be in the game.
"""
import json, os, shutil, sys
import numpy as np, soundfile as sf, librosa, parselmouth
from parselmouth.praat import call

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOICES = os.path.join(ROOT, "voices")
SOFT_S = -17.0           # dB: "s" sounds already this soft are not de-essed (Aria: -19)
PITCH_HIGH = 330          # Hz: a median above this sounds childlike or chipmunk-like once CosyVoice copies it
SIB_LO, SIB_HI = 4500, 12000


def measure(w, sr):
    """Median pitch (Hz), bandwidth (Hz holding 99.9% of the energy outside "s" sounds: low = muffled), sibilance (dB of 5-10 kHz in "s" frames
    against 0.3-3 kHz in all speech frames)."""
    S = np.abs(librosa.stft(w, n_fft=2048, hop_length=512)) ** 2
    f = librosa.fft_frequencies(sr=sr, n_fft=2048)
    tot = S.sum(0) + 1e-12; loud = tot > np.percentile(tot, 30)
    band = lambda a, b: S[(f >= a) & (f < b)].sum(0)
    sib = loud & (band(4000, sr / 2) / tot > 0.5)
    ess = 10 * np.log10(band(5000, 10000)[sib].mean() / band(300, 3000)[loud].mean()) if sib.any() else None
    vow = loud & ~sib   # bandwidth of the voiced sound only: the "s" bursts would dominate it otherwise
    cum = np.cumsum(S[:, vow].sum(1)); roll = float(f[np.searchsorted(cum, 0.999 * cum[-1])])
    f0, voiced, _ = librosa.pyin(librosa.resample(w, orig_sr=sr, target_sr=16000), fmin=60, fmax=700, sr=16000, frame_length=1024)
    pitch = float(np.nanmedian(f0[voiced])) if voiced.any() else None
    return {"pitch": round(pitch) if pitch else None, "bandwidth": int(round(roll)), "sibilance": round(float(ess), 1) if ess is not None else None}


def deess(w, sr, max_db):
    """Dynamic EQ: in frames where 4.5-12 kHz rises above its usual level, turn that band down (up to max_db),
    with a smooth edge in frequency and 10 ms smoothing in time, so only the "s"/"sh"/"t" bursts change."""
    n_fft, hop = 1024, 256
    X = librosa.stft(w, n_fft=n_fft, hop_length=hop)
    f = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    P = np.abs(X) ** 2
    sb = (f >= SIB_LO) & (f < SIB_HI)
    lvl = 10 * np.log10(P[sb].sum(0) + 1e-12)
    speech = 10 * np.log10(P[(f >= 300) & (f < 3000)].sum(0) + 1e-12)
    # only where the high band is near or above the voice band: the "s"/"sh"/"t" bursts. Vowels are left alone,
    # so the voice keeps its brightness (an earlier version also dulled vowels: bandwidth 8.4k -> 4.1k)
    red = np.minimum(max_db, np.maximum(0, lvl - speech + 6) * 0.8)
    k = max(1, int(0.01 * sr / hop)); red = np.convolve(red, np.ones(2 * k + 1) / (2 * k + 1), mode="same")
    edge = np.clip((f - (SIB_LO - 1000)) / 1000, 0, 1)[:, None]   # 3.5 kHz -> 4.5 kHz ramp in
    gain = 10 ** (-(red[None, :] * edge) / 20)
    y = librosa.istft(X * gain, hop_length=hop, length=len(w))
    return y.astype("float32")


def lower(w, sr, ratio):
    """Lower the pitch by ratio (0.8 = 20% lower), formants down by half as much (Praat "Change gender"): sounds
    like an older or bigger speaker rather than a slowed-down tape. Duration is kept."""
    snd = parselmouth.Sound(w.astype("float64"), sampling_frequency=sr)
    cur = call(call(snd, "To Pitch", 0.0, 75, 700), "Get quantile", 0, 0, 0.5, "Hertz")
    out = call(snd, "Change gender", 75, 700, ratio ** 0.5, cur * ratio, 1.0, 1.0)
    return out.values[0].astype("float32")


def norm(w):
    return (w * (0.89 / (np.abs(w).max() or 1))).astype("float32")


def candidates_for(d):
    vj = json.load(open(os.path.join(d, "voice.json"), encoding="utf-8"))
    ref = os.path.join(d, vj["reference_wav"])
    out = os.path.join(d, "candidates"); os.makedirs(out, exist_ok=True)
    cf = os.path.join(out, "candidates.json")
    cands = json.load(open(cf, encoding="utf-8")) if os.path.exists(cf) else {}
    if "original" not in cands:   # the reference as first cast; never overwritten, so a pick can be undone
        shutil.copyfile(ref, os.path.join(out, "original.wav"))
    w, sr = sf.read(os.path.join(out, "original.wav"), dtype="float32", always_2d=True); w = w.mean(1)
    made = {"original": ("As cast (Qwen3 voice design)", w)}
    m0 = measure(w, sr)
    if m0["sibilance"] is not None and m0["sibilance"] > SOFT_S:   # already soft "s" sounds: nothing to de-ess
        made["deess"] = ("De-essed: “s” sounds up to 6 dB softer", deess(w, sr, 6))
        made["deess_strong"] = ("De-essed strongly: up to 12 dB", deess(w, sr, 12))
    if m0["pitch"] and m0["pitch"] > PITCH_HIGH:
        for ratio in (0.82, 0.72):
            x = lower(made.get("deess", made["original"])[1], sr, ratio)
            made[f"lower_{round(100 * (1 - ratio))}"] = (f"De-essed and {round(100 * (1 - ratio))}% lower ({m0['pitch']} → {measure(x, sr)['pitch']} Hz)", x)
    for cid, (label, x) in made.items():
        path = os.path.join(out, cid + ".wav")
        if cid != "original": sf.write(path, norm(x), sr, subtype="PCM_16")
        cands[cid] = dict(cands.get(cid, {}), label=label, **measure(x, sr))
    json.dump(cands, open(cf + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(cf + ".tmp", cf)
    return vj["character"], cands


def import_clip(voice, src, cid, label, text=None):
    """Add a clip made elsewhere (an ElevenLabs voice design, any audio format librosa reads) as a candidate of
    voices/<voice>: decoded to 44.1 kHz mono WAV, measured, listed. text: what the clip says, if not the voice's
    reference_text (the studio clones from candidates with the voice's transcript, so they should match)."""
    d = os.path.join(VOICES, voice)
    out = os.path.join(d, "candidates"); os.makedirs(out, exist_ok=True)
    if not os.path.exists(os.path.join(out, "original.wav")):   # keep the as-cast clip before anything replaces it
        vj = json.load(open(os.path.join(d, "voice.json"), encoding="utf-8"))
        shutil.copyfile(os.path.join(d, vj["reference_wav"]), os.path.join(out, "original.wav"))
    w, sr = librosa.load(src, sr=44100, mono=True)
    sf.write(os.path.join(out, cid + ".wav"), norm(w), sr, subtype="PCM_16")
    cf = os.path.join(out, "candidates.json")
    cands = json.load(open(cf, encoding="utf-8")) if os.path.exists(cf) else {}
    cands[cid] = dict(label=label, **({"text": text} if text else {}), **measure(w, sr))
    json.dump(cands, open(cf + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(cf + ".tmp", cf)
    print(f"{voice}: {cid} imported ({label}): {cands[cid]}")


def main():
    if sys.argv[1:2] == ["--import"]:   # --import <voice> <file> <id> <label> [<what the clip says>]
        return import_clip(*sys.argv[2:7])
    want = {a.lower() for a in sys.argv[1:]}
    for name in sorted(os.listdir(VOICES)):
        d = os.path.join(VOICES, name)
        if name.startswith("_") or not os.path.exists(os.path.join(d, "voice.json")) or (want and name not in want):
            continue
        who, c = candidates_for(d)
        print(f"{who:14} " + "  ".join(f"{k}: {v['pitch']}Hz {v['bandwidth'] / 1000:.1f}k s{v['sibilance']}" for k, v in c.items()), flush=True)


if __name__ == "__main__":
    main()
