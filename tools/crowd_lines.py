"""Voice the crowd lines: speakers set to "crowd" in voices/npc_pool.json (e.g. "Everyone").

  <voicedesign_dir>\\.venv\\Scripts\\python.exe crowd_lines.py [--force]

Each line is shouted by the CROWD people below, made fresh by the voice designer from a description (a crowd
is anonymous, so no cast voice; the description is what makes them roar rather than speak). The text is
split into phrases, each person shouts each phrase in TAKES takes, and crowd_mix.py lines them up syllable
by syllable into work/wav/<asset>.wav, ready for vo_batch's encode step.
voices/crowd_lines.json can give a line's spoken phrases (drawn-out vowels, respellings) or "(keep Korean)"; else they come
from the subtitle, with "live" respelled "liv" so it is not read as in "live music".
"""
import argparse, csv, hashlib, json, os, re, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import crowd_mix
import config  # noqa: E402  (config.local.json)

VD = config.get("voicedesign_dir")
WORK = os.path.join(ROOT, "work")
TAKES = [1, 2]
CROWD = {"manA": "A young man in his 20s", "manB": "A burly, deep-voiced man in his 40s",
         "manC": "A wiry middle-aged man with a rough voice", "manD": "An old man in his 60s, hoarse",
         "womA": "A young woman in her 20s", "womB": "A strong-voiced woman in her 30s",
         "womC": "A middle-aged woman, loud and brassy", "boy": "A teenage boy about 15"}
MOOD = (" in a crowd at a victory celebration, SHOUTING at the top of their lungs, roaring with joy, ecstatic,"
        " triumphant, cheering and pumping a fist. Very loud, full-throated, drawn-out vowels. Clean studio recording.")


def phrases(text):
    t = re.sub(r"\blive\b", "liv", " ".join(text.split()), flags=re.I)
    return [s for s in re.split(r"(?<=[!?.])\s+", t) if s]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--force", action="store_true"); a = ap.parse_args()
    npc = json.load(open(os.path.join(ROOT, "voices", "npc_pool.json"), encoding="utf-8"))
    crowd = {s for s, v in npc.items() if v.get("voice") == "crowd"}
    of = os.path.join(ROOT, "voices", "crowd_lines.json")
    override = json.load(open(of, encoding="utf-8")) if os.path.exists(of) else {}
    rows = [r for r in csv.DictReader(open(os.path.join(ROOT, "voiced_lines.csv"), encoding="utf-8-sig")) if r["speaker"] in crowd]
    for r in rows:
        voice = r["voice"].removeprefix("DS/Content/"); name = voice.split("/")[-1]
        out = os.path.join(WORK, "wav", voice + ".wav"); side = out[:-4] + ".json"
        if override.get(name) == "(keep Korean)":   # e.g. a wordless cheer the Korean crowd does best
            for f in (out, side):
                if os.path.exists(f): os.remove(f)
            print(f"crowd_lines: {name} keeps the Korean audio"); continue
        ph = override.get(name) or phrases(r["en"])
        h = hashlib.sha1(json.dumps([ph, CROWD, MOOD, TAKES, crowd_mix.MAX_OFFSET]).encode()).hexdigest()[:16]
        if not a.force and os.path.exists(out) and os.path.exists(side) and json.load(open(side)).get("hash") == h:
            print(f"crowd_lines: {name} up to date"); continue
        d = os.path.join(WORK, "crowd", name, h); spec = os.path.join(d, "spec.json")   # per hash: design_voice skips takes already there
        os.makedirs(d, exist_ok=True)
        json.dump({"seeds": TAKES, "candidates": {f"{k}__p{i}": {"desc": who + MOOD, "text": t}
                   for k, who in CROWD.items() for i, t in enumerate(ph)}}, open(spec, "w", encoding="utf-8"), indent=1)
        subprocess.run([os.path.join(VD, ".venv", "Scripts", "python.exe"), os.path.join(ROOT, "tools", "design_voice.py"),
                        "--spec", spec, "--out", os.path.join(d, "c")], cwd=VD, check=True)
        parts = []
        for f in os.listdir(os.path.join(d, "c")):   # <who>__p<i>_s<seed>.wav -> <name>__<who>__p<i>__t<seed>.wav
            m = re.match(r"(.+__p\d+)_s(\d+)\.wav$", f)
            if m:
                parts.append(os.path.join(d, "parts", f"{name}__{m.group(1)}__t{m.group(2)}.wav"))
                os.makedirs(os.path.dirname(parts[-1]), exist_ok=True); shutil.copyfile(os.path.join(d, "c", f), parts[-1])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        n = crowd_mix.mix(out, parts)
        json.dump({"hash": h, "text": r["en"], "speaker": r["speaker"], "crowd": ph, "voices_per_phrase": n}, open(side, "w"))
        print(f"crowd_lines: {name} {ph} voices per phrase {n}")


if __name__ == "__main__":
    main()
