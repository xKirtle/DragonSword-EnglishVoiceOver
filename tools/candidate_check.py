"""Check redesign candidates for one character against everyone picked so far, scene partners first.

  uv run python candidate_check.py <character> <candidates folder> [--like <wav>]   (run in C:\\Users\\User\\index-tts)
Picked = settled voices/<name>/reference.wav + the reserve + the takes chosen on the casting page.
Partners = speakers sharing at least 3 dialogues with <character>. --like: also report similarity to a
take the user liked, to keep its character.
"""
import argparse, collections, csv, glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_similarity as vs, clarity

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser(); ap.add_argument("who"); ap.add_argument("folder"); ap.add_argument("--like")
a = ap.parse_args()
m = vs.load_model()
pick = {}
for f in glob.glob(os.path.join(ROOT, "voices", "*", "voice.json")):
    v = json.load(open(f, encoding="utf-8")); pick[v["character"]] = os.path.join(os.path.dirname(f), v["generation"]["speaker"])
for f in glob.glob(os.path.join(ROOT, "voices", "_reserve", "*.wav")):
    pick["reserve:" + os.path.basename(f)[:-4]] = f
chosen = os.path.join(ROOT, "review", "choices", "casting.json")
for k, x in (json.load(open(chosen, encoding="utf-8"))["choices"].items() if os.path.exists(chosen) else []):
    if not k.startswith("pool:") and x["take"].endswith(".wav"):
        pick[k] = os.path.join(ROOT, "voices", "_pool" if k in ("Modan", "Barduk") else "_cast2", "c", x["take"])
pick.pop(a.who, None)
E = {k: vs.embed(m, f) for k, f in pick.items() if os.path.exists(f)}
d = collections.defaultdict(set)
for r in csv.DictReader(open(os.path.join(ROOT, "voiced_lines.csv"), encoding="utf-8-sig")):
    d[r["speaker"]].add(r["dialog"])
partners = [p for p in E if len(d[a.who] & d[p]) >= 3]
like = vs.embed(m, a.like) if a.like else None
print(f"{a.who}: partners {', '.join(f'{p} {len(d[a.who] & d[p])}' for p in sorted(partners, key=lambda p: -len(d[a.who] & d[p])))}")
for f in sorted(glob.glob(os.path.join(a.folder, "*.wav"))):
    e = vs.embed(m, f)
    sc = max(((float(e @ E[p]), p) for p in partners), default=(0, "-"))
    al = max((float(e @ v), k) for k, v in E.items())
    lk = f"  like-liked-take {float(e @ like):.2f}" if like is not None else ""
    print(f"{os.path.basename(f):22} scene-partner worst {sc[0]:.2f} ({sc[1]})  anyone worst {al[0]:.2f} ({al[1]})"
          f"  clarity {clarity.measure(f)[0]:.1f}{lk}")
