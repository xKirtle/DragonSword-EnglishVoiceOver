"""Official English voice reference library: each character's range, from the game's own English VO (v1.2).

The official cast's lines are the target when we design voices to match them (PLAN.md, "Matching the official
voices"). For every speaker the game voices in English (quest dialogue and the voice banks), this keeps references
that cover as much of their range as the game has: their profile monologues, one battle shout, and the clearest line
of each emotion (IndexTTS's text emotion model on the English script: happy, angry, sad, afraid, disgusted,
melancholic, surprised, calm).

  <index-tts python> -I tools/official_refs.py emotions      tag every quest line's English (and new bank transcripts) with an emotion
  python -I tools/official_refs.py scan                      extract and decode each speaker's candidates
  <voice-design python> -I tools/official_refs.py transcribe English Whisper on new clips (GPU); scores them against the script
  python -I tools/official_refs.py pick                      pick the references and write README.md

Bank clips have no script, so their emotion comes from their Whisper transcript: run `emotions` again after
`transcribe`, then `pick`.

work/official/ (git-ignored, it is the game's audio):
  <Speaker>/<role> - <asset>_en.wav   the references; role = monologue, shout, an emotion, or "your pick"
  <Speaker>/more/<asset>_en.wav       the other candidates
  index.json      {speaker: [{name, file, voice, source, en, heard, wer, sec, speech, pick, role}]}
  emotions.json   {voice: [8 scores in EMOTIONS order]}
  picks.json      {speaker: [asset file name, ...]}: clips the user wants among the references, always kept
  README.md       the library: every speaker's references with what they say
"""
import csv, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = os.path.join(ROOT, "tools")
WORK = os.path.join(ROOT, "work")
LIB = os.path.join(WORK, "official")
INDEX = os.path.join(LIB, "index.json")
PICKS = os.path.join(LIB, "picks.json")
EMO = os.path.join(LIB, "emotions.json")
ASSETS = os.path.join(LIB, "en_assets.tsv")   # cached listing of the game's *_en.ubulk (pak, path, size)
RAW = os.path.join(WORK, "game_raw_official")
EMOTIONS = ["happy", "angry", "sad", "afraid", "disgusted", "melancholic", "surprised", "calm"]
LONGEST = 4           # quest candidates kept per speaker by length (the .ubulk size stands in for it)
PER_EMOTION = 2       # quest candidates per speaker and emotion, clearest first
MIN_BYTES = 40_000    # about 3 s: shorter lines say too little to judge a voice by
BANK_SYSTEM = 6       # bank candidates: the largest System_ clips (profile monologues are the longest)
BANK_SHOUT = 3        # bank candidates: the largest Battle_Skill / Battle_Tag clips
MONOLOGUES = 3        # references: profile monologues (bank clips with this much speech or more)
MONOLOGUE_SPEECH = 10.0
MIN_REFS = 3          # speakers with little range still get this many, longest first
MAX_WER = 0.35        # a quest clip Whisper hears this far from its script is set aside (mixed speakers, effects)
SKIP_SPEAKERS = {"", "Everyone", "???"}
GRUNT_NAME = re.compile(r"_Voc_Battle_(Attack|Hit|Die|Dead|Damage|Jump|Dodge|Evade|Dash|Down|Stun|Fall)", re.I)


