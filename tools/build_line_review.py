"""Build review/lines/data.json: every voice line in the mod, for the line browser (review/lines/index.html).

  python -I tools/build_line_review.py

Per line: game path, folder, scene, speaker, subtitle, spoken text, Korean text, English and Korean
lengths, and hints from automatic checks. Audio is served by review_server.py from work/wav and work/ko.
Rerun after regenerating lines; notes made in the page live in review/choices/line_notes.json.
"""
import csv, json, os, re, sys, wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import vo_batch as vb


WER_HINT = 0.25   # Whisper heard over a quarter of the words differently: worth a listen


def seconds(path):
    try:
        with wave.open(path) as w:
            return round(w.getnframes() / w.getframerate(), 2)
    except (OSError, wave.Error, EOFError):
        return None


def hints(en, ko, row):
    h = []
    if row.get("text") == vb.SILENT: h.append("silent")
    if row.get("extra"): h.append("new")
    if row.get("crowd"): h.append("crowd")
    if en and ko and ko > 1.0:
        if en > 1.6 * ko and en - ko > 1.5: h.append("long")    # much longer than the Korean: may run past the scene
        if en < 0.5 * ko and ko - en > 1.5: h.append("short")   # much shorter: may have dropped words
    if en and en > 20: h.append("very long")
    return h


def main():
    class A: quest = None; speaker = None; wordless_only = False
    lines, keep_ko, _ = vb.select(A, vb.load_voices())
    rows_by_voice = {r["voice"].removeprefix("DS/Content/"): r
                     for r in csv.DictReader(open(os.path.join(ROOT, "voiced_lines.csv"), encoding="utf-8-sig"))}
    af = os.path.join(ROOT, "work", "asr.json")   # tools/asr_check.py: what Whisper heard in each English take
    asr = json.load(open(af, encoding="utf-8")) if os.path.exists(af) else {}
    ff = os.path.join(ROOT, "work", "fixed_lines.json")   # tools/fix_lines.py: flagged lines regenerated since
    fixed = json.load(open(ff, encoding="utf-8")) if os.path.exists(ff) else {}
    out, seen = [], set()

    def add(l, keep=False):
        v = l["voice"]
        if v in seen: return
        seen.add(v)
        r = rows_by_voice.get(v, {})
        en_wav, ko_wav = vb.p(vb.WORK, "wav", v + ".wav"), vb.p(vb.WORK, "ko", v + ".wav")
        en = None if keep else seconds(en_wav)
        ko = seconds(ko_wav) if os.path.exists(ko_wav) else None
        side = vb.p(vb.WORK, "wav", v + ".json")
        meta = json.load(open(side)) if os.path.exists(side) else {}
        line_id = l.get("line") or l.get("dlg_id") or r.get("line") or "0"
        h = ["kept Korean"] if keep else hints(en, ko, l)
        if v in fixed and meta.get("picked", "").startswith("fix_lines"): h.append("regenerated")
        elif meta.get("pinned"): h.append("pinned")
        heard = asr.get(v) if asr.get(v, {}).get("hash") == meta.get("hash") else None
        if heard and heard["wer"] > WER_HINT and "crowd" not in h: h.append("words differ")
        out.append({
            "v": v, "f": v.split("/")[-2], "d": (l.get("dialog") or r.get("dialog") or line_id[:7]), "n": int(line_id),
            "sp": l.get("speaker") or r.get("speaker", ""), "as": l.get("shown_as", ""),
            "en": re.sub(r"<[^>]*>", "", l.get("en") or r.get("en") or l.get("text", "")),
            "t": l.get("text", ""), "ko": r.get("ko", ""), "es": en, "ks": ko, "h": h,
            "note": l.get("note", ""), **({"heard": heard["heard"], "wer": heard["wer"]} if heard else {})})

    for l in lines: add(l)
    for v in keep_ko: add(dict(rows_by_voice.get(v, {"voice": v}), voice=v), keep=True)
    out.sort(key=lambda x: (x["f"], x["n"], x["v"]))
    os.makedirs(os.path.join(ROOT, "review", "lines"), exist_ok=True)
    dst = os.path.join(ROOT, "review", "lines", "data.json")
    json.dump({"lines": out}, open(dst + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    os.replace(dst + ".tmp", dst)
    n_h = sum(1 for x in out if set(x["h"]) & {"long", "short", "very long", "words differ"})
    print(f"{len(out)} lines in {len({x['f'] for x in out})} folders; {n_h} with length hints -> {dst}")


if __name__ == "__main__":
    main()
