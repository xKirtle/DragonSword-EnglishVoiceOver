"""English VO batch pipeline for DragonSword Awakening.

  python tools/vo_batch.py run --quest C1_MQ001 [--speaker Lute] [--wordless-only] [--quality 80] [--force]
  python tools/vo_batch.py pack            # rebuild the pak from everything voiced so far

Stages (each skips work that is already up to date):
  select    lines from voiced_lines.csv whose speaker has voices/<speaker>/voice.json
  extract   the original game SoundWaves (.uasset/.uexp/.ubulk) for those lines   -> work/game/
  decode    the Korean audio, used as each line's emotion reference              -> work/ko/
  generate  English WAVs (only when text/voice/settings changed)                    -> work/wav/
            with each voice's engine: voice.json "generation": {"engine": "CosyVoice-3" | "IndexTTS-2.5"},
            or every voice's with --engine cosyvoice|indextts (run_fast.py too). CosyVoice lines with
            [laughter] get LAUGH_TAKES takes: the first is used, the rest go to the studio to pick from.
  encode    Bink Audio via the UE 5.3 encoder project                            -> work/cooked/
  graft     English audio into the game's own assets                             -> build/root/
  pack      build/zz_EnglishVO-WindowsClient_P.pak from build/root/
Approved takes are pinned ("pinned": true in work/wav/<voice>.json) and never regenerated, even with --force,
unless their text changes:  python tools/vo_batch.py pin <wav file> --voice <voice path>
They can't be remade by rerunning (generation is random), so back them up:
  python tools/vo_batch.py export-picks [picked_takes.zip]     python tools/vo_batch.py import-picks <zip>
Wordless lines ('.....') become short reactions ('Haah...', 'Hmm...', 'Uh...', 'Hm?') chosen per line in
voices/reactions.csv (default by rule); a line with no text in either language keeps the Korean original.
"""
import struct, argparse, csv, hashlib, json, os, re, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402  (config.local.json)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = os.path.join(ROOT, "tools")
WORK = os.path.join(ROOT, "work")
BUILD = os.path.join(ROOT, "build")
PAK = os.path.join(BUILD, "zz_EnglishVO-WindowsClient_P.pak")
INDEXTTS = config.get("indextts_dir")
COSY_PY = os.path.join(config.get("cosyvoice_dir") or "", ".venv", "Scripts", "python.exe")
ALT_TAKES = os.path.join(WORK, "alt_takes")   # extra CosyVoice takes (laughter lines); the studio imports them
COSY_LLM = config.get("cosyvoice_llm") or "rl"
ENGINE = None   # "cosyvoice" / "indextts": every voice uses it (--engine); None: each voice.json decides
VOICEDESIGN_PY = config.voicedesign_python()
COOKED = os.path.join(os.environ["TEMP"], "VOEnc", "Saved", "Cooked", "Windows", "VOEnc", "Content")
EXTS = (".uasset", ".uexp", ".ubulk")


def p(*parts):
    return os.path.join(*parts).replace("/", os.sep)


def sh(cmd, **kw):
    print("  $", " ".join(cmd) if isinstance(cmd, list) else cmd, flush=True)
    r = subprocess.run(cmd, **kw)
    if r.returncode:
        sys.exit(f"command failed ({r.returncode})")


def sha(*parts):
    h = hashlib.sha1()
    for x in parts:
        h.update(x if isinstance(x, bytes) else str(x).encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:16]


def clean_text(t):
    t = re.sub(r"※[^\n]*", "", t)                  # "※..." gameplay hints shown under a line: not spoken
    t = re.sub(r"<[^>]*>", "", t)                       # <orange>, <big>, </> display tags
    t = t.replace("\ufffd", "...").replace("\n", " ")
    t = re.sub(r"[\u2026\u22ef]+", "...", t)          # "…" and "⋯" (used throughout the script) -> plain dots
    t = re.sub(r"-{2,}", "", t)                         # "decided---!!!": trailing dashes made the model add junk
    t = re.sub(r"([!?])[!?]{2,}", r"\1", t)             # "!!!!!!!!!" -> "!"
    t = re.sub(r"\.\.\.([!?]+)", r"\1", t)            # "finally...!" -> "finally!": "...!" made the model add a junk
                                                         # word ("intact, Isma!"); tested: errors 19% -> 1%
    t = re.sub(r"\b([A-Za-z]{1,2})-(?=\1)", "", t, flags=re.I)   # stutters ("R-Really", "I-I"): the model garbles them
    t = re.sub(r"(?i)\b(?:sniff|sob)(?:\s+(?:sniff|sob))*(?=[!.,…]|\s*$)[!.,…]*\s*", "", t)   # written crying: read out as words
    t = re.sub(r"(?<=\w)\s*—\s*(?=[\w\"'])", "... ", t)   # em dash mid-line: A/B on 20 lines, pause there 8/20 -> 16/20
    t = re.sub(r"~+(?=[,.!?…])", "", t)          # "Anne~," -> "Anne,"   (a drawn-out "~" is read as nothing or garbled)
    t = re.sub(r"~+", "!", t)                     # "Yo~ Anne" -> "Yo! Anne"
    t = re.sub(r"\b(y)'?know\b", lambda m: ("You" if m.group(1) == "Y" else "you") + " know", t, flags=re.I)   # "y'know" sounds slurred
    return re.sub(r"\s+", " ", t).strip()


LAUGH_SYL = r"(?:ha+h?|he+h?|ho+h?|ku|fu)"
# written laughter: "Heh heh…", "Hahaha!", "HAHAHAHA", "Heh, heh, heh" (one word of 2+ syllables or 2+ words)
LAUGH = re.compile(rf"(?i)\b(?:{LAUGH_SYL}{{2,}}|{LAUGH_SYL}(?:[\s,-]+{LAUGH_SYL})+)\b[\s.!,…~]*")


CAPS_KEEP = {"BBQ", "OK", "TSK", "I"}   # acronyms CosyVoice should spell out


def cosy_pronunciations():
    """voices/pronounce_cosy.csv: word,say,why -- respellings CosyVoice pronounces right ("Aria" -> "Ahria")."""
    f = os.path.join(ROOT, "voices", "pronounce_cosy.csv")
    return [(r["word"], r["say"]) for r in csv.DictReader(open(f, encoding="utf-8"))] if os.path.exists(f) else []


