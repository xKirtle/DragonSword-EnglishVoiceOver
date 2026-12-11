"""Regenerate the lines flagged in the line browser: several takes each, keep the one Whisper hears best.

  python -I tools/fix_lines.py                  every line with a tag, unless fixed since its flag was last changed
  python -I tools/fix_lines.py --again          redo every tagged line
  python -I tools/fix_lines.py --takes 6        more takes per line (default 4)

Flags come from review/choices/line_notes.json (saved by review/lines/); a note without a tag is only a
comment. Set the wording or emotion in voices/spoken_text.csv first if a line needs it (the subtitle is
unchanged); lines tagged "Pace" get pauses written in automatically. For each line:
  - TAKES takes are generated (two workers share the GPU)
  - Whisper scores them: fewest wrong words, then pauses where the text has sentence breaks ("!", "?", "."
    mid-line), then length closest to the Korean line
  - the best is pinned in work/wav (vo_batch keeps pinned takes until the line's text changes) and the
    line is listed in work/fixed_lines.json, which the line browser shows as "regenerated"
With --pack, run_fast.py --rescan then regenerates any other changed lines, encodes, grafts and packs;
without it only the line browser is refreshed (faster while reviewing).
"""
import argparse, csv, json, os, re, shutil, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import vo_batch as vb
from run_all import DONE, log

NOTES = os.path.join(ROOT, "review", "choices", "line_notes.json")
FIXED = os.path.join(ROOT, "work", "fixed_lines.json")
FIX = os.path.join(ROOT, "work", "fix")
VD_PY = vb.VOICEDESIGN_PY


def breaks(t):
    """Sentence breaks inside a line: '!', '?' or '.' followed by more words."""
    return len(re.findall(r"[.!?]+\s+(?=\S*[A-Za-z])", t.replace("|", " ").strip()))


