"""Profiles of the NPCs nobody has cast yet: who they are and how they should sound, read from what they say.

  python -I tools/npc_profiles.py next [N]            the next N speakers to profile (most lines first)
  python -I tools/npc_profiles.py brief "<speaker>"   their lines in order, with the line before each (who they talk to)
  python -I tools/npc_profiles.py set "<speaker>" --who "..." --gender M|F|? --age "..." --description "..." [--confidence low|medium|high]
  python -I tools/npc_profiles.py status              how many are done

Writes voices/npc_profiles.json: speaker -> {who, gender, age, description, confidence, lines, written}. The studio shows
them in Casting (Not cast yet) and beside each line. The description is the voice-design prompt, in the cast's style:
  "<Name>, voiced as <a man / a woman> of <age>. <timbre and pitch>; <manner>. Natural American English, clean studio recording."
Rules (as for the main cast): children are described as light, high young adults, never as a child or with a fake age
(ElevenLabs refuses minors); a speaker who is clearly a group or a monster says so in "who" and gets no description.
The profiles are our own summaries: no game text is stored, so the file can be committed.
"""
import argparse, collections, json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import story  # noqa: E402

ROOT = story.ROOT
OUT = os.path.join(ROOT, "voices", "npc_profiles.json")
BRIEF_MAX = 160   # lines shown in a brief; longer roles are sampled evenly


def load():
    return json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}


def save(p):
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(p.items())), f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)


def todo(units=None):
    """Speakers with no voice and no profile, most lines first: [(speaker, lines)]."""
    units = units or story.build()
    known = set(story.roles({}))
    vdir = os.path.join(ROOT, "voices")
    for d in os.listdir(vdir):   # characters with a voice folder of their own
        f = os.path.join(vdir, d, "voice.json")
        if os.path.exists(f): known.add(json.load(open(f, encoding="utf-8")).get("character", ""))
    done = load()
    n = collections.Counter(x["sp"] for x in units if x["cat"] not in ("note", "other"))
    return [(s, c) for s, c in n.most_common() if s not in known and s not in done and s != "Narration"]


def brief(speaker):
    units = story.build()
    xs = [i for i, x in enumerate(units) if x["sp"] == speaker]
    if not xs: sys.exit(f"no lines for {speaker!r}")
    title = {k: t for k, t, _ in story.CATEGORIES}
    cats = collections.Counter(title[units[i]["cat"]] for i in xs)
    quests = collections.Counter(units[i]["qtitle"] or units[i]["gtitle"] for i in xs)
    print(f"# {speaker}: {len(xs)} lines")
    print("where: " + ", ".join(f"{c} {n}" for c, n in cats.most_common()))
    print("quests: " + "; ".join(f"{q} ({n})" for q, n in quests.most_common(12)))
    talk = collections.Counter()
    for i in xs:
        for j in (i - 1, i + 1):
            if 0 <= j < len(units) and units[j]["dlg"] == units[i]["dlg"] and units[j]["sp"] != speaker: talk[units[j]["sp"]] += 1
    print("talks with: " + ", ".join(f"{s} {n}" for s, n in talk.most_common(8)))
    # what others call them: lines by others in their scenes that use a word of their name
    # titles and job words ("Passionate Chef Ramsay", "Village Chief") would match lines about other people: only the
    # name itself counts, the last capitalized word, unless that is a job word too
    generic = {"The", "Mercenary", "Veteran", "Elite", "Chef", "Chief", "Village", "Miss", "Old", "Man", "Woman", "Novice",
               "Hungry", "Adventurer", "Servant", "Bounty", "Hunter", "Passionate", "Merchant", "Farmer", "Resident",
               "Soldier", "Guard", "Knight", "Woodcutter", "Spirit", "Ghost", "Child", "Girl", "Boy", "Priest", "King",
               "Minister", "Thief", "Wandering", "Unidentified", "Demon", "Marmot", "Royal", "Lady", "Sir", "Mister"}
    words = [w for w in re.findall(r"[A-Z][a-z]{2,}", speaker)[-1:] if w not in generic]
    if words:
        rx = re.compile(r"\b(" + "|".join(map(re.escape, words)) + r")\b")
        about = [units[j] for j in range(len(units)) if units[j]["sp"] != speaker and rx.search(units[j]["en"])][:12]
        if about:
            print("others about them:")
            for u in about: print(f"  {u['sp']}: {u['en'][:200]}")
    pick = xs if len(xs) <= BRIEF_MAX else [xs[round(k * (len(xs) - 1) / (BRIEF_MAX - 1))] for k in range(BRIEF_MAX)]
    print(f"\nlines{' (sampled)' if len(pick) < len(xs) else ''}:")
    last_q = None
    for i in pick:
        u = units[i]
        q = u["qtitle"] or u["gtitle"]
        if q != last_q: print(f"\n[{q}]"); last_q = q
        p = units[i - 1] if i and units[i - 1]["dlg"] == u["dlg"] else None
        if p and p["sp"] != speaker: print(f"    ({p['sp']}: {p['en'][:160]})")
        print(f"  - {u['en'][:300]}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("next"); a.add_argument("n", type=int, nargs="?", default=10)
    a = sub.add_parser("brief"); a.add_argument("speaker")
    a = sub.add_parser("set"); a.add_argument("speaker")
    a.add_argument("--who", required=True); a.add_argument("--gender", default="?"); a.add_argument("--age", default="")
    a.add_argument("--description", default=""); a.add_argument("--confidence", default="medium")
    sub.add_parser("status")
    a = ap.parse_args()
    if a.cmd == "next":
        for s, n in todo()[:a.n]: print(f"{n:5}  {s}")
    elif a.cmd == "brief":
        brief(a.speaker)
    elif a.cmd == "set":
        units = story.build()
        n = sum(1 for x in units if x["sp"] == a.speaker)
        if not n: sys.exit(f"no lines for {a.speaker!r}")
        p = load()
        p[a.speaker] = {"who": a.who.strip(), "gender": a.gender, "age": a.age.strip(), "description": a.description.strip(),
                        "confidence": a.confidence, "lines": n, "written": time.strftime("%Y-%m-%d")}
        save(p); print(f"saved {a.speaker} ({len(p)} profiles)")
    else:
        p, left = load(), todo()
        print(f"{len(p)} profiled, {len(left)} to go ({sum(1 for _, n in left if n >= story.OWN_VOICE_LINES)} with "
              f"{story.OWN_VOICE_LINES}+ lines)")


if __name__ == "__main__":
    main()