def load(path, default):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else default


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(data, open(path + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def folder(speaker):
    return re.sub(r'[<>:"/\\|?*]', "_", speaker).strip(" .")


def paktool(*args):
    subprocess.run(["pwsh", "-NoProfile", "-File", os.path.join(T, "paktool.ps1"), *args, "-PakFilter", "pakchunk*"],
                   check=True)


def en_sizes():
    """{asset path without extension (DS/Content/...): .ubulk size} for every English clip the game ships."""
    if not os.path.exists(ASSETS):
        print("listing the game's English clips (a few minutes)...", flush=True)
        os.makedirs(LIB, exist_ok=True)
        out = subprocess.run(["pwsh", "-NoProfile", "-File", os.path.join(T, "paktool.ps1"), "list",
                              "-Pattern", r"_en\.ubulk$", "-PakFilter", "pakchunk*"],
                             check=True, capture_output=True, text=True, encoding="utf-8").stdout
        open(ASSETS, "w", encoding="utf-8").write(out)
    sizes = {}
    for line in open(ASSETS, encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if len(f) > 2 and f[1].endswith(".ubulk"):
            sizes[f[1][:-len(".ubulk")]] = int(f[2])
    return sizes


def clean(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", "", text or "")).strip()


def quest_lines(sizes):
    """[(speaker, voice of the _en clip, English)] for every quest line the game voices in English."""
    return [(x["speaker"], x["voice"] + "_en", x["en"])
            for x in csv.DictReader(open(os.path.join(ROOT, "voiced_lines.csv"), encoding="utf-8-sig"))
            if x["speaker"] not in SKIP_SPEAKERS and x["voice"] + "_en" in sizes]


def dominant(vec):
    """(emotion, score) of an emotion vector, or (None, 0) when there is none."""
    if not vec: return None, 0.0
    i = max(range(len(EMOTIONS)), key=lambda k: vec[k])
    return EMOTIONS[i], vec[i]


def emotions():
    """IndexTTS's QwenEmotion on the English of every quest line and every transcribed bank clip (index-tts venv)."""
    sys.path.insert(0, T); import config
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    model_dir = os.path.join(os.path.expandvars(config.get("indextts_dir")), "checkpoints", "qwen0.6bemo4-merge")
    tok = AutoTokenizer.from_pretrained(model_dir, padding_side="left")
    model = AutoModelForCausalLM.from_pretrained(model_dir, torch_dtype=torch.float16, device_map="cuda")
    cn = ["高兴", "愤怒", "悲伤", "恐惧", "反感", "低落", "惊讶", "自然"]   # QwenEmotion's keys, in EMOTIONS order
    done = load(EMO, {})
    todo = {v: clean(en) for _, v, en in quest_lines(en_sizes()) if v not in done and clean(en)}
    for cs in load(INDEX, {}).values():
        for c in cs:
            if c["source"] == "bank" and c.get("heard") and c["voice"] not in done: todo[c["voice"]] = c["heard"]
    items = list(todo.items())
    print(f"tagging {len(items)} lines", flush=True)
    for i in range(0, len(items), 64):
        batch = items[i:i + 64]
        prompts = [tok.apply_chat_template([{"role": "system", "content": "文本情感分类"}, {"role": "user", "content": t}],
                                           tokenize=False, add_generation_prompt=True, enable_thinking=False) for _, t in batch]
        enc = tok(prompts, return_tensors="pt", padding=True).to("cuda")
        with torch.no_grad():
            out = model.generate(**enc, max_new_tokens=96, do_sample=False, pad_token_id=tok.eos_token_id)
        for (v, _), ids in zip(batch, out[:, enc.input_ids.shape[1]:]):
            text = tok.decode(ids, skip_special_tokens=True)
            text = text[text.rfind("</think>") + 8:] if "</think>" in text else text
            try:
                d = json.loads(text.strip())
                done[v] = [round(max(0.0, min(1.2, float(d.get(k, 0) or 0))), 2) for k in cn]
            except (ValueError, AttributeError, TypeError):
                done[v] = [0.0] * 7 + [1.0]   # unreadable answer: calm, like IndexTTS's default
        if (i // 64) % 10 == 0:
            save(EMO, done); print(min(i + 64, len(items)), flush=True)
    save(EMO, done); print(f"tagged {len(items)}; emotions.json has {len(done)}")


def candidates(sizes):
    """{speaker: [{voice, source, en}]}: per speaker the longest quest lines, the clearest of each emotion, the
    largest System_ bank clips (profile monologues) and Battle_Skill / Battle_Tag shouts, and the user's picks."""
    sys.path.insert(0, T); import voice_banks
    emo = load(EMO, {})
    quest = {}
    for s, v, en in quest_lines(sizes):
        quest.setdefault(s, []).append({"voice": v, "source": "quest", "en": en, "size": sizes[v]})
    out = {}
    for s, cs in quest.items():
        keep = sorted(cs, key=lambda c: -c["size"])[:LONGEST]
        for e in EMOTIONS:
            of = [c for c in cs if c["size"] >= MIN_BYTES and dominant(emo.get(c["voice"]))[0] == e]
            keep += sorted(of, key=lambda c: (-dominant(emo[c["voice"]])[1], -c["size"]))[:PER_EMOTION]
        out[s] = keep
    # every English bank clip but grunts: v1.2 also adds banks the Korean never had (PC_Jerome, PC_Logan,
    # PC_Veronica, NPC_Lily...), with nothing in clips.json, so grunts are also told apart by name
    grunts = {"DS/Content/" + c["v"] + "_en" for c in voice_banks.load() if c.get("kind") == "grunt"}
    bank = {}
    for v, size in sizes.items():
        m = re.match(r"DS/Content/Sound/Voice/((?:PC|Mon|NPC)_[^/]+)/", v)
        if m and v not in grunts and not GRUNT_NAME.search(v):
            bank.setdefault(voice_banks.name(m.group(1)), []).append({"voice": v, "source": "bank", "en": "", "size": size})
    for s, cs in bank.items():
        system = [c for c in cs if "_Voc_System_" in c["voice"]]
        shout = [c for c in cs if re.search(r"_Voc_Battle_(Skill|Tag)", c["voice"])]
        rest = [c for c in cs if c not in system and c not in shout]   # NPC and monster banks: no such names
        out.setdefault(s, []).extend(sorted(system, key=lambda c: -c["size"])[:BANK_SYSTEM]
                                     + sorted(shout, key=lambda c: -c["size"])[:BANK_SHOUT]
                                     + sorted(rest, key=lambda c: -c["size"])[:LONGEST])
    user = load(PICKS, {})
    allc = {}
    for s, cs in quest.items(): allc.setdefault(s, []).extend(cs)
    for s, cs in bank.items(): allc.setdefault(s, []).extend(cs)
    for s, names in user.items():
        names = {n.rsplit("/", 1)[-1].removesuffix(".wav") for n in names}
        out.setdefault(s, []).extend(c for c in allc.get(s, []) if c["voice"].rsplit("/", 1)[1] in names)
    return out


def scan():
    index = load(INDEX, {})
    want = candidates(en_sizes())
    have = {c["voice"] for cs in index.values() for c in cs}
    todo, seen = [], set()
    for s, cs in want.items():
        for c in cs:
            if c["voice"] not in have and c["voice"] not in seen: todo.append((s, c)); seen.add(c["voice"])
    if todo:
        print(f"extracting {len(todo)} clips for {len({s for s, _ in todo})} speakers", flush=True)
        pat = os.path.join(LIB, "_extract_pattern.txt")
        open(pat, "w", encoding="utf-8").write("\n".join("^" + re.escape(c["voice"]) + r"\." for _, c in todo))
        paktool("extract", "-PatternFile", pat, "-OutDir", RAW)
        vg = os.path.join(T, "vgmstream", "vgmstream-cli.exe")
        for s, c in todo:
            name = c["voice"].rsplit("/", 1)[1] + ".wav"
            file = folder(s) + "/more/" + name   # pick moves the references up
            wav = os.path.join(LIB, file)
            os.makedirs(os.path.dirname(wav), exist_ok=True)
            if not os.path.exists(wav):
                ueba = os.path.join(RAW, "_decode.ueba")
                subprocess.run([sys.executable, "-I", os.path.join(T, "binka_to_ueba.py"), os.path.join(RAW, c["voice"]),
                                ueba, "J"], check=True, stdout=subprocess.DEVNULL)
                subprocess.run([vg, "-o", wav, ueba], check=True, stdout=subprocess.DEVNULL)
            index.setdefault(s, []).append({"name": name, "file": file, "voice": c["voice"], "source": c["source"],
                                            "en": c["en"], "heard": None, "wer": None, "sec": None, "speech": None,
                                            "pick": False, "role": ""})
        save(INDEX, index)
    print(f"{sum(map(len, index.values()))} clips for {len(index)} speakers in work/official; "
          f"next: transcribe (voice-design python), emotions (index-tts python), then pick")


def transcribe():
    """Whisper (English) on every clip not heard yet: what it says, its length and its speech time (silence trimmed)."""
    sys.path.insert(0, T); import config, asr_check
    import librosa, soundfile as sf, torch
    from transformers import pipeline
    asr = pipeline("automatic-speech-recognition", model=config.get("whisper_model"), dtype=torch.float16, device="cuda")
    index = load(INDEX, {}); n = 0
    for cs in index.values():
        for c in cs:
            if c["heard"] is not None: continue
            w, sr = sf.read(os.path.join(LIB, c["file"])); w = w.mean(1) if w.ndim > 1 else w
            w = w.astype("float32")
            c["sec"] = round(len(w) / sr, 2)
            c["speech"] = round(sum(e - s for s, e in librosa.effects.split(w, top_db=35)) / sr, 2)
            w16 = librosa.resample(w, orig_sr=sr, target_sr=16000)
            c["heard"] = asr({"raw": w16, "sampling_rate": 16000}, return_timestamps=c["sec"] > 29,
                             generate_kwargs={"language": "english", "task": "transcribe"})["text"].strip()
            c["wer"] = asr_check.wer(c["en"], c["heard"]) if c["en"] else None
            n += 1
            if n % 50 == 0: save(INDEX, index); print(n, flush=True)
    save(INDEX, index); print(f"transcribed {n}")


def wordy(text):
    """Speech, not a scream or a grunt: at least 3 different words, none of them a drawn-out sound."""
    ws = [w.lower() for w in re.findall(r"[A-Za-z']+", text or "")]
    return len(set(ws)) >= 3 and not any(re.search(r"(.)\1\1", w) for w in ws)


def name_of(c):
    """The clip's asset file name (older index entries have only the path, maybe with a role prefix)."""
    return c.get("name") or c["file"].rsplit("/", 1)[-1].split(" - ", 1)[-1]


def choose(cs, emo, user):
    """{name: role} of a speaker's references: monologues, a shout, the clearest clip of each emotion, the user's
    picks, and the longest clips while there are fewer than MIN_REFS."""
    ok = [c for c in cs if c["heard"] and (c["wer"] is None or c["wer"] <= MAX_WER)]
    speech = lambda c: c["speech"] or 0
    roles = {}
    mono = [c for c in ok if c["source"] == "bank" and "_Voc_Battle_" not in c["voice"]
            and speech(c) >= MONOLOGUE_SPEECH and wordy(c["heard"])]
    for c in sorted(mono, key=lambda c: -speech(c))[:MONOLOGUES]: roles[name_of(c)] = "monologue"
    shout = [c for c in ok if re.search(r"_Voc_Battle_(Skill|Tag)", c["voice"]) and wordy(c["heard"])]
    for c in sorted(shout, key=lambda c: -speech(c))[:1]: roles[name_of(c)] = "shout"
    for e in EMOTIONS:   # the clearest line of each emotion, weighed by how much it says (up to 8 s)
        of = [c for c in ok if name_of(c) not in roles and speech(c) >= 2 and wordy(c["heard"])
              and dominant(emo.get(c["voice"]))[0] == e]
        if of:
            best = max(of, key=lambda c: dominant(emo[c["voice"]])[1] * min(speech(c), 8))
            roles[name_of(best)] = e
    for n in user:
        roles.setdefault(n, "your pick")
    for c in sorted(ok, key=lambda c: (not wordy(c["heard"]), -speech(c))):
        if len(roles) >= MIN_REFS: break
        roles.setdefault(name_of(c), "extra")
    return roles


def pick():
    index = load(INDEX, {}); user = load(PICKS, {}); emo = load(EMO, {})
    for s, cs in index.items():
        roles = choose(cs, emo, {n.rsplit("/", 1)[-1] for n in user.get(s, [])})
        for c in cs:   # the references in <Speaker>/ as "<role> - <asset>", the other candidates in <Speaker>/more/
            c["name"] = name_of(c); c["role"] = roles.get(c["name"], ""); c["pick"] = bool(c["role"])
            want = folder(s) + "/" + (f"{c['role']} - {c['name']}" if c["pick"] else "more/" + c["name"])
            if want != c["file"]:
                os.makedirs(os.path.dirname(os.path.join(LIB, want)), exist_ok=True)
                os.replace(os.path.join(LIB, c["file"]), os.path.join(LIB, want)); c["file"] = want
    save(INDEX, index)
    order = ["monologue", "shout"] + EMOTIONS + ["your pick", "extra"]
    refs = {s: sorted((c for c in cs if c["pick"]), key=lambda c: order.index(c["role"])) for s, cs in index.items()}
    out = ["# Official English voice references", "",
           "Each character's range from the game's own English VO (v1.2), for designing voices that match the official",
           "cast: profile monologues, a battle shout, and the clearest line of each emotion (tagged from the English text",
           "by IndexTTS's emotion model, so a check by ear is still worth it). Built by `tools/official_refs.py`; to",
           "keep a clip among a character's references, add its file name to `picks.json` and run `scan` and `pick`.", ""]
    for s in sorted(index, key=lambda s: (-len(refs[s]), s)):
        out.append(f"## {s} ({len(refs[s])} clips, {sum(c['speech'] or 0 for c in refs[s]):.0f} s of speech)")
        out.append("")
        for c in refs[s]:
            out.append(f"- **{c['role']}** [{c['name']}]({c['file'].replace(' ', '%20')}) {c['speech']} s: {c['heard']}")
        out.append("")
    open(os.path.join(LIB, "README.md"), "w", encoding="utf-8").write("\n".join(out))
    print(f"{sum(map(len, refs.values()))} references for {len(index)} speakers: work/official/README.md")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"emotions": emotions, "scan": scan, "transcribe": transcribe, "pick": pick}.get(cmd, lambda: sys.exit(__doc__))()