def pauses(t):
    """'One month! Just try...' -> 'One month! ... Just try...', 'You. Join' -> 'You... Join'."""
    t = re.sub(r"(?<!\.)([!?])\s+(?=[A-Za-z\"'])", r"\1 ... ", t)
    return re.sub(r"(?<![.\s])\.\s+(?=[A-Z])", "... ", t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--again", action="store_true")
    ap.add_argument("--takes", type=int, default=4)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--pack", action="store_true", help="encode and pack afterwards (else only refresh the line browser)")
    a = ap.parse_args()
    notes = json.load(open(NOTES, encoding="utf-8"))["choices"].get("notes", {})
    fixed = json.load(open(FIXED, encoding="utf-8")) if os.path.exists(FIXED) else {}
    # a line needs fixing when it has a tag (a note alone is a comment) and was not fixed since that flag was set
    flag = lambda v: {"tags": sorted(notes[v].get("tags", [])), "note": notes[v].get("note", "")}
    want = {v for v, n in notes.items() if n.get("tags") and (a.again or fixed.get(v, {}).get("flag") != flag(v))}
    # "Pace" lines: write pauses at sentence breaks into voices/spoken_text.csv (kept, so the pick stays pinned)
    sp_file = os.path.join(ROOT, "voices", "spoken_text.csv")
    spoken = {r["voice"] for r in csv.DictReader(open(sp_file, encoding="utf-8"))} if os.path.exists(sp_file) else set()
    class A: quest = None; speaker = None; wordless_only = False
    voices = vb.load_voices()
    pace = [l for l in vb.select(A, voices)[0] if l["voice"] in want and "Pace" in notes[l["voice"]]["tags"]
            and l["voice"] not in spoken and pauses(l["text"]) != l["text"]]
    if pace:
        with open(sp_file, "a", encoding="utf-8", newline="") as f:
            for l in pace:
                csv.writer(f).writerow([l["voice"], pauses(l["text"]), "", "", "auto (fix_lines): pauses at sentence breaks, flagged Pace", "", ""])
        log(f"fix_lines: pauses written into the spoken text of {len(pace)} Pace lines")
    lines = [l for l in vb.select(A, voices)[0] if l["voice"] in want and not l.get("crowd")]
    if not lines:
        return print("fix_lines: no flagged lines to fix")
    log(f"fix_lines: {len(lines)} flagged lines, {a.takes} takes each")
    vb.extract(lines); lines = [l for l in lines if l["voice"] not in vb.MISSING]; vb.decode(lines)
    for l in lines:   # a pinned take would make plan() skip the line: plan it as a fresh generation
        side = vb.p(vb.WORK, "wav", l["voice"] + ".json")
        if os.path.exists(side) and json.load(open(side)).get("pinned"):
            os.replace(side, side + ".prev")
    jobs = vb.plan(lines, voices, True)
    byv = {l["voice"]: l for l in lines}

    shutil.rmtree(FIX, ignore_errors=True); os.makedirs(FIX)
    takes = []
    for j in jobs:
        for k in range(a.takes):
            t = dict(j, voice=f"{j['voice']}__t{k}"); t.pop("sidecar", None)
            if t.get("engine") == "cosyvoice": t["takes"] = 1   # the takes are made here, scored below
            takes.append(t)
    procs = vb.start_workers(takes, FIX, a.workers, "fix")   # each line with its voice's engine
    for pr in procs:
        pr.wait()

    items = [[t["voice"], vb.p(FIX, t["voice"] + ".wav"), byv[t["voice"].rsplit("__t", 1)[0]]["text"]]
             for t in takes if os.path.exists(vb.p(FIX, t["voice"] + ".wav"))]
    open(os.path.join(FIX, "takes.json"), "w", encoding="utf-8").write(json.dumps(items))
    subprocess.run([VD_PY, "-I", vb.p(vb.T, "asr_check.py"), "--score", os.path.join(FIX, "takes.json"),
                    os.path.join(FIX, "scores.json")], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    scores = json.load(open(os.path.join(FIX, "scores.json"), encoding="utf-8"))

    folders = set()
    for j in jobs:
        l = byv[j["voice"]]
        ko = vb.p(vb.WORK, "ko", l["voice"] + ".wav")
        ko_s = vb.wav_seconds(ko) if os.path.exists(ko) else None
        cands = []
        for k in range(a.takes):
            tid = f"{j['voice']}__t{k}"
            if tid not in scores: continue
            s, n = scores[tid], vb.wav_seconds(vb.p(FIX, tid + ".wav"))
            cands.append(((s["wer"], abs(breaks(s["heard"]) - breaks(l["text"])), abs(n - ko_s) if ko_s else n), k, s, n))
        if not cands:
            log(f"  {l['voice']}: no take generated"); continue
        key, k, s, n = min(cands)
        dst = vb.p(vb.WORK, "wav", l["voice"])
        shutil.copyfile(vb.p(FIX, f"{j['voice']}__t{k}.wav"), dst + ".wav")
        json.dump({"hash": vb.sha("fix_lines", l["hash"], k, time.time()), "text": l["text"], "speaker": l["speaker"],
                   "pinned": True, "picked": f"fix_lines: take {k + 1} of {a.takes}", "time": time.strftime("%Y-%m-%d %H:%M")},
                  open(dst + ".json", "w"))
        if os.path.exists(dst + ".json.prev"): os.remove(dst + ".json.prev")
        fixed[l["voice"]] = {"time": time.strftime("%Y-%m-%d %H:%M"), "take": k + 1, "of": a.takes, "heard": s["heard"],
                             "wer": s["wer"], "seconds": round(n, 2), "flag": flag(l["voice"]),
                             "all": [[c[1] + 1, c[2]["wer"], c[2]["heard"]] for c in sorted(cands)]}
        folders.add(l["voice"].split("/")[-2])
        log(f"  {l['voice'].split('/')[-1]}: take {k + 1} of {a.takes} (wer {s['wer']}, {n:.1f}s): {s['heard']}")
    json.dump(fixed, open(FIXED, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    done = [d for d in open(DONE, encoding="utf-8").read().split() if d not in folders]
    open(DONE, "w", encoding="utf-8").write("".join(d + "\n" for d in done))
    if a.pack:
        log(f"fix_lines: {len(folders)} folders to re-encode; running run_fast")
        subprocess.run([sys.executable, "-I", vb.p(vb.T, "run_fast.py"), "--rescan"], check=True)
    else:   # review loop: the line browser plays work/wav directly; pack once before installing
        log(f"fix_lines: done; {len(folders)} folders changed (not packed: run_fast.py --rescan before installing)")
        subprocess.run([sys.executable, "-I", vb.p(vb.T, "build_line_review.py")], check=True)


if __name__ == "__main__":
    main()