def clean_text_cosy(t):
    """CosyVoice 3's text: it reads "!!!", "...!", "~", em dashes and contractions as written (test on 30 Johnny/Lute
    lines, 2026-12-11: no more word errors without those rules), but still garbles stutters ("C-Captain" ->
    "see Captain" in 4 of 6 takes), reads written sobbing as words, and reads a dash as "euro" ("WAIT—!!!" ->
    "wait, deputy euro"; C2_MQ012 batch, 2026-12-11): mid-line it becomes "...", before punctuation or at the end
    it goes. Written laughter becomes [laughter]; names it says wrong are respelled (voices/pronounce_cosy.csv)."""
    t = re.sub(r"※[^\n]*", "", t)
    t = re.sub(r"<[^>]*>", "", t)
    t = t.replace("\ufffd", "...").replace("\n", " ")
    t = re.sub(r"[\u2026\u22ef]+", "...", t)
    t = re.sub(r"-{2,}", "", t)
    t = re.sub(r"\b([A-Za-z]{1,2})-(?=\1)", "", t, flags=re.I)
    t = re.sub(r"(?i)\b(?:sniff|sob)(?:\s+(?:sniff|sob))*(?=[!.,…]|\s*$)[!.,…]*\s*", "", t)
    t = re.sub(r"\s*[—–]+\s*(?=[!?.,…]|$)", "", t)              # "WAIT—!!!" -> "WAIT!!!"
    t = re.sub(r"(?<=\w)\s*[—–]+\s*(?=[\w\"'])", "... ", t)   # "hot—already" -> "hot... already"
    t = re.sub(r"\s*[—–]+\s*", " ", t)                          # any other dash
    # read as words ("Heh heh" sounds spoken, not a chuckle); [laughter] laughs ("ha ha ha"), the user's pick
    laughed = LAUGH.sub("[laughter] ", t)
    if re.search(r"[A-Za-z]", re.sub(r"\[[a-z]+\]", "", laughed)):   # a line that is only laughter keeps its words
        t = laughed
    # all caps: short words are spelled out ("WAIT" -> "W-A-T", C2_MQ012 batch 2026-12-11) and caps never made it
    # stress a word, so they are written in normal case; real acronyms stay
    t = re.sub(r"\b[A-Z]{2,}\b", lambda m: m.group(0) if m.group(0) in CAPS_KEEP else m.group(0).capitalize(), t)
    for word, say in cosy_pronunciations():
        t = re.sub(rf"\b{re.escape(word)}\b", say, t)
    return re.sub(r"\s+", " ", t).strip()


def has_words(t):
    return re.search(r"[A-Za-z0-9]", t) is not None


def active_seconds(path):
    """Seconds of a 16-bit WAV louder than a quarter of its peak level (20 ms frames); mirrors tts_line.py."""
    import array, wave
    with wave.open(path) as w:
        ch, sr, raw = w.getnchannels(), w.getframerate(), w.readframes(w.getnframes())
    x = array.array("h", raw)[::ch]
    hop = int(sr * 0.02)
    e = [(sum(v * v for v in x[i:i + hop]) / hop) ** 0.5 for i in range(0, len(x) - hop + 1, hop)]
    top = max(e, default=0)
    return sum(1 for v in e if v > 0.25 * top) * 0.02 if top else 0.0


LAUGH_TAKES = 4        # CosyVoice [laughter] is a roll of the dice (sometimes left out, sometimes a shrug-like "heh"):
                       # lines with it get this many takes by default so there is one to pick (user, 2026-12-11)
REACTION_TAKES = 4     # reactions are retried until one take is a single clean sound (tools/react_check.py)
MIN_EMO_ACTIVE = 0.25  # a Korean clip with less audible sound than this (a tiny breath) is no emotion guide


def load_voices():
    voices = {}
    vdir = os.path.join(ROOT, "voices")
    npc = os.path.join(vdir, "_npc")   # minor NPCs: a pitch/pace variant of a pool voice each (npc_voices.py)
    dirs = [os.path.join(vdir, d) for d in os.listdir(vdir)] + \
           ([os.path.join(npc, d) for d in os.listdir(npc)] if os.path.isdir(npc) else [])
    for dd in dirs:
        f = os.path.join(dd, "voice.json")
        if os.path.exists(f):
            v = json.load(open(f, encoding="utf-8"))
            v["ref_path"] = os.path.join(dd, v["generation"]["speaker"])
            v["ref_hash"] = sha(open(v["ref_path"], "rb").read())
            voices[v["character"]] = v
    npc = os.path.join(vdir, "npc_pool.json")   # minor speakers who are a named character (disguises, "own" voices)
    for spk, x in (json.load(open(npc, encoding="utf-8")).items() if os.path.exists(npc) else []):
        kind, _, who = x.get("voice", "").partition(":")
        if kind in ("own", "cast") and who in voices and spk not in voices:
            voices[spk] = voices[who]
    return voices


SILENT, KEEP_KOREAN = "(silent)", "(keep Korean)"   # reaction choices that are not spoken text
WORDLESS_MUTE = True   # until the wordless review is done, every "....." line is silent (keep-Korean picks still apply)


def max_seconds(text, ko):
    """Longest a take may run before tts_line retries it as a runaway (the model talking on past the
    text): twice the Korean line plus 3 s, and never less than a slow read of the English words."""
    words = len(re.findall(r"[A-Za-z0-9']+", text))
    slow_read = words / 1.6 + 2.5
    return round(max(2.0 * wav_seconds(ko) + 3.0, slow_read) if os.path.exists(ko) else slow_read, 1)


def seg_emotion(e, ko):
    """A segment's emotion from segment_emo: "" (the line's), 8 numbers (an emotion vector), or
    "ko [other clip] [A-B]": the Korean clip of this line, or of another line given by its voice path
    (e.g. one where the actor sounds embarrassed), optionally only seconds A to B of it."""
    if not e:
        return {}
    if e.startswith("ko "):
        import wave
        rest = e[3:].split()
        if rest and not re.fullmatch(r"[\d.]+-[\d.]+", rest[0]):
            ko = p(WORK, "ko", rest.pop(0) + ".wav")
        if not rest:
            return {"emo_audio": ko}
        a, b = (float(x) for x in rest[0].split("-"))
        out = p(WORK, "ko_slices", os.path.basename(ko)[:-4] + f"_{a}-{b}.wav")
        if not os.path.exists(out):
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with wave.open(ko) as r:
                r.setpos(int(a * r.getframerate())); data = r.readframes(int((b - a) * r.getframerate())); prm = r.getparams()
            with wave.open(out, "wb") as w:
                w.setparams(prm); w.writeframes(data)
        return {"emo_audio": out}
    return {"emo_vector": [float(n) for n in e.split()]}


def wav_seconds(path):
    import wave
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


