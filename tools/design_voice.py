"""Design synthetic character voices with Qwen3-TTS VoiceDesign, to use as IndexTTS reference clips.

Run with the voice-design environment:
  <voicedesign_dir>\\.venv\\Scripts\\python.exe design_voice.py --spec spec.json --out DIR

spec.json: {"text": "line every candidate speaks",
            "candidates": {"name": "voice description", ...},   # or {"name": {"desc": "...", "text": "own line"}}
            "seeds": [1, 2]}            # optional: several takes per description
Writes DIR/<name>_s<seed>.wav (44.1 kHz mono 16-bit). A designed voice belongs to no real person,
so it is safe to publish; keep the description + seed so the voice can be regenerated.
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402  (config.local.json)
import numpy as np
import soundfile as sf
import torch
import torchaudio.functional as AF
from qwen_tts import Qwen3TTSModel

MODEL = os.path.join(config.get("voicedesign_dir"), "models", "VoiceDesign")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    spec = json.load(open(a.spec, encoding="utf-8"))
    os.makedirs(a.out, exist_ok=True)
    model = Qwen3TTSModel.from_pretrained(MODEL, device_map="cuda:0", dtype=torch.bfloat16, attn_implementation="sdpa")
    for name, desc in spec["candidates"].items():
        text = spec.get("text")
        if isinstance(desc, dict):
            desc, text = desc["desc"], desc.get("text", text)
        for seed in spec.get("seeds", [1]):
            path = os.path.join(a.out, f"{name}_s{seed}.wav")
            if os.path.exists(path):
                continue
            torch.manual_seed(seed)
            wavs, sr = model.generate_voice_design(text=text, instruct=desc, language="English")
            w = torch.from_numpy(np.asarray(wavs[0], dtype=np.float32))
            w = AF.resample(w, sr, 44100)
            w = w * min(1.0, 0.89 / float(w.abs().max() or 1))
            sf.write(path, w.numpy(), 44100, subtype="PCM_16")
            print(f"[design_voice] {path}  {len(w) / 44100:.1f}s", flush=True)


if __name__ == "__main__":
    main()
