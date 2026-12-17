"""Every line of dialogue in the game, filed by where it is played: the story index the studio is organized by.

  python -I tools/story.py            counts per category and speaker (and writes work/story/index.json)

The quest dialogue the mod voices today comes from voiced_lines.csv (rows the game has a voice clip for). This
index covers all of NPCDialogData, voiced or not, and files each line under its content:

  main       Main story: chapter -> quest (QuestMainData MAIN, quests 10001-10090, ten per chapter, none 10021-30)
  episode    Episode quests (EPIC): series (quest id // 100) -> quest. Partly voiced in Korean (EQ_ folders).
  character  Character quests (CHARACTER): the companion whose arc it is (QuestEpisodeData) -> quest
  exam       Mercenary promotion exams (ADVENT_GRADE)
  tutorial   Tutorial dialogue
  request    Requests and encounters (DynamicQuest*: 10-digit dialog IDs, dialog // 1000 = the request)
  ambient    NPCs you talk to outside quests (NPCInteractionData dialog groups, bubble talk)
  note       Books, logs and letters read on screen (dialogs 701xxx and TALK_TO_BOOK steps)
  other      Anything else (test and unused dialogs)

A line is one dialog unit (dialog ID, Index); the same string ID can be shown by several dialogs, and the voice
table is keyed by the string ID. Speakers are resolved like tools/build_lines.py does (StringData_en, then
StringQuestData_en); a unit with no NpcName is "Narration".

Speaker roles (role()): who would voice a line, which is what the studio's Overview counts:
  cast       the main cast (voices/cast.json) and every playable character (PCCharacterData): their lines in side
             content wait for the official English VO
  npc        an NPC with a voice of their own (voices/npc_pool.json own:/cast:, or a voices/ folder of their own)
  pool       an NPC on a shared pool voice (npc_pool.json pool:*)
  crowd      several voices mixed (npc_pool.json crowd)
  keep       kept in Korean on purpose (monsters)
  narration  narration, text cuts, books: not a character
  new        nobody has cast them yet (most side-content NPCs)

The game's text is not part of the repository: the tables are extracted from your install into work/tables
(tools/build_lines.py extracts the dialogue ones; this script extracts the quest ones on first use).
"""
import collections, csv, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLES = os.path.join(ROOT, "work", "tables", "DS", "Content", "Design", "GameData")
OUT = os.path.join(ROOT, "work", "story", "index.json")
NEEDED = ["NPCDialogData", "NPCDialogVocData", "StringQuestData_en", "StringQuestData_ko_KR", "StringData_en",
          "StringData_ko_KR", "QuestMainData", "QuestStepData", "QuestEpisodeData", "PCCharacterData",
          "DynamicQuestMissionData", "NPCInteractionData"]
OWN_VOICE_LINES = 8   # an NPC with about this many lines gets a designed voice of their own; fewer share a pool voice

CATEGORIES = [   # key, title, what it is
    ("main", "Main story", "The chapters of the main quest"),
    ("episode", "Episode quests", "Side stories with their own NPCs; partly voiced in Korean"),
    ("character", "Character quests", "A companion's own quest line; never voiced in Korean"),
    ("exam", "Promotion exams", "Mercenary crew promotion exams"),
    ("request", "Requests", "Requests and encounters out in the world"),
    ("ambient", "Townsfolk", "People you can talk to outside quests"),
    ("tutorial", "Tutorials", "Tutorial dialogue"),
    ("note", "Books and notes", "Text read on screen: logs, letters, books"),
    ("other", "Other", "Test, unused or unplaced dialogs"),
]
QUEST_CATS = {"MAIN": "main", "EPIC": "episode", "CHARACTER": "character", "ADVENT_GRADE": "exam", "TUTORIAL": "tutorial",
              "SUB": "other"}
SIDE = {"episode", "character", "exam", "request", "ambient", "tutorial"}   # side content (books and other: no voices)
TAGS = re.compile(r"<[^>]*>")


def extract():
    missing = [n for n in NEEDED if not os.path.exists(os.path.join(TABLES, n + ".table"))]
    if not missing: return
    print(f"story: extracting {len(missing)} tables from the game paks", file=sys.stderr, flush=True)
    subprocess.run(["pwsh", "-NoProfile", "-File", os.path.join(ROOT, "tools", "paktool.ps1"), "extract",
                    "-Pattern", r"GameData/+(" + "|".join(missing) + r")\.table$",
                    "-OutDir", os.path.join(ROOT, "work", "tables"), "-PakFilter", "pakchunk*"], check=True)


