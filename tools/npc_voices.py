"""Give every minor NPC on a pool voice its own variant of that voice.

  python npc_voices.py        (the voice-design venv: numpy, soundfile, librosa)

Reads the picks from the casting review (review/choices/casting.json: the take per pool voice;
review/choices/npc_pool.json: the voice per speaker) and writes:
  voices/pool/<X>/reference.wav   the picked take of each pool voice
  voices/npc_pool.json            the speaker choices, kept in git
  voices/npc_variants.json        each pool speaker's pitch shift and pace; an entry, once made, never changes
  voices/_npc/<speaker>/          the shifted reference + voice.json, which vo_batch loads like any voice

The shift resamples the reference (pitch and timbre move together) before IndexTTS clones it; ±2
semitones measured 0.54-0.61 alike, against 0.92 for the same voice unshifted. Within one pool the
speakers with the most lines get the most different settings.
"""
import json, os, re, shutil
import numpy as np, soundfile as sf, librosa

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = os.path.join(ROOT, "voices")
SHIFTS = [0, 2, -2, 1, -1, 1.5, -1.5, 0.5, -0.5]   # semitones
PACES = [1.0, 0.95, 1.05, 0.92, 1.08]               # IndexTTS duration_factor (<1 = faster)


def load(path):
    return json.load(open(path, encoding="utf-8"))


def save(obj, path):
    json.dump(obj, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_") or "unknown_" + str(sum(map(ord, s)))


def main():
    picks = load(os.path.join(ROOT, "review/choices/casting.json"))["choices"]
    spk = load(os.path.join(ROOT, "review/choices/npc_pool.json"))["choices"]
    npc = load(os.path.join(V, "npc_pool.json"))
    for k, v in spk.items():
        npc.setdefault(k, {})["voice"] = v
    save(npc, os.path.join(V, "npc_pool.json"))

    for k, x in picks.items():
        if k.startswith("pool:"):
            d = os.path.join(V, "pool", k[5:]); os.makedirs(d, exist_ok=True)
            shutil.copyfile(os.path.join(V, "_pool", "c", x["take"]), os.path.join(d, "reference.wav"))
            save({"pool": k[5:], "take": x["take"]}, os.path.join(d, "take.json"))

    vf = os.path.join(V, "npc_variants.json")
    var = load(vf) if os.path.exists(vf) else {}
    byp = {}
    for s, v in npc.items():
        if v["voice"].startswith("pool:"): byp.setdefault(v["voice"][5:], []).append(s)
    for pool, ss in byp.items():
        used = [i for i, s in enumerate(ss) if var.get(s, {}).get("pool") == pool]
        n = max([var[ss[i]]["slot"] for i in used], default=-1) + 1
        for s in sorted(ss, key=lambda s: -npc[s].get("lines", 0)):
            if var.get(s, {}).get("pool") != pool:
                var[s] = {"pool": pool, "slot": n, "semitones": SHIFTS[n % len(SHIFTS)], "pace": PACES[n % len(PACES)]}
                n += 1
    save(var, vf)

    # what each pool reference says (its design text; Whisper-checked 2026-12-11): CosyVoice clones from it
    said = {k: c["text"] for k, c in json.load(open(os.path.join(V, "_pool_spec.json"), encoding="utf-8"))["candidates"].items()}
    out = os.path.join(V, "_npc")
    if os.path.isdir(out): shutil.rmtree(out)
    for s, x in var.items():
        if npc.get(s, {}).get("voice") != "pool:" + x["pool"]: continue   # speaker moved to another voice
        w, sr = sf.read(os.path.join(V, "pool", x["pool"], "reference.wav"), dtype="float32", always_2d=True)
        w = w.mean(1)
        if x["semitones"]:   # play the reference faster/slower: shifts pitch and formants together
            w = librosa.resample(w, orig_sr=int(round(sr * 2 ** (x["semitones"] / 12))), target_sr=sr)
        d = os.path.join(out, slug(s)); os.makedirs(d)
        sf.write(os.path.join(d, "reference.wav"), w, sr, subtype="PCM_16")
        save({"character": s, "variant_of": x["pool"], "semitones": x["semitones"], "reference_text": said.get(x["pool"]),
              "generation": {"engine": "CosyVoice-3", "speaker": "reference.wav", "emotion": "korean_line",
                             "emo_alpha": 0.6, "duration_factor": x["pace"]}}, os.path.join(d, "voice.json"))
    print(f"npc_voices: {sum(len(v) for v in byp.values())} pool speakers on {len(byp)} pool voices -> voices/_npc/")


if __name__ == "__main__":
    main()