def write_silence(out, like):
    """A silent WAV as long as the clip `like` (the Korean line), so the dialogue keeps its timing."""
    import wave
    with wave.open(like) as w:
        sr, n = w.getframerate(), w.getnframes()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with wave.open(out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(b"\0\0" * n)


def reaction_text(voice, en, picks):
    """Wordless lines ('.....') become short English reactions; voices/reactions.csv holds per-line choices."""
    if voice in picks and (picks[voice] == KEEP_KOREAN or not WORDLESS_MUTE):
        return None if picks[voice] == KEEP_KOREAN else picks[voice]
    if not en.strip():
        return None                      # no text in either language: real speech, keep Korean
    if WORDLESS_MUTE:
        return SILENT
    if "?" in en:
        return "Hm?"
    if "!" in en:
        return "Oh!"
    return "Hmm..."                      # default until a line is reviewed in reactions.csv


def engine_of(v):
    """The engine that voices this voice: ENGINE if set, else voice.json generation.engine."""
    if ENGINE: return ENGINE
    return "cosyvoice" if (v or {}).get("generation", {}).get("engine", "").lower().startswith("cosy") else "indextts"


_REF_TEXT = {}


def ref_text_of(voices, speaker):
    """Transcript of a voice's reference clip (CosyVoice clones much better with it); an NPC variant (a pitch/pace
    change of a pool voice, voices/_npc) says the same words as its source, so it uses the source's."""
    v = voices[speaker]
    if v.get("reference_text"): return v["reference_text"]
    src = v.get("variant_of")
    if src not in _REF_TEXT:
        _REF_TEXT[src] = next((o.get("reference_text") for o in voices.values() if o.get("character") == src), None)
    return _REF_TEXT[src]


def select(a, voices):
    extra_voices = {r["voice"] for r in load_extra()}
    rows = list(csv.DictReader(open(os.path.join(ROOT, "voiced_lines.csv"), encoding="utf-8-sig")))
    # a few clips are reused by a later scene under a longer subtitle (e.g. "Hahahaha!" then "Hahahaha! We're
    # the ONLY crew..."); the clip was recorded for the first row, so that row's text is the one voiced
    first = set()
    rows = [r for r in rows if not (r["voice"] in first or first.add(r["voice"]))]
    # per-line speaker fixes, e.g. "???" lines whose Korean voice shows who is speaking
    lf = os.path.join(ROOT, "voices", "line_speakers.csv")
    real = {r["voice"]: r["speaker"] for r in csv.DictReader(open(lf, encoding="utf-8"))} if os.path.exists(lf) else {}
    rows = [dict(r, speaker=real[v], shown_as=r["speaker"]) if (v := r["voice"].removeprefix("DS/Content/")) in real else r
            for r in rows]
    # per-line text for clips whose row has no subtitle (transcribed from the Korean clip)
    tf = os.path.join(ROOT, "voices", "line_text.csv")
    said = {r["voice"]: r for r in csv.DictReader(open(tf, encoding="utf-8"))} if os.path.exists(tf) else {}
    rows = [dict(r, en=said[v]["en"], ko=said[v]["ko"]) if (v := r["voice"].removeprefix("DS/Content/")) in said
            and not r["en"].strip() else r for r in rows]
    sf_ = os.path.join(ROOT, "voices", "spoken_text.csv")   # voice,text,emo_alpha,why: per-line fixes from review
    spoken = {r["voice"]: r for r in csv.DictReader(open(sf_, encoding="utf-8"))} if os.path.exists(sf_) else {}
    rf = os.path.join(ROOT, "voices", "reactions.csv")
    picks = {r["voice"]: r["text"] for r in csv.DictReader(open(rf, encoding="utf-8"))} if os.path.exists(rf) else {}
    if a.quest:
        rows = [r for r in rows if f"/{a.quest}/" in r["voice"]]
    if a.speaker:
        rows = [r for r in rows if r["speaker"] == a.speaker]
    npc = json.load(open(os.path.join(ROOT, "voices", "npc_pool.json"), encoding="utf-8"))
    crowd = {k for k, v in npc.items() if v.get("voice") == "crowd"}
    keep = {k for k, v in npc.items() if v.get("voice") == "keep"}   # monsters etc.: Korean on purpose
    cf = os.path.join(ROOT, "voices", "crowd_lines.json")
    crowd_text = json.load(open(cf, encoding="utf-8")) if os.path.exists(cf) else {}
    lines, keep_ko, uncast = [], [], {}
    for r in rows:
        voice = r["voice"].removeprefix("DS/Content/")
        if voice in extra_voices:   # built as a new clip from voices/extra_lines.csv instead
            continue
        if r["speaker"] in keep or (r["speaker"] in crowd and crowd_text.get(voice.split("/")[-1]) == KEEP_KOREAN):
            keep_ko.append(voice); continue
        if r["speaker"] in crowd:   # made by crowd_lines.py, not by a single voice
            lines.append(dict(r, text=clean_text(r["en"]), voice=voice, reaction=False, crowd=True)); continue
        cosy = engine_of(voices.get(r["speaker"])) == "cosyvoice"
        text = clean_text_cosy(r["en"]) if cosy else clean_text(r["en"])
        sp = spoken.get(voice)
        if sp and (sp.get("engine") == "cosyvoice") == cosy:   # wording the engine says more cleanly; the subtitle
            # is unchanged. A row is for one engine: IndexTTS workarounds ("it is", segments) are not CosyVoice's.
            text, r = sp["text"], dict(r, emo_alpha=sp.get("emo_alpha") or "", emo_vector=sp.get("emo_vector") or "",
                                       seg_emo=sp.get("segment_emo") or "", gap=sp.get("gap") or "",
                                       instruct=sp.get("instruct") or "")
            if cosy: text = clean_text_cosy(text)
        wordless = not has_words(text)
        if wordless:
            text = reaction_text(voice, r["en"], picks)
        elif a.wordless_only:
            continue
        if text is None:
            keep_ko.append(voice)
        elif r["speaker"] not in voices:
            uncast[r["speaker"]] = uncast.get(r["speaker"], 0) + 1
        else:
            lines.append(dict(r, text=text, voice=voice, reaction=wordless))
    for r in load_extra():   # lines the Korean game never voiced (e.g. Grandpa's letter): new assets
        if (a.quest and f"/{a.quest}/" not in r["voice"]) or (a.speaker and r["speaker"] != a.speaker) or a.wordless_only:
            continue
        if r["speaker"] not in voices:
            uncast[r["speaker"]] = uncast.get(r["speaker"], 0) + 1
        else:
            lines.append(r)
    if getattr(a, "banks", False) and not (a.quest or a.wordless_only):
        lines += bank_lines(voices, a.speaker)
    return lines, keep_ko, uncast


def chunked(base):
    """A streamed SoundWave whose audio is split into several bulk chunks (the long profile monologues in the
    voice banks): its .uasset has no single bulk-size pair matching the .ubulk. False if not extracted yet.
    graft_voice.py handles these (graft_chunked); kept for checks."""
    if not os.path.exists(base + ".uasset") or not os.path.exists(base + ".ubulk"): return False
    pair = struct.pack("<Q", os.path.getsize(base + ".ubulk")) * 2
    return open(base + ".uasset", "rb").read().count(pair) != 1


def bank_lines(voices, speaker=None):
    """Voice-bank clips (callouts, grunts: Sound/Voice/PC_*, Mon_*...) whose English take is in use in the studio:
    packed like dialogue, at their character's dialogue level. Clips with no take in use keep the Korean."""
    import voice_banks
    out = []
    for c in voice_banks.load():
        v = c["v"]; side = p(WORK, "wav", v + ".json")
        if not os.path.exists(side) or not os.path.exists(p(WORK, "wav", v + ".wav")): continue
        meta = json.load(open(side))
        if not meta.get("pinned"): continue
        who = voice_banks.name(c["bank"]).replace(" (awakened)", "")
        if speaker and who != speaker: continue
        out.append({"voice": v, "speaker": who, "text": meta["text"], "reaction": False, "bank": True,
                    "l10n_only": bool(c.get("l10n"))})
    return out


def load_extra():
    """voices/extra_lines.csv: dlg_id, voice (new asset path), speaker, text, emo_vector (8 numbers), note."""
    f = os.path.join(ROOT, "voices", "extra_lines.csv")
    if not os.path.exists(f):
        return []
    return [dict(r, extra=True, reaction=False, emo_vector=[float(x) for x in r["emo_vector"].split()])
            for r in csv.DictReader(open(f, encoding="utf-8"))]


MISSING = set()   # voice paths the game has no clip for (filled by extract)


L10N_LIST = p(WORK, "l10n_voice_list.tsv")   # paktool list of DS/Content/L10N/<culture>/Sound/Voice/*.uasset


def l10n_variants():
    """{voice path: [cultures]}: clips the game also ships as localized assets (L10N/en, ja-JP, ko-KR: the playable
    characters' voice banks, 4,051 each). The game loads the copy for its current language, so each copy is grafted."""
    if not os.path.exists(L10N_LIST):
        with open(L10N_LIST, "w", encoding="utf-8") as f:
            subprocess.run(["pwsh", "-NoProfile", "-File", p(T, "paktool.ps1"), "list", "-Pattern",
                            r"^DS/Content/L10N/[^/]+/Sound/Voice/.*\.uasset$", "-PakFilter", "pakchunk20*"], stdout=f, check=True)
    out = {}
    for line in open(L10N_LIST, encoding="utf-8"):
        m = re.match(r"[^\t]*\tDS/Content/L10N/([^/]+)/(Sound/Voice/.+)\.uasset\t", line)
        if m: out.setdefault(m.group(2), []).append(m.group(1))
    return out


def extract(lines):
    extract_base(lines)
    var = l10n_variants()
    need = [(c, l["voice"]) for l in lines if l["voice"] not in MISSING for c in var.get(l["voice"], [])
            if not all(os.path.exists(p(WORK, "game", "L10N", c, l["voice"] + e)) for e in EXTS)]
    if not need:
        return
    print(f"extract: {len(need)} localized copies from the game paks", flush=True)
    # the whole localized voice folder (12k assets, most of them ours): a list of names would pass Windows' command-line limit
    sh(["pwsh", "-NoProfile", "-File", p(T, "paktool.ps1"), "extract", "-Pattern", r"^DS/Content/L10N/[^/]+/Sound/Voice/",
        "-OutDir", p(WORK, "game_raw"), "-PakFilter", "pakchunk20*"])
    for c, v in need:
        for e in EXTS:
            src = p(WORK, "game_raw", "DS", "Content", "L10N", c, v + e)
            if not os.path.exists(src):
                sys.exit(f"missing after extract: {src}")
            os.makedirs(os.path.dirname(p(WORK, "game", "L10N", c, v + e)), exist_ok=True)
            shutil.copyfile(src, p(WORK, "game", "L10N", c, v + e))


def extract_base(lines):
    need = [l for l in lines if not l.get("extra") and not l.get("l10n_only")
            and not all(os.path.exists(p(WORK, "game", l["voice"] + e)) for e in EXTS)]
    if not need:
        return
    names = "|".join(re.escape(l["voice"].split("/")[-1]) for l in need)
    pat = rf"/({names})\.(uasset|uexp|ubulk)$"
    print(f"extract: {len(need)} lines from the game paks", flush=True)
    sh(["pwsh", "-NoProfile", "-File", p(T, "paktool.ps1"), "extract", "-Pattern", pat,
        "-OutDir", p(WORK, "game_raw"), "-PakFilter", "pakchunk*"])
    for l in need:  # the paks mount at DS/Content/ -> flatten to work/game/<voice>
        if not os.path.exists(p(WORK, "game_raw", "DS", "Content", l["voice"] + ".uasset")):
            # the dialogue table names a clip the game never shipped (silent in Korean too): skip it
            print(f"  not in the game, skipped: {l['voice']}", flush=True)
            MISSING.add(l["voice"]); continue
        for e in EXTS:
            src = p(WORK, "game_raw", "DS", "Content", l["voice"] + e)
            if not os.path.exists(src):
                sys.exit(f"missing after extract: {src}")
            os.makedirs(os.path.dirname(p(WORK, "game", l["voice"] + e)), exist_ok=True)
            shutil.copyfile(src, p(WORK, "game", l["voice"] + e))


def game_channels(l):
    """How many channels the game's asset for a line has (byte 5 of its Bink header), 1 when there's no asset.
    Nearly all are mono; a cutscene scene track and one of Johnny's laughs are stereo, and a mono stream grafted into
    a stereo SoundWave plays nothing at all."""
    f = game_asset(l) + ".uexp"
    if l.get("extra") or not os.path.exists(f): return 1
    e = open(f, "rb").read(); k = e.find(b"ABEU")
    return e[k + 5] if k >= 0 else 1


def game_asset(l):
    """The game's asset for a line (no extension). Some voice-bank clips ship only as localized copies
    (L10N/<culture>/Sound/Voice/PC_*: 1,719 emotes, system, arena and skill lines, the same Korean audio in every
    culture); those are marked "l10n" in work/voice_banks/clips.json, decoded from the ko-KR copy and grafted into
    each localized copy only."""
    if l.get("l10n_only"):
        return p(WORK, "game", "L10N", "ko-KR", l["voice"])
    return p(WORK, "game", l["voice"])


def decode(lines):
    vg = p(T, "vgmstream", "vgmstream-cli.exe")
    for l in lines:
        if l.get("extra"):
            continue
        out = p(WORK, "ko", l["voice"] + ".wav")
        if os.path.exists(out):
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        ueba = out[:-4] + ".ueba"
        subprocess.run([sys.executable, "-I", p(T, "binka_to_ueba.py"), game_asset(l), ueba, "J"], check=True)
        subprocess.run([vg, "-o", out, ueba], check=True, stdout=subprocess.DEVNULL)
        os.remove(ueba)
    print(f"decode: Korean emotion references ready for {len(lines)} lines", flush=True)


def generate(lines, voices, force):
    jobs = plan(lines, voices, force)
    run_jobs(lines, jobs)


def same_words(a, b):
    """Texts equal but for the engine's tags: ElevenLabs takes say [laughs]/[exhales] where CosyVoice text has
    [laughter]/[breath], and the "|" segment marks are CosyVoice's alone."""
    n = lambda t: re.sub(r"\s+", " ", (t or "").replace("[laughter]", "[laughs]").replace("[breath]", "[exhales]").replace("|", " ")).strip()
    if n(a) == n(b): return True
    # an ElevenLabs take's delivery tags ("[worried] Be careful...") aren't words: the same line said another way
    bare = lambda t: re.sub(r"\s+", " ", re.sub(r"[^\w\s']", " ", re.sub(r"\[[^\]]*\]", " ", n(t)))).strip()   # and punctuation
    if bare(a) == bare(b): return True
    import difflib   # a respelling or a capital letter ("Tsk" said as "Tesk") is not a new line: keep the pick
    return difflib.SequenceMatcher(None, bare(a).lower(), bare(b).lower()).ratio() >= 0.95


def plan(lines, voices, force, keep_pinned=True):
    """Set each line's hash, write silent lines and crowd mixes, and return the TTS jobs still to do."""
    crowd = [l for l in lines if l.get("crowd")]
    if crowd:   # several designed voices layered (crowd_lines.py runs on the voice-design venv)
        sh([VOICEDESIGN_PY, "-I", p(T, "crowd_lines.py")] + (["--force"] if force else []))
        for l in crowd:
            l["hash"] = json.load(open(p(WORK, "wav", l["voice"] + ".json")))["hash"]
    jobs = []
    for l in lines:
        if l.get("crowd"): continue
        if l.get("bank"):   # a voice-bank take picked in the studio (bank_lines): nothing to generate
            l["hash"] = json.load(open(p(WORK, "wav", l["voice"] + ".json")))["hash"]; continue
        v = voices[l["speaker"]]; g = v["generation"]
        ko = p(WORK, "ko", l["voice"] + ".wav")
        cosy = engine_of(v) == "cosyvoice"
        if cosy:   # CosyVoice 3: follows the reference clip's delivery (no Korean emotion), clones from its transcript
            l["text"] = re.sub(r"\s*\|\s*", " ", l["text"])
            ref_text = ref_text_of(voices, l["speaker"])
            # an NPC variant's pace is part of who it is (voices/_npc); a main voice's duration_factor was an IndexTTS fix
            speed = round(1 / g["duration_factor"], 3) if v.get("variant_of") and g.get("duration_factor") else 1.0
            takes = LAUGH_TAKES if "[laughter]" in l["text"] else 1
            l["hash"] = sha("cosyvoice", COSY_LLM, l["text"], v["ref_hash"], ref_text, l.get("instruct") or "", speed, takes)
        else:
            if isinstance(l.get("emo_vector"), str):   # from spoken_text.csv: "happy angry sad afraid disgusted melancholic surprised calm"
                l["emo_vector"] = [float(x) for x in l["emo_vector"].split()] or None
            use_emo = not l.get("extra") and not l.get("emo_vector") and g.get("emotion") == "korean_line" \
                and active_seconds(ko) >= MIN_EMO_ACTIVE
            if g.get("exclaim_pause") and "|" not in l["text"]:   # voice.json: this voice runs through "!" mid-line
                l["text"] = re.sub(r"!\s+(?=[\w\"'])", "! ... ", l["text"])
            alpha = float(l["emo_alpha"]) if l.get("emo_alpha") else g.get("emo_alpha")   # spoken_text.csv may raise it
            l["hash"] = sha(g["engine"], l["text"], v["ref_hash"], alpha, g.get("duration_factor"),
                            g.get("emotion") if use_emo else "none", "react_check v1" if l["reaction"] else "",
                            *([l["emo_vector"]] if l.get("emo_vector") else []),   # only new lines: keeps older hashes valid
                            *([l.get("seg_emo"), l.get("gap")] if "|" in l["text"] else []))
        side = p(WORK, "wav", l["voice"] + ".json")
        meta = json.load(open(side)) if os.path.exists(side) else {}
        if keep_pinned and meta.get("pinned") and same_words(meta.get("text"), l["text"]) and os.path.exists(p(WORK, "wav", l["voice"] + ".wav")):
            l["hash"] = meta["hash"]; continue   # a take the user approved: keep it until its text changes
        if not force and meta.get("hash") == l["hash"] \
                and os.path.exists(p(WORK, "wav", l["voice"] + ".wav")):
            continue
        if l["text"] == SILENT:
            write_silence(p(WORK, "wav", l["voice"] + ".wav"), ko)
            json.dump({"hash": l["hash"], "text": l["text"], "speaker": l["speaker"], "time": time.strftime("%Y-%m-%d %H:%M")},
                      open(p(WORK, "wav", l["voice"] + ".json"), "w"))
            continue
        sidecar = {"hash": l["hash"], "text": l["text"], "speaker": l["speaker"]}   # the worker marks each line done
        if cosy:
            j = {"voice": l["voice"], "engine": "cosyvoice", "text": l["text"], "ref_wav": v["ref_path"], "ref_text": ref_text,
                 "speed": speed, "takes": takes, "max_seconds": max_seconds(l["text"], ko), "sidecar": sidecar}
            if l.get("instruct"): j["instruct"] = l["instruct"]
        else:
            j = {"voice": l["voice"], "text": l["text"], "speaker": v["ref_path"],
                 "duration_factor": g.get("duration_factor", 1.0),
                 "sidecar": sidecar}
            if "|" in l["text"]:   # spoken_text.csv: "first part | second part" -> generated apart, joined with a pause
                texts = [t.strip() for t in l["text"].split("|")]
                vecs = [x.strip() for x in (l.get("seg_emo") or "").split("|")] + [""] * len(texts)
                j["segments"] = [dict(text=t, **seg_emotion(e, ko)) for t, e in zip(texts, vecs)]
                j["text"] = " ".join(texts); j["gap"] = float(l.get("gap") or 0.3)
            j["max_seconds"] = max_seconds(l["text"], ko)
            if l["reaction"]:
                j["takes"] = REACTION_TAKES
            if l.get("emo_vector"):
                j["emo_vector"] = l["emo_vector"]
            if use_emo:
                j["emotion"] = ko; j["emo_alpha"] = alpha if alpha is not None else 0.6
        jobs.append(j)
    print(f"generate: {len(jobs)} of {len(lines)} lines need (re)generating", flush=True)
    return jobs


def start_workers(jobs, out, workers, name):
    """Start the generators for jobs (each engine in its own environment), `workers` per engine, jobs dealt out
    round-robin in their order; returns the processes. Worker n of an engine logs to work/<name>_<engine>_w<n>.log."""
    procs = []
    for eng in ("indextts", "cosyvoice"):
        js = [j for j in jobs if j.get("engine", "indextts") == eng]
        for w in range(min(workers, len(js))):
            jf = p(WORK, f"{name}_{eng}_w{w}.jsonl")
            open(jf, "w", encoding="utf-8").write("\n".join(json.dumps(j) for j in js[w::workers]))
            if eng == "cosyvoice":
                cmd, cwd = [COSY_PY, "-I", p(T, "cosy_line.py"), "--jobs", jf, "--out", out], ROOT
            else:
                cmd, cwd = ["python", "-m", "uv", "run", "python", p(T, "tts_line.py"), "--jobs", jf, "--out", out], INDEXTTS
            procs.append(subprocess.Popen(cmd, cwd=cwd, stdout=open(jf[:-6] + ".log", "a", encoding="utf-8"),
                                          stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONIOENCODING="utf-8")))
    return procs


