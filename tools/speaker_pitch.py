"""Median voice pitch of each minor speaker's Korean clips (up to 4 clips each) -> work/speaker_pitch.json.
Run with an environment that has numpy + soundfile (the voice-design venv)."""
import csv, json, os, sys
import numpy as np, soundfile as sf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); sys.argv = sys.argv[:1]
import vo_batch as vb

cast = {x["name"] for x in json.load(open(vb.p(vb.ROOT, "voices", "cast.json"), encoding="utf-8"))}
rows = [dict(r, voice=r["voice"].removeprefix("DS/Content/")) for r in csv.DictReader(open(vb.p(vb.ROOT, "voiced_lines.csv"), encoding="utf-8-sig"))]
pick = {}
for r in sorted(rows, key=lambda r: -float(r["ko_seconds"] or 0)):
    if r["speaker"] not in cast and vb.has_words(vb.clean_text(r["en"])) and len(pick.setdefault(r["speaker"], [])) < 4:
        pick[r["speaker"]].append(r)
lines = [l for ls in pick.values() for l in ls]
vb.extract(lines); vb.decode(lines)

def f0(path):
    w, sr = sf.read(path, always_2d=True); w = w.mean(1); out = []
    for i in range(0, len(w) - 2048, 1024):
        x = w[i:i + 2048]
        if np.sqrt((x ** 2).mean()) < 0.02: continue
        c = np.correlate(x, x, "full")[2047:]; lo, hi = int(sr / 500), int(sr / 60); k = lo + np.argmax(c[lo:hi])
        if c[k] > 0.3 * c[0]: out.append(sr / k)
    return out

res = {s: round(float(np.median(sum((f0(vb.p(vb.WORK, "ko", l["voice"] + ".wav")) for l in ls), []) or [0])))
       for s, ls in pick.items()}
json.dump(res, open(vb.p(vb.WORK, "speaker_pitch.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("; ".join(f"{s} {hz}" for s, hz in sorted(res.items(), key=lambda x: x[1])))