def load(name):
    return json.load(open(os.path.join(TABLES, name + ".table"), encoding="utf-8-sig"))["Data"]


def clean(t):
    return re.sub(r"[ \t]+", " ", TAGS.sub("", t or "")).strip()


# Who the game's "???" / "??" speakers are, worked out from the conversation (Dec 2026): dialog -> name, or
# dialog -> {line index: name} where two people share the mask. Left out: 1006605/1006606 (placeholder roars),
# 4004154 (members of Charlotte's group, unnamed in the text).
UNKNOWN_SPEAKERS = {
    1003203: "Leisurely Old Woman",   # introduces herself in the next conversation
    1006206: "Ropie",                 # the cabin's owner, named the next line
    1006505: "Kalien",                # "the Red Fox Mercenaries are just the two of us", then "I am Kalien"
    1006810: "Survivor", 1006811: "Survivor",   # the prisoners heard before they are freed
    1007207: "Alvwyn",                # the client they rescue, named in 1007209
    1008804: "Ursula", 1008806: "Ursula", 1008807: "Ursula", 1008827: "Ursula", 1008828: "Ursula",   # the Origin Dragon
    2010204: "Ninian", 2010400: "Ninian",
    2011204: "Merchant Official",     # the one in trouble, in the next conversation
    2900101: "Barduk", 2900106: "Barduk",   # the trial's voice: his projection says the same words in 2900203
    3010305: "Ornette",               # "That voice is— it's Lady Ornette!"
    3010799: "Fortress Soldier",      # soldiers attacked by the brainwashed one (3010801)
    3010803: "Ornette",               # Lute greets her in 3010804
    3030201: "Flame Spirit Fox",
    3030302: "Pola",                  # the shy girl, who gives her name in 3030304
    3080209: {22082: "Johnny", 22083: "Johnny", 22085: "Johnny", 22087: "Johnny", 22089: "Johnny",
              22090: "Castella", 22092: "Castella"},   # the half-dressed one, then "an elf woman with a battleaxe"
    3090617: "Greta",                 # still coughing in 3090618
    4003103: "Marco",                 # Anne: "Marco, it's been almost half a year..."
}