def run_jobs(lines, jobs):
    if jobs:
        flags = p(WORK, "wav", "_flagged.txt")
        if os.path.exists(flags): os.remove(flags)
        for pr in start_workers(jobs, p(WORK, "wav"), 1, "jobs"):
            if pr.wait(): sys.exit(f"generator failed ({pr.returncode}): see work/jobs_*.log")
        byvoice = {l["voice"]: l for l in lines}
        for j in jobs:
            l = byvoice[j["voice"]]
            json.dump({"hash": l["hash"], "text": l["text"], "speaker": l["speaker"], "time": time.strftime("%Y-%m-%d %H:%M")},
                      open(p(WORK, "wav", l["voice"] + ".json"), "w"))
        if os.path.exists(flags):
            print("generate: FLAGGED for listening (no clean take):\n  " + open(flags, encoding="utf-8").read().replace("\n", "\n  "), flush=True)


LEVEL_VERSION = "limiter -13"   # part of the cook key: changing how level.py shapes audio re-encodes


def level_gains(lines):
    """{voice: gain dB} from tools/level.py: one gain per voice design (engine + reference), peaks kept under -1 dBFS."""
    voices = load_voices(); job = {"all": []}
    # each voice's median comes from ALL its lines, not just the ones being encoded now (encode() runs a batch of
    # folders at a time, and a gain must not depend on which batch a line falls in)
    class Every: quest = None; speaker = None; wordless_only = False; banks = True
    want = {l["voice"] for l in lines}
    every = {l["voice"]: l for l in select(Every, voices)[0]}
    every.update({l["voice"]: l for l in lines})
    for l in every.values():
        side = p(WORK, "wav", l["voice"] + ".json")
        eng = (json.load(open(side)).get("engine") if os.path.exists(side) else None) or "batch"
        ref = voices.get(l.get("speaker"), {}).get("ref_path")
        group = None if l.get("crowd") or not ref else f"{eng}:{os.path.dirname(ref)}"
        job["all"].append({"voice": l["voice"], "group": group, "follow": bool(l.get("bank"))})
    f = p(WORK, "level_job.json"); json.dump(job, open(f, "w"))
    r = subprocess.run([VOICEDESIGN_PY, "-I", p(T, "level.py"), "gains", f], capture_output=True, text=True)
    if r.returncode: sys.exit("level.py failed: " + r.stderr[-500:])
    out = json.loads(r.stdout.strip().splitlines()[-1])
    return {v: g for v, g in out.items() if v in want}


