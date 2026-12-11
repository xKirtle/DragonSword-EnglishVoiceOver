"""Context for wordless ("......") lines: the dialogue around each one, for choosing a reaction.

  python -I tools/reaction_context.py   -> work/wordless_ctx.json
Needs work/gamedata/NPCDialogData.table and StringQuestData_en.table (copied from the game paks).
"""
import csv, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vo_batch as vb

G = vb.p(vb.WORK, "gamedata")
dlg = json.load(open(vb.p(G, "NPCDialogData.table"), encoding="utf-8-sig"))["Data"]
txt = json.load(open(vb.p(G, "StringQuestData_en.table"), encoding="utf-8-sig"))["Data"]
S = lambda i: re.sub(r"\s+", " ", re.sub(r"<[^>]*>", "", txt.get(str(i), {}).get("SourceString", ""))).strip()

out = []
for r in csv.DictReader(open(vb.p(vb.ROOT, "voiced_lines.csv"), encoding="utf-8-sig")):
    if vb.has_words(vb.clean_text(r["en"])):
        continue
    units = dlg[r["dialog"]]["DialogInfoUnitArray"]
    k = next(i for i, u in enumerate(units) if str(u["DlgString"]) == r["line"])
    say = lambda u: f'{S(u["NpcName"]) or "?"}: {S(u["DlgString"])}'
    ko = vb.p(vb.WORK, "ko", r["voice"].removeprefix("DS/Content/") + ".wav")
    out.append({"voice": r["voice"].removeprefix("DS/Content/"), "speaker": r["speaker"], "en": r["en"],
                "before": [say(u) for u in units[max(0, k - 2):k]], "after": [say(u) for u in units[k + 1:k + 3]],
                "sound_s": round(vb.active_seconds(ko), 2) if os.path.exists(ko) else None})
json.dump(out, open(vb.p(vb.WORK, "wordless_ctx.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(out), "wordless lines with context")
