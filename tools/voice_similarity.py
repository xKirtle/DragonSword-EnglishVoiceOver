"""How alike do two voices sound? Cosine similarity of CAMPPlus speaker embeddings (the speaker-identity
model inside IndexTTS-2.5), averaged over several clips per voice. Pitch alone barely moves it; timbre does.

Run inside the IndexTTS environment:
  cd C:\\Users\\User\\index-tts
  uv run python <this file> --group "Lute=dir_or_glob" --group "Ropie=..." [...]
  uv run python <this file> --gate <candidates folder> [--cast <voices folder>] [--max 0.55]
      scores every candidate WAV against every cast voice (voices/*/reference.wav) and marks
      those too close to someone already cast, or too breathy (clarity below MIN_HNR)
A group is one voice: a folder of WAVs, a glob, or a single WAV.
Reading the numbers (calibrated by the 'real people' baseline the caller passes in):
  same voice, different lines   high (≈0.7–0.9)
  different real people         low  (≈0.0–0.4)
"""
import argparse, glob, os
import librosa
import numpy as np
import torch
import torchaudio

CKPT = os.path.join("checkpoints", "hf_cache", "campplus_cn_common.bin")


def load_model():
    from indextts.s2mel.modules.campplus.DTDNN import CAMPPlus
    m = CAMPPlus(feat_dim=80, embedding_size=192)
    m.load_state_dict(torch.load(CKPT, map_location="cpu"))
    return m.eval().cuda()


@torch.no_grad()
def embed(model, path):
    y, _ = librosa.load(path, sr=16000, mono=True)
    x = torch.from_numpy(y).float().unsqueeze(0)
    f = torchaudio.compliance.kaldi.fbank(x, num_mel_bins=80, dither=0, sample_frequency=16000)
    e = model((f - f.mean(0, keepdim=True)).unsqueeze(0).cuda())[0].cpu().numpy()
    return e / np.linalg.norm(e)


def files(spec):
    if os.path.isdir(spec):
        return sorted(glob.glob(os.path.join(spec, "**", "*.wav"), recursive=True))
    return sorted(glob.glob(spec)) or [spec]


MIN_HNR = 6.0   # clarity floor in dB (tools/clarity.py): the user's "very clear" reserved voice measured 6.7,
                # real recordings 6.7; voices the user found airy measured 3.6-5.4 (and IndexTTS lowers it ~0.5-1 dB)
GATE_MAX = 0.55  # designed voices of different characters measured 0.33-0.47 when distinct; same-description seeds 0.76-0.89


def gate(model, cand_dir, cast_dir, limit):
    cast = {os.path.basename(os.path.dirname(f)): embed(model, f)
            for f in sorted(glob.glob(os.path.join(cast_dir, "*", "reference.wav")))}
    # voices held in reserve for characters not cast yet count as taken too
    cast.update({"reserve:" + os.path.splitext(os.path.basename(f))[0]: embed(model, f)
                 for f in sorted(glob.glob(os.path.join(cast_dir, "_reserve", "*.wav")))})
    print(f"cast voices: {', '.join(cast)}   (limit {limit})")
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import clarity
    for f in files(cand_dir):
        e = embed(model, f)
        sims = sorted(((float(e @ v), n) for n, v in cast.items()), reverse=True)
        top = sims[0] if sims else (0.0, "-")
        hnr = clarity.measure(f)[0]
        verdict = "TOO CLOSE" if top[0] > limit else ("AIRY     " if hnr < MIN_HNR else "PASS     ")
        print(f"{verdict}  max {top[0]:.2f} ({top[1]})  clarity {hnr:4.1f} dB  {os.path.basename(f)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", action="append", help="Name=folder|glob|wav")
    ap.add_argument("--gate", help="folder of candidate WAVs to check against the cast")
    ap.add_argument("--cast", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "voices"))
    ap.add_argument("--max", type=float, default=GATE_MAX)
    a = ap.parse_args()
    model = load_model()
    if a.gate:
        return gate(model, a.gate, a.cast, a.max)
    names, vecs, within = [], [], []
    for g in a.group:
        name, spec = g.split("=", 1)
        es = [embed(model, f) for f in files(spec)]
        assert es, f"no WAVs for {name}"
        m = np.mean(es, axis=0); vecs.append(m / np.linalg.norm(m)); names.append(name)
        sims = [float(es[i] @ es[j]) for i in range(len(es)) for j in range(i + 1, len(es))]
        within.append((len(es), np.mean(sims) if sims else float("nan")))
    w = max(len(n) for n in names)
    print(" " * (w + 2) + "  ".join(f"{n[:6]:>6}" for n in names) + "   clips  self-consistency")
    for i, n in enumerate(names):
        row = "  ".join("  ----" if i == j else f"{vecs[i] @ vecs[j]:6.2f}" for j in range(len(names)))
        print(f"{n:<{w}}  {row}   {within[i][0]:5}  {within[i][1]:.2f}")


if __name__ == "__main__":
    main()