def encode(lines, quality):
    stale = []
    gain = level_gains(lines)
    for l in lines:
        l["gain"] = gain.get(l["voice"], 0.0); l["channels"] = game_channels(l)
        side = p(WORK, "cooked", l["voice"] + ".json")
        key = sha(l["hash"], quality, l["gain"], LEVEL_VERSION, *([f"{l['channels']}ch"] if l["channels"] != 1 else []))
        l["ckey"] = key
        if not (os.path.exists(side) and json.load(open(side))["key"] == key):
            stale.append(l)
    print(f"encode: {len(stale)} of {len(lines)} lines need encoding (quality {quality})", flush=True)
    if not stale:
        return
    stage = p(os.environ["TEMP"], "VOEnc_src")
    shutil.rmtree(stage, ignore_errors=True)
    job = {"stage": stage, "items": [{"voice": l["voice"], "gain": l["gain"], "channels": l["channels"]} for l in stale]}   # levelled copies
    f = p(WORK, "level_job.json"); json.dump(job, open(f, "w"))
    r = subprocess.run([VOICEDESIGN_PY, "-I", p(T, "level.py"), "apply", f], capture_output=True, text=True)
    if r.returncode: sys.exit("level.py failed: " + r.stderr[-500:])
    log = p(WORK, "encode.log")
    with open(log, "w", encoding="utf-8", errors="replace") as f:
        r = subprocess.run(["pwsh", "-NoProfile", "-File", p(T, "VOEncoder", "encode.ps1"), "-WavRoot", stage,
                            "-Quality", str(quality)], stdout=f, stderr=subprocess.STDOUT)
    if r.returncode:
        sys.exit(f"encoder failed, see {log}")
    for l in stale:
        for e in EXTS:
            src = p(COOKED, l["voice"] + e)
            if not os.path.exists(src):
                sys.exit(f"encoder produced no {src}; see {log}")
            dst = p(WORK, "cooked", l["voice"] + e); os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
        json.dump({"key": l["ckey"]}, open(p(WORK, "cooked", l["voice"] + ".json"), "w"))