def build():
    """[{key, dlg, idx, sid, cat, group, gtitle, quest, qtitle, order, sp, type, en, ko, voiced}] in play order.
    key: "dlg:<dialog>:<index>"; group: the tree folder inside the category (chapter, series, character...);
    voiced: the game has a voice row (a Korean clip) for the line's string ID."""
    extract()
    dlg, voc = load("NPCDialogData"), load("NPCDialogVocData")
    sen, sko, qen, qko = load("StringData_en"), load("StringData_ko_KR"), load("StringQuestData_en"), load("StringQuestData_ko_KR")
    qm, qs, qe, pc = load("QuestMainData"), load("QuestStepData"), load("QuestEpisodeData"), load("PCCharacterData")
    dqm, inter = load("DynamicQuestMissionData"), load("NPCInteractionData")
    s_en = lambda i: (qen.get(str(i)) or sen.get(str(i)) or {}).get("SourceString", "")
    s_ko = lambda i: (qko.get(str(i)) or sko.get(str(i)) or {}).get("SourceString", "")
    name = lambda i: (sen.get(str(i)) or qen.get(str(i)) or {}).get("SourceString", "") or (str(i) if i else "")
    voiced = {int(k) for k, v in voc.items() if v.get("NpcDlgVoc")}

    # which quest shows each dialog: the quest steps that open it, else its ID (quest * 100 + n)
    by_step = {}
    for s in qs.values():
        for x in s["QuestStepDataArray"]:
            if x["StepType"].startswith("TALK_TO") and str(x["StepValue2"]).isdigit() and int(x["StepValue2"]):
                by_step[int(x["StepValue2"])] = (x["ID"], x["StepType"])
    requests = {}   # dialog -> request (dynamic quest) ID
    for m in dqm.values():
        for x in m["DynamicQuestMissionDataArray"]:
            if str(x.get("StepValue2", "")).isdigit() and len(str(x["StepValue2"])) == 10:
                requests[int(x["StepValue2"])] = x["ID"]
    talk_groups = set()   # dialog groups NPCs open when you talk to them (ambient)
    for g in inter.values():
        for u in g["InteractionUnitArray"]:
            if u.get("Category") == "DIALOG" and u.get("DialogGroup"): talk_groups.add(int(u["DialogGroup"]))
    arc_of = {}   # character quest group -> companion
    for c in qe.values():
        for a in c["QuestEpisodeDataArray"]:
            arc_of[a["ID"]] = name((pc.get(str(a["CharacterID"])) or {}).get("Name"))

    def quest_of(i):
        if i in by_step: return by_step[i][0], by_step[i][1] == "TALK_TO_BOOK"
        if str(i // 100) in qm: return i // 100, False
        if len(str(i)) in (8, 9) and str(i // 1000) in qm: return i // 1000, False
        return None, False

    def place(i):
        """(cat, group, group title, quest, quest title, order) of dialog i."""
        q, book = quest_of(i)
        if q:
            qd = qm[str(q)]; cat = QUEST_CATS.get(qd["Category"], "other"); qt = s_en(qd["QuestName"]) or qd["Memo"]
            if book: cat = "note"
            if cat == "main":
                if 10001 <= q <= 10090:   # ten quests a chapter; there are no quests 10021-10030 (C3 starts at 10031)
                    n = q - 10000
                    ch = (n - 1) // 10 + 1 if n <= 20 else (n - 1) // 10
                    return cat, f"c{ch}", f"Chapter {ch}", q, qt, q
                return cat, "later", "Not in the game yet (M999)", q, qt, q
            if cat == "episode":
                return cat, f"s{q // 100}", None, q, qt, q   # series title: its first quest's (below)
            if cat == "character":
                g = qd["QuestGroup"]
                who = arc_of.get(g) or (qt.split("'")[0] if "'" in qt else "One-off quests")
                return cat, f"g{g}" if g in arc_of else "oneoff", who if g in arc_of else "One-off quests", q, qt, q
            return cat, cat, None, q, qt, q
        if i in requests or (len(str(i)) == 10 and str(i)[:2] == "11"):
            r = requests.get(i, i // 1000)
            return "request", f"r{str(r)[:4]}", None, r, None, r
        if 701000 <= i < 702000:
            return "note", "note", None, None, None, i
        if i in talk_groups or (len(str(i)) == 8 and str(i)[:1] in "5"):
            return "ambient", "ambient", None, None, None, i
        return "other", "other", None, None, None, i

    out = []
    for d in sorted(dlg.values(), key=lambda d: d["ID"]):
        i = d["ID"]; cat, group, gt, q, qt, order = place(i)
        for u in d["DialogInfoUnitArray"]:
            s = u.get("DlgString")
            en = clean(s_en(s)) if s else ""
            if not en: continue   # empty units (camera beats, MINI lines with no text)
            sp = name(u.get("NpcName")) if u.get("NpcName") else "Narration"
            if u.get("DialogType") in ("TEXT_CUT", "STILL_CUT") and not u.get("NpcName"): sp = "Narration"
            if cat == "note": sp = "Narration"
            if sp in ("???", "??") and i in UNKNOWN_SPEAKERS:
                who = UNKNOWN_SPEAKERS[i]
                sp = who.get(u["Index"], sp) if isinstance(who, dict) else who
            out.append({"key": f"dlg:{i}:{u['Index']}", "dlg": i, "idx": u["Index"], "sid": s, "cat": cat, "group": group,
                        "gtitle": gt, "quest": q, "qtitle": qt, "order": order, "sp": sp, "type": u.get("DialogType", ""),
                        "en": en, "ko": clean(s_ko(s)), "voiced": s in voiced})
    # series / request titles: the first quest's name, the request giver
    first = {}
    for x in out:
        if x["cat"] == "episode" and x["group"] not in first: first[x["group"]] = x["qtitle"]
    giver = {}
    for x in out:
        if x["cat"] == "request" and x["sp"] not in ("Narration", "Lute"): giver.setdefault(x["quest"], x["sp"])
    for x in out:
        if x["cat"] == "episode": x["gtitle"] = first[x["group"]]
        elif x["cat"] == "request":
            x["qtitle"] = f"{giver.get(x['quest'], 'Request')} ({x['quest']})"
            # request IDs come in sets by their first four digits (1101-1109 per field area, 1110+ a later update)
            x["gtitle"] = f"Request set {x['group'][1:]}"
        elif x["cat"] == "ambient":
            x["gtitle"] = "Townsfolk"; x["qtitle"] = x["sp"]; x["quest"] = None
        elif x["gtitle"] is None:
            x["gtitle"] = dict((k, t) for k, t, _ in CATEGORIES)[x["cat"]]
    return out


# ---------------------------------------------------------------------------------------------- speakers
def roles(voices=None):
    """speaker -> role (see the module notes); a speaker missing here is "new" (or "narration")."""
    cast = [c["name"] for c in json.load(open(os.path.join(ROOT, "voices", "cast.json"), encoding="utf-8"))]
    npc = json.load(open(os.path.join(ROOT, "voices", "npc_pool.json"), encoding="utf-8"))
    r = {}
    for n in (voices or {}):
        r[n] = "npc"   # a voice folder of their own (Barduk, Gauron, NPC designs)
    for spk, x in npc.items():
        kind = x.get("voice", "").partition(":")[0]
        r[spk] = {"own": "npc", "cast": "npc", "pool": "pool", "crowd": "crowd", "keep": "keep"}.get(kind, "new")
    for n in cast + playable(): r[n] = "cast"
    r["Narration"] = "narration"
    return r


def playable():
    """Names of the playable characters (PCCharacterData): the official English VO voices them, like the main cast."""
    try:
        pc, sen = load("PCCharacterData"), load("StringData_en")
    except OSError:
        return []
    return sorted({(sen.get(str(v["Name"])) or {}).get("SourceString", "") for v in pc.values() if v.get("IsUserCharacter")} - {""})


ROLE_TITLES = {"cast": "Main cast", "npc": "NPCs with their own voice", "pool": "NPCs on a pool voice",
               "crowd": "Crowds", "keep": "Kept in Korean", "new": "Not cast yet", "narration": "Narration"}


def summary(units, role_of):
    """What the Overview shows: per category, per speaker."""
    cats = {k: {"key": k, "title": t, "about": a, "lines": 0, "voiced": 0, "words": 0, "chars": 0, "quests": set(),
                "speakers": set(), "cast_lines": 0, "npc_lines": 0} for k, t, a in CATEGORIES}
    spk = {}
    for x in units:
        c = cats[x["cat"]]; role = role_of(x["sp"])
        c["lines"] += 1; c["voiced"] += x["voiced"]; c["words"] += len(x["en"].split()); c["chars"] += len(x["en"])
        if x["quest"]: c["quests"].add(x["quest"])
        if role != "narration": c["speakers"].add(x["sp"])
        if role == "cast": c["cast_lines"] += 1
        elif role != "narration": c["npc_lines"] += 1
        s = spk.setdefault(x["sp"], {"name": x["sp"], "role": role, "lines": 0, "voiced": 0, "chars": 0,
                                     "by_cat": collections.Counter(), "quests": set()})
        s["lines"] += 1; s["voiced"] += x["voiced"]; s["chars"] += len(x["en"]); s["by_cat"][x["cat"]] += 1
        if x["quest"]: s["quests"].add(x["quest"])
    for c in cats.values():
        c["quests"], c["speakers"] = len(c["quests"]), len(c["speakers"])
    speakers = []
    for s in spk.values():
        side = sum(n for k, n in s["by_cat"].items() if k in SIDE)
        s.update(by_cat=dict(s["by_cat"]), quests=len(s["quests"]), side=side)
        if s["role"] == "new":   # what they would need: a designed voice or a pool voice
            s["plan"] = "own voice" if s["lines"] >= OWN_VOICE_LINES else "pool voice"
        speakers.append(s)
    speakers.sort(key=lambda s: -s["lines"])
    return {"categories": list(cats.values()), "speakers": speakers, "own_voice_lines": OWN_VOICE_LINES,
            "roles": ROLE_TITLES}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    units = build()
    r = roles({})
    sm = summary(units, lambda s: r.get(s, "new"))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"lines": units}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"{len(units)} lines -> {os.path.relpath(OUT, ROOT)}\n")
    print(f"{'category':18} {'lines':>6} {'voiced':>6} {'quests':>6} {'speakers':>8} {'cast':>6} {'npc':>6} {'chars':>8}")
    for c in sm["categories"]:
        print(f"{c['title']:18} {c['lines']:6} {c['voiced']:6} {c['quests']:6} {c['speakers']:8} {c['cast_lines']:6} {c['npc_lines']:6} {c['chars']:8}")
    side = [s for s in sm["speakers"] if s["side"]]
    by = collections.Counter(s["role"] for s in side)
    print(f"\nside content speakers: {len(side)}  " + ", ".join(f"{ROLE_TITLES[k]} {n}" for k, n in by.most_common()))
    new = [s for s in side if s["role"] == "new"]
    print(f"not cast yet: {sum(s['plan'] == 'own voice' for s in new)} with {OWN_VOICE_LINES}+ lines (own voice), "
          f"{sum(s['plan'] == 'pool voice' for s in new)} below (pool)")


if __name__ == "__main__":
    main()
