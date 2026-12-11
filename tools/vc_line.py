"""Voice-convert original clips (sighs, gasps, 'hmm's) into a character's English voice with IndexTTS-2.5's
semantic-to-mel stage: the source clip's speech features keep its exact timing and delivery, the reference
clip supplies the voice. Used for wordless lines, which have no text to synthesise.

Run inside the IndexTTS environment:
  cd C:\\Users\\User\\index-tts
  uv run python <this file> --jobs vc_jobs.jsonl --out <wav root>
vc_jobs.jsonl: {"voice": "Sound/Voice/.../Dialog_voc_..._Lute", "source": "ko clip.wav", "speaker": "voices/lute/reference.wav",
                "pitch_shift": 0}     # optional semitones applied to the source before conversion
"""
import argparse, json, os, sys, time
import librosa
import numpy as np
import soundfile as sf
import torch
import torchaudio
import torchaudio.functional as AF

sys.path.insert(0, os.getcwd())
from indextts.infer_v2_5 import IndexTTS2  # noqa: E402

GAME_RATE = 44100


def load(path, sr, shift=0.0):
    y, _ = librosa.load(path, sr=sr, mono=True)
    if shift:
        y = librosa.effects.pitch_shift(y, sr=sr, n_steps=shift)
    return torch.from_numpy(y).float().unsqueeze(0)


@torch.no_grad()
def feats(tts, a16):
    inp = tts.extract_features(a16, sampling_rate=16000, return_tensors="pt")
    return tts.get_emb(inp["input_features"].to(tts.device), inp["attention_mask"].to(tts.device))


@torch.no_grad()
def convert(tts, src_path, spk_path, shift=0.0, steps=25, cfg=0.7):
    ref16, ref22 = load(spk_path, 16000)[:, :16000 * 15], load(spk_path, 22050)[:, :22050 * 15]
    ref_mel = tts.mel_fn(ref22.to(tts.device))
    fb = torchaudio.compliance.kaldi.fbank(ref16.to(tts.device), num_mel_bins=80, dither=0, sample_frequency=16000)
    style = tts.campplus_model((fb - fb.mean(0, keepdim=True)).unsqueeze(0))
    lr = tts.s2mel.models["length_regulator"]
    prompt = lr(feats(tts, ref16), ylens=torch.LongTensor([ref_mel.size(2)]).to(tts.device), n_quantizers=3, f0=None)[0]

    src16, src22 = load(src_path, 16000, shift), load(src_path, 22050, shift)
    n_frames = tts.mel_fn(src22.to(tts.device)).size(2)  # keep the source's exact length
    cond = lr(feats(tts, src16), ylens=torch.LongTensor([n_frames]).to(tts.device), n_quantizers=3, f0=None)[0]
    cat = torch.cat([prompt, cond], dim=1)
    mel = tts.s2mel.models["cfm"].inference(cat, torch.LongTensor([cat.size(1)]).to(tts.device),
                                            ref_mel, style, None, steps, inference_cfg_rate=cfg)
    mel = mel[:, :, ref_mel.size(-1):]
    return tts.bigvgan(mel.float()).squeeze().float().cpu(), 22050


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model_dir", default="checkpoints")
    a = ap.parse_args()
    tts = IndexTTS2(cfg_path=os.path.join(a.model_dir, "config.yaml"), model_dir=a.model_dir, use_bf16=True)
    for line in open(a.jobs, encoding="utf-8"):
        if not line.strip():
            continue
        j = json.loads(line); t0 = time.time()
        wav, sr = convert(tts, j["source"], j["speaker"], j.get("pitch_shift", 0.0))
        wav = AF.resample(wav, sr, GAME_RATE)
        wav = wav * min(1.0, 0.89 / (float(wav.abs().max()) or 1.0))
        dst = os.path.join(a.out, j["voice"] + ".wav"); os.makedirs(os.path.dirname(dst), exist_ok=True)
        sf.write(dst, wav.numpy(), GAME_RATE, subtype="PCM_16")
        print(f"[vc_line] {j['voice']}  {len(wav) / GAME_RATE:.2f}s  ({time.time() - t0:.1f}s)", flush=True)


if __name__ == "__main__":
    main()