LIPSYNC_RAW = p(WORK, "lipsync_raw", "DS", "Content")   # the game's Korean lip-sync assets (<voice>_KO)


def bink_seconds(base):
    k = open(base + ".uexp", "rb").read(); t = k.find(b"ABEU")
    rate, n = struct.unpack_from("<II", k, t + 8)
    return n / rate


def graft_lipsync(lines):
    """Ship each dialogue line's lip-sync asset retimed to the English take. The game stops a line's sound when its
    lip-sync keys end (at the Korean length), which cut off English lines that run longer (1,498 of them, Dec 2026)."""
    import lipsync
    if not os.path.isdir(p(LIPSYNC_RAW, "Sound", "Voice", "Quest_Voice")):
        sh(["pwsh", "-NoProfile", "-File", p(T, "paktool.ps1"), "extract", "-Pattern", r"/Quest_Voice/.*_KO\.(uasset|uexp)$",
            "-OutDir", p(WORK, "lipsync_raw"), "-PakFilter", "pakchunk8*"])
    n = skipped = 0
    for l in lines:
        src = p(LIPSYNC_RAW, l["voice"] + "_KO")
        if l.get("extra") or l["voice"] in MISSING or not os.path.exists(src + ".uexp"): continue
        ko, en = bink_seconds(p(WORK, "game", l["voice"])), bink_seconds(p(WORK, "cooked", l["voice"]))
        e = open(src + ".uexp", "rb").read()
        try:
            out = lipsync.retime(e, en / ko)
            if lipsync.times(out)[-1] < en + 0.1:   # the sound plays until the last key: end it after the English
                out = lipsync.set_last(out, en + 0.1)
        except AssertionError:
            skipped += 1; continue
        dst = p(BUILD, "root", l["voice"] + "_KO"); os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src + ".uasset", dst + ".uasset"); open(dst + ".uexp", "wb").write(out); n += 1
    print(f"lip-sync: {n} assets retimed to the English length ({skipped} unreadable, left Korean)", flush=True)


def graft(lines):
    import graft_voice
    var = l10n_variants(); n = 0
    for l in lines:
        out = p(BUILD, "root", l["voice"]); os.makedirs(os.path.dirname(out), exist_ok=True)
        if l.get("extra"):   # no game asset to graft into: the editor-cooked asset is complete
            for e in EXTS:
                shutil.copyfile(p(WORK, "cooked", l["voice"] + e), out + e)
            continue
        if not l.get("l10n_only"):
            graft_voice.graft_any(p(WORK, "game", l["voice"]), p(WORK, "cooked", l["voice"]), out)
        for c in var.get(l["voice"], []):   # the localized copies the game loads instead, per its language
            graft_voice.graft_any(p(WORK, "game", "L10N", c, l["voice"]), p(WORK, "cooked", l["voice"]),
                                  p(BUILD, "root", "L10N", c, l["voice"])); n += 1
    print(f"graft: {len(lines)} lines placed in build/root, plus {n} localized copies", flush=True)
    graft_lipsync(lines)


VOC_TABLE = "Design/GameData/NPCDialogVocData.table"
DLG_TABLE = "Design/GameData/NPCDialogData.table"
VOC_XML = "__GeneratedGameData__/Server/XML/GameData/NPCDialogVocData.xml"


