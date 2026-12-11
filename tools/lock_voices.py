"""Lock the casting review's picks in: voices/<name>/reference.wav + voice.json for every picked character.

  python lock_voices.py

Reads review/choices/casting.json (character -> take). Each take comes from a design folder:
  _cast2 (main cast; redesigns mapped by _tarte2/_kalien2 takes.json), _pool (Modan, Barduk), _villains.
voice.json records the description and seed that made the take, so the voice can be remade or adjusted.
Pool voices are handled by npc_voices.py, not here.
"""
import json, os, re, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = os.path.join(ROOT, "voices")
GAURON_S3 = ("An ancient, arrogant Origin Dragon in human form. Deep, booming, resonant bass voice full of contempt and wrath, "
             "commanding and slow. Clear diction, refined British accent. Clean studio recording.")


def load(p):
    return json.load(open(os.path.join(V, p), encoding="utf-8"))


def main():
    picks = json.load(open(os.path.join(ROOT, "review/choices/casting.json"), encoding="utf-8"))["choices"]
    specs = {"_cast2": load("_cast2_spec.json")["candidates"], "_pool": load("_pool_spec.json")["candidates"],
             "_villains": load("_villains/spec.json")["candidates"]}
    remap = {**load("_tarte2/takes.json"), **load("_kalien2/takes.json")}
    folder = lambda who: "_pool" if who in ("Modan", "Barduk") else "_villains" if who in ("Ursula", "Gauron") else "_cast2"
    done = []
    for who, x in picks.items():
        if who.startswith("pool:") or not x["take"].endswith(".wav"): continue
        src_dir = folder(who); take = x["take"][:-4]
        key, seed = re.match(r"(.+)_s(\d+)$", take).groups(); seed = int(seed)
        cand = specs[src_dir].get(key, {})
        desc, text = cand.get("desc"), cand.get("text")
        if take in remap: desc, seed = remap[take]["desc"], remap[take]["seed"]
        if who == "Gauron" and seed == 3: desc = GAURON_S3   # the spec's desc now holds review notes
        if who == "Ursula": desc = desc.split(" (45 lines")[0]
        d = os.path.join(V, re.sub(r"[^a-z0-9]+", "_", who.lower()).strip("_")); os.makedirs(d, exist_ok=True)
        if os.path.exists(os.path.join(d, "voice.json")) and load(os.path.join(d, "voice.json")).get("chosen") != take \
                and who in ("Lute", "Ropie", "Aria", "Castella", "Johnny"):
            continue   # never overwrite the first five, settled before this review
        shutil.copyfile(os.path.join(V, src_dir, "c", x["take"]), os.path.join(d, "reference.wav"))
        json.dump({"character": who, "chosen": take, "seed": seed, "description": desc, "reference_text": text,
                   "model": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", "reference_wav": "reference.wav",
                   "generation": {"engine": "IndexTTS-2.5", "speaker": "reference.wav", "emotion": "korean_line",
                                  "emo_alpha": 0.6, "duration_factor": 1.0}},
                  open(os.path.join(d, "voice.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        done.append(who)
    print(f"lock_voices: {len(done)} voices locked: {', '.join(done)}")


if __name__ == "__main__":
    main()
