"""Candidate takes for stubborn lines: several wordings/approaches per line, you pick one in the line browser.

  python -I tools/line_candidates.py            generate the candidates in work/candidates.json
  python -I tools/line_candidates.py --apply    use the takes you picked (review/choices/line_picks.json)

work/candidates.json: {voice: [{"label", "text", "segment_emo"?, "gap"?, "emo_vector"?, "emo_alpha"?}, ...]}
("text" may hold "a | b" segments, as in voices/spoken_text.csv, "[pause 0.5]" / "[natural 0.25]" markers: see insert_pauses.py, and *word* for a stressed word). Each variant gets TAKES takes; Whisper's
transcription is shown next to each, and review/lines/ lists them on the line with a "Use this" button.
--apply copies the picked take into work/wav (the previous take is kept in work/prev_takes/), records the
variant in voices/spoken_text.csv so the line stays as picked; packing is left for run_fast.py --rescan.
"""
import argparse, csv, json, os, re, shutil, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import vo_batch as vb
from run_all import log

SPEC = os.path.join(ROOT, "work", "candidates.json")
CAND = os.path.join(ROOT, "work", "cands")
OUT = os.path.join(ROOT, "review", "lines", "cands.json")
PICKS = os.path.join(ROOT, "review", "choices", "line_picks.json")
SPOKEN = os.path.join(ROOT, "voices", "spoken_text.csv")
COLS = ["voice", "text", "emo_alpha", "emo_vector", "why", "segment_emo", "gap"]
TAKES = 2
SHOW = 3        # takes shown per version, at most


def unmark(t):
    return re.sub(r"\s+", " ", re.sub(r"\[(?:pause|natural|emph|stress)[^\]]*\]", " ", t)).strip()


class A: quest = None; speaker = None; wordless_only = False