def game_xml(rel):
    """The game's server XML copy of a table (pakchunk109, at its GameData// path)."""
    src = p(WORK, "game_raw", "DS", "Content", rel.replace("GameData/", "GameData//"))
    if not os.path.exists(src):
        name = rel.split("/")[-1]
        sh(["pwsh", "-NoProfile", "-File", p(T, "paktool.ps1"), "extract", "-Pattern", rf"XML/GameData//{re.escape(name)}$",
            "-OutDir", p(WORK, "game_raw"), "-PakFilter", "pakchunk109*"])
    return open(src, encoding="utf-8", newline="").read()


def game_table(rel):
    """The game's copy of a data table (extracted once from its pak's Design/GameData// path)."""
    src = p(WORK, "game", rel)
    if not os.path.exists(src):
        name = rel.split("/")[-1]
        sh(["pwsh", "-NoProfile", "-File", p(T, "paktool.ps1"), "extract", "-Pattern", rf"GameData//{re.escape(name)}$",
            "-OutDir", p(WORK, "game_raw"), "-PakFilter", "pakchunk108*"])
        os.makedirs(os.path.dirname(src), exist_ok=True)
        shutil.copyfile(p(WORK, "game_raw", "DS", "Content", "Design", "GameData", "", name), src)
    return open(src, encoding="utf-8-sig", newline="").read()


def int32(n):
    return (n + 2 ** 31) % 2 ** 32 - 2 ** 31


def patch_table():
    """Point the game at the new assets of extra lines (voices/extra_lines.csv) that are built. route:
      ""      fill the line's existing empty row in NPCDialogVocData (key = dialog ID * 100 + position; Grandpa's letter)
      add     add that row (a conversation with no voice rows at all)
      row64   add that row under a key past int32 (10-digit dialog IDs: tested 12 Dec, silent)
      row32   add the row under the key wrapped to int32 (tested 12 Dec, silent)
      unit    set the line's own NpcDlgVoc in NPCDialogData (tested 12 Dec, silent)
      mod     no table edit: tools/ue4ss/EnglishVO plays the clip when the line's text is on screen (voice_mod_table)
    dlg_id is the row key, or for the other routes "dialog ID:position:string ID"."""
    extra = [l for l in load_extra() if os.path.exists(p(BUILD, "root", l["voice"] + ".uasset"))
             and (l.get("route") or "") != "mod"]   # mod: no table edit, the UE4SS voice mod plays the clip
    outs = {t: p(BUILD, "root", t) for t in (VOC_TABLE, DLG_TABLE)}
    for o in outs.values():
        if os.path.exists(o): os.remove(o)
    if not extra:
        return
    text = {VOC_TABLE: game_table(VOC_TABLE)}
    for l in extra:
        name = l["voice"].split("/")[-1]
        ref = f"/Script/Engine.SoundWave'/Game/{l['voice']}.{name}'"
        route = l.get("route") or ""
        if route == "unit":
            if DLG_TABLE not in text: text[DLG_TABLE] = game_table(DLG_TABLE)
            sid = l["dlg_id"].split(":")[2]
            row = re.compile(r'("DlgString": %s,\s*"NpcDlgVoc": )"([^"]*)"' % sid)
            hits = row.findall(text[DLG_TABLE])
            if len(hits) != 1: sys.exit(f"dialog table: string {sid} found {len(hits)} times")
            text[DLG_TABLE] = row.sub(lambda m: m.group(1) + json.dumps(ref), text[DLG_TABLE])
            continue
        if route in ("add", "row64", "row32"):
            d, pos, _ = l["dlg_id"].split(":")
            key = int(d) * 100 + int(pos)
            if route == "row32": key = int32(key)
            t = text[VOC_TABLE]
            if f'"{key}": {{' in t: sys.exit(f"table: row {key} already exists")
            nl = "\r\n" if "\r\n" in t else "\n"
            entry = (f'    "{key}": {{{nl}      "ID": {key},{nl}      "NpcDlgVoc": {json.dumps(ref)},{nl}'
                     f'      "NpcDlgLipSync": "",{nl}      "LipSyncNpcID": 0{nl}    }}')
            end = t.rstrip().rstrip("}").rstrip().rstrip("}").rstrip()   # before the closing of "Data" and the file
            text[VOC_TABLE] = end + "," + nl + entry + nl + "  }" + nl + "}" + t[len(t.rstrip()):]
            continue
        t = text[VOC_TABLE]
        row = re.compile(r'("ID": %s,\s*"NpcDlgVoc": )"([^"]*)"' % l["dlg_id"])
        m = row.search(t)
        if not m:
            sys.exit(f"table: no row for {l['dlg_id']}")
        if m.group(2).endswith(f"'/Game/{l['voice']}.{name}'"):
            continue   # the table already names this asset (a clip the game listed but never shipped)
        if m.group(2) != "":
            sys.exit(f"table: {l['dlg_id']} already has a voice ({m.group(2)}); not overriding")
        text[VOC_TABLE] = t[:m.start()] + m.group(1) + json.dumps(ref) + t[m.end():]
    added = [l for l in extra if (l.get("route") or "") in ("add", "row64", "row32")]
    xml_out = p(BUILD, "root", VOC_XML); alias = p(BUILD, "root", "_pakaliases.txt")
    for o in (xml_out, alias):
        if os.path.exists(o): os.remove(o)
    if added:   # the server XML copy lists the rows by ID too: a new row may need to be there to be looked up
        x = game_xml(VOC_XML)
        close = "</ns3:NPCDialogVocDataMap>"
        assert x.rstrip().endswith(close)
        nl = "\r\n" if "\r\n" in x else "\n"
        rows = ""
        for l in added:
            d, pos, _ = l["dlg_id"].split(":"); key = int(d) * 100 + int(pos)
            if l["route"] == "row32": key = int32(key)
            name = l["voice"].split("/")[-1]
            ref = f"/Script/Engine.SoundWave'/Game/{l['voice']}.{name}'"
            rows += (f'\t<ns3:NPCDialogVocData ns3:ID="{key}" ns3:Memo="" ns3:NpcDlgVoc="{ref}"'
                     f' ns3:NpcDlgLipSync="" ns3:LipSyncNpcID="" ns3:Memo2=""/>{nl}')
        i = x.rstrip().rindex(close)
        x = x[:i] + rows + x[i:]
        os.makedirs(os.path.dirname(xml_out), exist_ok=True)
        open(xml_out, "w", encoding="utf-8", newline="").write(x)
        # ship it at the pak's own double-slash path too (pakwriter aliases)
        open(alias, "w", encoding="utf-8").write(f"{VOC_XML}\t{VOC_XML.replace('GameData/', 'GameData//')}\n")
    for rel, t in text.items():
        json.loads(t.lstrip("﻿"))   # still valid JSON
        os.makedirs(os.path.dirname(outs[rel]), exist_ok=True)
        open(outs[rel], "w", encoding="utf-8-sig", newline="").write(t)
    # Tested in-game (2026-12-11): the game reads the tables at the single-slash path above.
    # The pak's own copy sits at Design/GameData//<name>, which the game does NOT read when overridden,
    # and with all copies shipped the server XML copies were not the ones heard, so only this one is shipped.
    print(f"table: {len(extra)} new lines added ({', '.join(sorted({l.get('route') or 'fill' for l in extra}))})", flush=True)


