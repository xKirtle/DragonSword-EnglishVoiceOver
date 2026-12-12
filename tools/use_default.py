"""Put an ElevenLabs take in use on every line that has ElevenLabs takes and no take in use yet, so the user only
changes the ones they dislike. Per line: among its finished "ElevenLabs v4..." takes, a "(first sound)" cut is
preferred when there is one (the uncut take repeated the grunt), then the take Whisper heard best (lowest WER).
Lines whose ElevenLabs takes are still being scored are left for a later run; a line already using a take (picked by
the user or by an earlier run) is never touched. The studio must be running; the previous English audio is kept in
work/prev_takes/ by the studio's "use".

  python -I tools/use_default.py [--dry-run] [--banks] [--label "ElevenLabs v4 (new Castella)" --replace]
Quest dialogue only (chapters, episode quests); --banks also does voice-bank clips (only once they are trimmed).
--label: choose only among takes whose label starts with this (default "ElevenLabs v4"). --replace: also switch lines
whose take in use has another label (a recast voice); a take in use that already has this label is kept.
--lines <file>: only the lines (voice paths, one per line) listed in the file.
"""
import collections, json, os, re, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools")); import config
B = f"http://{config.get('review_host')}:8766"


def words(s):
    return re.findall(r"[a-z']+", re.sub(r"\[[^\]]*\]", "", (s or "").lower()))


def repeated(t):
    """Same test as first_sound.py: a short prompt Whisper heard at least twice over."""
    p, h = words(t["text"]), words(t.get("heard"))
    return bool(p) and len(p) <= 3 and len(h) >= 2 * len(p)


def main():
    dry = "--dry-run" in sys.argv
    a = sys.argv; label = a[a.index("--label") + 1] if "--label" in a else "ElevenLabs v4"; replace = "--replace" in a
    only = set(open(a[a.index("--lines") + 1], encoding="utf-8").read().split()) if "--lines" in a else None
    global DONE
    f = os.path.join(ROOT, "work", "el_first_sound", "done.txt")
    DONE = set(open(f).read().split()) if os.path.exists(f) else set()
    takes = json.load(urllib.request.urlopen(B + "/api/takes?label="))
    by = collections.defaultdict(list)
    for t in takes: by[t["v"]].append(t)
    n = wait = skip = 0; picks = []
    for v, ts in sorted(by.items()):
        el = [t for t in ts if t["label"].startswith(label)]
        if not el or (only is not None and v not in only): continue
        if "/Quest_Voice/" not in v and "--banks" not in sys.argv: continue
        if any(t.get("used") and (not replace or t["label"].startswith(label)) for t in ts): skip += 1; continue
        if any(t["status"] == "scoring" for t in el): wait += 1; continue
        ready = [t for t in el if t["status"] == "ready"]
        if not ready: continue
        cuts = [t for t in ready if "(first sound)" in t["label"]]
        bank = "/Quest_Voice/" not in v
        if not cuts and bank and any(repeated(t) and t["id"] not in DONE for t in ready):
            wait += 1; continue   # a repeated grunt first_sound.py hasn't looked at yet: cut it first
        pool = cuts or ready
        best = min(pool, key=lambda t: (t["wer"] if t["wer"] is not None else 1.0, t["created"]))
        picks.append(best["id"]); n += 1
    for i in range(0, 0 if dry else len(picks), 200):   # 200 at a time: the studio writes its files once per call
        r = json.load(urllib.request.urlopen(urllib.request.Request(B + "/api/use_many", headers={"Content-Type": "application/json"},
                                                                    data=json.dumps({"ids": picks[i:i + 200]}).encode())))
        if r["errors"]: print("errors:", r["errors"], flush=True)
        print(min(i + 200, len(picks)), "of", len(picks), flush=True)
    print(f"{'would put' if dry else 'put'} {n} ElevenLabs takes in use; {wait} lines waiting (being scored, or grunts to cut); {skip} already had a take in use")


if __name__ == "__main__":
    main()
