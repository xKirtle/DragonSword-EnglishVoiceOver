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


CACHE = os.path.join(ROOT, "work", "line_seconds_cache.json")   # path -> [mtime_ns, size, seconds]
_cache = None


def seconds(path):
    """Length of a wav, cached by its timestamp and size: opening 16k files takes half a minute on Windows."""
    global _cache
    if _cache is None:
        try: _cache = json.load(open(CACHE, encoding="utf-8"))
        except (OSError, ValueError): _cache = {}
    try:
        st = os.stat(path)
    except OSError:
        return None
    hit = _cache.get(path)
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    try:
        with wave.open(path) as w:
            s = round(w.getnframes() / w.getframerate(), 2)
    except (OSError, wave.Error, EOFError):
        s = None
    _cache[path] = [st.st_mtime_ns, st.st_size, s]
    return s


def save_cache():
    if _cache is not None:
        json.dump(_cache, open(CACHE + ".tmp", "w", encoding="utf-8")); os.replace(CACHE + ".tmp", CACHE)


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


def build(voices=None, selected=None):
    """Every line's browser entry, sorted by folder and line number. selected: vb.select()'s result, if at hand."""
    class A: quest = None; speaker = None; wordless_only = False
    lines, keep_ko, _ = selected or vb.select(A, voices or vb.load_voices())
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
        if ":" in line_id:   # extra lines with a route: "dialog:position:string ID" -> the voice table's row key
            dlg, pos, _ = line_id.split(":")
            line_id = str(int(dlg) * 100 + int(pos))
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
    # The game sometimes reuses a recording stored under another quest's folder (Lute's reply in scene 1000301 lives
    # in C1_MQ001 while the scene is in C1_MQ002): file each line under the folder most of its scene's lines use.
    by_d = {}
    for x in out: by_d.setdefault(x["d"], []).append(x["f"])
    for x in out:
        fs = by_d[x["d"]]
        x["f"] = max(set(fs), key=lambda f: (fs.count(f), f == x["f"]))
    out.sort(key=lambda x: (x["f"], x["n"], x["v"]))
    save_cache()
    return out


def main():
    out = build()
    os.makedirs(os.path.join(ROOT, "review", "lines"), exist_ok=True)
    dst = os.path.join(ROOT, "review", "lines", "data.json")
    json.dump({"lines": out}, open(dst + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    os.replace(dst + ".tmp", dst)
    n_h = sum(1 for x in out if set(x["h"]) & {"long", "short", "very long", "words differ"})
    print(f"{len(out)} lines in {len({x['f'] for x in out})} folders; {n_h} with length hints -> {dst}")


if __name__ == "__main__":
    main()
