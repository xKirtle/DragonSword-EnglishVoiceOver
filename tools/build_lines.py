"""Build voiced_lines.csv (every voiced dialogue line) from your own copy of the game.

  python -I tools/build_lines.py

The game's dialogue text is not part of this repository: it is read from the installed game's data tables
(NPCDialogData, NPCDialogVocData, StringQuestData_en / _ko_KR, StringData_en), extracted with
tools/paktool.ps1 into work/tables/. Rerun after a game update to pick up new or changed voice lines.

Columns: dialog, idx, line (dialogue string ID), speaker, en, ko, voice (game asset path), and
ko_seconds / en_words / en_words_per_sec / fit (how well the English fits the Korean clip's length;
ko_seconds is filled for clips already extracted to work/game by vo_batch.py).
"""
import csv, json, os, re, struct, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLES = os.path.join(ROOT, "work", "tables")
NAMES = ["NPCDialogData", "NPCDialogVocData", "StringQuestData_en", "StringQuestData_ko_KR", "StringData_en"]
OUT = os.path.join(ROOT, "voiced_lines.csv")


def table_dir():
    return os.path.join(TABLES, "DS", "Content", "Design", "GameData")


def extract():
    if all(os.path.exists(os.path.join(table_dir(), n + ".table")) for n in NAMES):
        return
    print("build_lines: extracting the dialogue tables from the game paks", flush=True)
    pat = r"GameData/+(" + "|".join(NAMES) + r")\.table$"
    subprocess.run(["pwsh", "-NoProfile", "-File", os.path.join(ROOT, "tools", "paktool.ps1"), "extract",
                    "-Pattern", pat, "-OutDir", TABLES, "-PakFilter", "pakchunk*"], check=True)
    missing = [n for n in NAMES if not os.path.exists(os.path.join(table_dir(), n + ".table"))]
    if missing:
        sys.exit(f"build_lines: not found in the game paks: {missing}")


def main():
    extract()
    load = lambda n: json.load(open(os.path.join(table_dir(), n + ".table"), encoding="utf-8-sig"))["Data"]
    dlg, voc = load("NPCDialogData"), load("NPCDialogVocData")
    qen, qko, sen = load("StringQuestData_en"), load("StringQuestData_ko_KR"), load("StringData_en")
    txt = lambda t, i: (t.get(str(i)) or {}).get("SourceString", "")
    vocmap = {int(k): re.search(r"'([^'.]+)\.", v["NpcDlgVoc"]).group(1).replace("/Game/", "DS/Content/")
              for k, v in voc.items() if v.get("NpcDlgVoc")}
    rows = []
    for d in dlg.values():
        for u in d["DialogInfoUnitArray"]:
            s = u.get("DlgString")
            if not s or s not in vocmap:
                continue
            rows.append(dict(dialog=d["ID"], idx=u["Index"], line=s,
                             speaker=txt(sen, u.get("NpcName")) or txt(qen, u.get("NpcName")) or str(u.get("NpcName")),
                             en=txt(qen, s), ko=txt(qko, s), voice=vocmap[s]))
    for r in rows:
        uexp = os.path.join(ROOT, "work", "game", r["voice"].removeprefix("DS/Content/") + ".uexp")
        try:
            u = open(uexp, "rb").read(); k = u.find(b"ABEU"); rate, n = struct.unpack_from("<II", u, k + 8)
            r["ko_seconds"] = f"{n / rate:.2f}"
        except (FileNotFoundError, struct.error):
            r["ko_seconds"] = ""
        words = len(re.findall(r"[A-Za-z']+", r["en"]))
        r["en_words"] = words
        # a comfortable English pace is about 2.8 words/s; above 3.5 the line is tight for the Korean clip
        r["en_words_per_sec"] = f"{words / float(r['ko_seconds']):.2f}" if r["ko_seconds"] and float(r["ko_seconds"]) > 0 else ""
        r["fit"] = "" if not r["en_words_per_sec"] else ("tight" if float(r["en_words_per_sec"]) > 3.5 else "ok")
    with open(OUT + ".tmp", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    os.replace(OUT + ".tmp", OUT)
    print(f"build_lines: {len(rows)} voiced lines -> {OUT}")


if __name__ == "__main__":
    main()