MOD_TABLE = p(ROOT, "tools", "ue4ss", "EnglishVO", "Scripts", "lines.lua")


def mod_key(text):
    """The voice mod's lookup key for a line: its text without rich-text tags and without any whitespace (the panel
    wraps a line into rows, so its spaces and line breaks are not reliable). The mod builds the same key on screen."""
    return re.sub(r"\s+", "", re.sub(r"<[^>]*>", "", text))


def voice_mod_table():
    """Write the voice mod's text -> clip table from the extra lines with route "mod" that are built. The key is the
    game's own English text (StringQuestData_en, string ID from dlg_id "dialog:position:string"), and a text that
    a voiced line also shows is left out, so the mod never plays over the game's own voice."""
    lines = [l for l in load_extra() if l.get("route") == "mod" and os.path.exists(p(BUILD, "root", l["voice"] + ".uasset"))]
    strings = json.load(open(p(WORK, "tables", "DS", "Content", "Design", "GameData", "StringQuestData_en.table"),
                             encoding="utf-8-sig"))["Data"]
    voiced = {mod_key(r["en"]) for r in csv.DictReader(open(p(ROOT, "voiced_lines.csv"), encoding="utf-8-sig")) if r.get("en")}
    out, dropped = {}, []
    for l in lines:
        key = mod_key(strings[l["dlg_id"].split(":")[2]]["SourceString"])
        if key in voiced: dropped.append(l["voice"]); continue
        name = l["voice"].split("/")[-1]
        out[key] = f"/Game/{l['voice']}.{name}"
    os.makedirs(os.path.dirname(MOD_TABLE), exist_ok=True)
    lua = lambda t: '"' + t.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    with open(MOD_TABLE, "w", encoding="utf-8", newline="\n") as f:
        f.write("-- generated by tools/vo_batch.py (voice_mod_table): on-screen text key -> English clip\nreturn {\n")
        for k in sorted(out): f.write(f"  [{lua(k)}] = {lua(out[k])},\n")
        f.write("}\n")
    print(f"voice mod: {len(out)} lines" + (f", {len(dropped)} left out (a voiced line shows the same text)" if dropped else ""), flush=True)


def pack():
    patch_table()
    voice_mod_table()
    sh([sys.executable, "-I", p(T, "pakwriter.py"), p(BUILD, "root"), PAK])
    n = sum(f.endswith(".uasset") for _, _, fs in os.walk(p(BUILD, "root")) for f in fs)
    print(f"pack: {PAK}  ({n} voice lines, {os.path.getsize(PAK) / 1e6:.1f} MB)", flush=True)


def export_picks(zf):
    """Zip every take you picked (pinned: the studio's Use, fix_lines, pin) with its record: generation is random,
    so these cannot be remade by rerunning; everything else can."""
    import zipfile
    root = p(WORK, "wav"); n = 0
    with zipfile.ZipFile(zf, "w", zipfile.ZIP_DEFLATED) as z:
        for d, _, fs in os.walk(root):
            for fn in fs:
                if not fn.endswith(".json") or fn.startswith("_"): continue
                side = os.path.join(d, fn); wav = side[:-5] + ".wav"
                try: meta = json.load(open(side))
                except ValueError: continue
                if meta.get("pinned") and os.path.exists(wav):
                    rel = os.path.relpath(side, root)[:-5].replace(os.sep, "/")
                    z.write(wav, rel + ".wav"); z.write(side, rel + ".json"); n += 1
    print(f"export-picks: {n} picked takes -> {zf}")


def import_picks(zf):
    """Put picked takes from export_picks back into work/wav (a line's current take, if any, goes to
    work/prev_takes). They stay in use until the line's text changes, as before."""
    import zipfile
    root, prev = p(WORK, "wav"), p(WORK, "prev_takes"); n = 0
    os.makedirs(prev, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with zipfile.ZipFile(zf) as z:
        names = set(z.namelist())
        for name in names:
            if not name.endswith(".json") or name[:-5] + ".wav" not in names: continue
            rel = name[:-5]
            if rel.startswith("/") or ".." in rel.split("/"): continue   # nothing outside work/wav
            dst = p(root, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.exists(dst + ".wav"):
                shutil.copyfile(dst + ".wav", p(prev, f"{os.path.basename(dst)}__{stamp}.wav"))
            for ext in (".wav", ".json"):
                with z.open(rel + ext) as src, open(dst + ext + ".part", "wb") as out: shutil.copyfileobj(src, out)
                os.replace(dst + ext + ".part", dst + ext)
            n += 1
    print(f"import-picks: {n} picked takes restored into work/wav")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "pack", "pin", "export-picks", "import-picks"])
    ap.add_argument("wav", nargs="?", help="for pin: the approved take; for export-picks / import-picks: the zip")
    ap.add_argument("--voice", help="for pin: game voice path, e.g. Sound/Voice/Quest_Voice/C1_MQ001/Dialog_voc_...")
    ap.add_argument("--quest"); ap.add_argument("--speaker")
    ap.add_argument("--quality", type=int, default=80)
    ap.add_argument("--force", action="store_true", help="regenerate even if up to date")
    ap.add_argument("--wordless-only", action="store_true", help="only the '.....' reaction lines")
    ap.add_argument("--no-pack", action="store_true", help="stop after graft (run_all.py packs once at the end)")
    ap.add_argument("--engine", choices=["cosyvoice", "indextts"], help="voice every line with this engine (default: each voice.json's)")
    a = ap.parse_args()
    global ENGINE; ENGINE = a.engine
    if a.cmd == "pack":
        return pack()
    if a.cmd == "export-picks":
        return export_picks(a.wav or p(ROOT, "picked_takes.zip"))
    if a.cmd == "import-picks":
        return import_picks(a.wav)
    if a.cmd == "pin":
        side = p(WORK, "wav", a.voice + ".json")
        meta = json.load(open(side))
        shutil.copyfile(a.wav, p(WORK, "wav", a.voice + ".wav"))
        meta.update(pinned=True, hash=sha("pinned", a.wav, os.path.getmtime(a.wav)), time=time.strftime("%Y-%m-%d %H:%M"))
        json.dump(meta, open(side, "w"))
        return print(f"pinned {a.voice} ({meta['text']}) from {a.wav}")
    voices = load_voices()
    lines, keep_ko, uncast = select(a, voices)
    print(f"select: {len(lines)} lines to voice; {len(keep_ko)} wordless lines keep Korean; "
          f"uncast speakers: {uncast or 'none'}", flush=True)
    if not lines:
        return
    t0 = time.time()
    extract(lines); lines = [l for l in lines if l["voice"] not in MISSING]; decode(lines); generate(lines, voices, a.force); encode(lines, a.quality); graft(lines)
    if not a.no_pack: pack()
    print(f"done in {(time.time() - t0) / 60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