def generate(only=None):
    """only: generate just the lines whose voice path contains one of these strings, keeping the other lines'
    candidates (and their variant numbering: new variants go at the end of a line's list in candidates.json)."""
    full = json.load(open(SPEC, encoding="utf-8"))
    for vs in full.values():   # *word*: keep only takes where that word came out stressed (insert_pauses.py [emph])
        for var in vs:
            var["text"] = re.sub(r"\*([\w']+)\*", r"\1 [emph]", var["text"])
    json.dump(full, open(SPEC, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    spec = {v: vs for v, vs in full.items() if not only or any(o in v for o in only)}
    voices = vb.load_voices()
    lines = {l["voice"]: l for l in vb.select(A, voices)[0] if l["voice"] in spec}
    os.makedirs(CAND, exist_ok=True)
    jobs, meta = [], {}
    done_before = json.load(open(OUT, encoding="utf-8")) if only and os.path.exists(OUT) else {}
    for v, variants in spec.items():
        have = {c["id"].rsplit("__v", 1)[1].split("t")[0] for c in done_before.get(v, [])}
        for i, var in enumerate(variants):
            if str(i) in have:
                continue   # this version was generated before (--only): keep its takes
            lv = dict(lines[v], text=unmark(var["text"]), seg_emo=var.get("segment_emo", ""), gap=var.get("gap", ""),
                      emo_vector=var.get("emo_vector", ""), emo_alpha=var.get("emo_alpha", ""))
            j = vb.plan([lv], voices, True, keep_pinned=False)[0]; j.pop("sidecar", None)
            for k in range(int(var.get("takes") or (TAKES * 2 if "[" in var["text"] else TAKES))):   # some marked takes get dropped
                cid = f"{v.split('/')[-1]}__v{i}t{k}"
                jobs.append(dict(j, voice=cid)); meta[cid] = {"voice": v, "variant": i, "take": k}
    procs = []
    for w in range(2):
        jf = os.path.join(CAND, f"jobs_w{w}.jsonl")
        open(jf, "w", encoding="utf-8").write("\n".join(json.dumps(j) for j in jobs[w::2]))
        procs.append(subprocess.Popen(["python", "-m", "uv", "run", "python", vb.p(vb.T, "tts_line.py"), "--jobs", jf,
                                       "--out", CAND], cwd=vb.INDEXTTS, stdout=open(jf + ".log", "w", encoding="utf-8"),
                                      stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONIOENCODING="utf-8")))
    for pr in procs: pr.wait()
    marked = [[os.path.join(CAND, cid + ".wav"), spec[m["voice"]][m["variant"]]["text"]] for cid, m in meta.items()
              if re.search(r"\[(pause|natural|emph|stress)", spec[m["voice"]][m["variant"]]["text"]) and os.path.exists(os.path.join(CAND, cid + ".wav"))]
    if marked:   # [pause] markers: real silence inserted at word boundaries (insert_pauses.py)
        pf = os.path.join(CAND, "pauses.json"); json.dump(marked, open(pf, "w", encoding="utf-8"))
        bf = os.path.join(CAND, "pauses_bad.json")
        subprocess.run([vb.VOICEDESIGN_PY, "-I", vb.p(vb.T, "insert_pauses.py"), pf, bf], check=True,
                       stdout=open(pf + ".log", "w", encoding="utf-8"), stderr=subprocess.STDOUT)
        for w in json.load(open(bf, encoding="utf-8")):   # no clean spot for a pause: not worth listening to
            os.remove(w)
    items = [[cid, os.path.join(CAND, cid + ".wav"), unmark(spec[m["voice"]][m["variant"]]["text"]).replace("|", " ")]
             for cid, m in meta.items() if os.path.exists(os.path.join(CAND, cid + ".wav"))]
    json.dump(items, open(os.path.join(CAND, "takes.json"), "w", encoding="utf-8"))
    subprocess.run([vb.VOICEDESIGN_PY, "-I", vb.p(vb.T, "asr_check.py"), "--score", os.path.join(CAND, "takes.json"),
                    os.path.join(CAND, "scores.json")], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sc = json.load(open(os.path.join(CAND, "scores.json"), encoding="utf-8"))
    out = {}
    for cid, m in meta.items():
        if cid not in sc: continue
        var = spec[m["voice"]][m["variant"]]
        out.setdefault(m["voice"], []).append({"id": cid, "label": var.get("label", ""), "text": var["text"],
                                               "heard": sc[cid]["heard"], "wer": sc[cid]["wer"],
                                               "seconds": round(vb.wav_seconds(os.path.join(CAND, cid + ".wav")), 2)})
    # versions generated many times (pause markers): show only the best few, by Whisper then closeness to the Korean
    ko_s = {v: vb.wav_seconds(vb.p(vb.WORK, "ko", v + ".wav")) for v in out if os.path.exists(vb.p(vb.WORK, "ko", v + ".wav"))}
    for v, cs in out.items():
        keep = []
        for lab in dict.fromkeys(c["label"] for c in cs):
            grp = sorted([c for c in cs if c["label"] == lab], key=lambda c: (c["wer"], abs(c["seconds"] - ko_s.get(v, c["seconds"]))))
            keep += grp[:SHOW]
        out[v] = [c for c in cs if c in keep]
    for v, cs in done_before.items():
        out[v] = cs + out.get(v, [])
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    log(f"line_candidates: {len(items)} takes for {len(out)} lines -> pick them in the line browser")


def apply():
    picks = json.load(open(PICKS, encoding="utf-8"))["choices"]
    spec = json.load(open(SPEC, encoding="utf-8"))
    rows = {r["voice"]: r for r in csv.DictReader(open(SPOKEN, encoding="utf-8"))} if os.path.exists(SPOKEN) else {}
    applied = []
    for v, cid in picks.items():
        src = os.path.join(CAND, cid + ".wav")
        if v not in spec or not os.path.exists(src):
            continue
        var = spec[v][int(cid.rsplit("__v", 1)[1].split("t")[0])]
        dst = vb.p(vb.WORK, "wav", v)
        side = json.load(open(dst + ".json")) if os.path.exists(dst + ".json") else {}
        if side.get("picked") == f"candidate {cid}":
            continue   # already in place
        prev = os.path.join(ROOT, "work", "prev_takes", v.split("/")[-1] + time.strftime("__%Y%m%d-%H%M%S.wav"))
        os.makedirs(os.path.dirname(prev), exist_ok=True)
        if os.path.exists(dst + ".wav"): shutil.copyfile(dst + ".wav", prev)
        shutil.copyfile(src, dst + ".wav")
        rows[v] = {"voice": v, "text": var["text"], "emo_alpha": var.get("emo_alpha", ""), "emo_vector": var.get("emo_vector", ""),
                   "why": f"review: picked from candidates ({var.get('label', '')})", "segment_emo": var.get("segment_emo", ""),
                   "gap": var.get("gap", "")}
        json.dump({"hash": vb.sha("candidate", cid, time.time()), "text": var["text"], "speaker": side.get("speaker", ""),
                   "pinned": True, "picked": f"candidate {cid}", "time": time.strftime("%Y-%m-%d %H:%M")}, open(dst + ".json", "w"))
        applied.append(v)
    with open(SPOKEN, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS); w.writeheader()
        for r in rows.values(): w.writerow({c: r.get(c) or "" for c in COLS})
    # the fixer should leave these alone until they are flagged again
    ff = os.path.join(ROOT, "work", "fixed_lines.json"); fixed = json.load(open(ff, encoding="utf-8")) if os.path.exists(ff) else {}
    notes = json.load(open(os.path.join(ROOT, "review", "choices", "line_notes.json"), encoding="utf-8"))["choices"].get("notes", {})
    for v in applied:
        n = notes.get(v, {})
        fixed[v] = dict(fixed.get(v, {}), time=time.strftime("%Y-%m-%d %H:%M"), picked=picks[v],
                        flag={"tags": sorted(n.get("tags", [])), "note": n.get("note", "")})
    json.dump(fixed, open(ff, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if applied:   # applied picks leave the picks file, so the next round of candidates starts unpicked
        pk = json.load(open(PICKS, encoding="utf-8"))
        pk["choices"] = {v: c for v, c in pk["choices"].items() if v not in applied}
        json.dump(pk, open(PICKS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # no encoding/packing here: the line browser plays work/wav directly. Before installing, run
    # `python -I tools/run_fast.py --rescan`, which encodes and packs every changed folder at once.
    log(f"line_candidates: applied {len(applied)} picks (not packed yet: run_fast.py --rescan before installing)")
    if applied:
        subprocess.run([sys.executable, "-I", vb.p(vb.T, "build_line_review.py")], check=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--apply", action="store_true")
    ap.add_argument("--only", nargs="+", help="generate only these lines (part of the voice path), keep the rest")
    a = ap.parse_args()
    apply() if a.apply else generate(a.only)
