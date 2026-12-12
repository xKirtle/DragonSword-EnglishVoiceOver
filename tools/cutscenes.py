"""Cutscene voices: the clips in Sound/Cutscene/<cutscene>/CutVoc_<speaker>/ and their English subtitles.

The mod's dialogue pipeline never touched these, so 0.1.0 plays every cutscene in Korean. Each clip is a Bink
SoundWave (like a dialogue clip) with a GeppettoDataAsset `<clip>_lip` (sometimes with a 3-digit number:
`..._001_lip` for `..._01`). The subtitles are in StringSceneData (Memo1 = cutscene, "|" = same as above;
Memo2 = speaker in Korean; SourceString = Korean; En = English), but a clip often spans several subtitle rows, so the
clips are matched to rows by their Korean transcripts.

Usage:
  python -I tools/cutscenes.py scan                          extract and decode the clips (work/ko/<path>.wav)
  <voice-design python> -I tools/cutscenes.py transcribe     Korean Whisper on new clips (GPU)
  <voice-design python> -I tools/cutscenes.py plan <track> <scene>   split a scene track into lines (lines.json)
  <IndexTTS python> -I tools/cutscenes.py who <track>              guess who makes each wordless sound
  <voice-design python> -I tools/cutscenes.py mix <track>            the English scene track from the picked takes
  python -I tools/cutscenes.py ue4ss                                 the cutscene list for the CutscenePlayer dev mod
  python -I tools/cutscenes.py build                                 encode and graft the mixed tracks into build/root
"""
import glob, json, os, re, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
CLIPS = os.path.join(WORK, "cutscenes", "clips.json")
TABLE = os.path.join(WORK, "tables", "DS", "Content", "Design", "GameData", "StringSceneData.table")
PATTERN = r"Sound/Cutscene/[^/]+/(CutVoc_[^/]+/.*|DS_VOC_[^/]*)\.(uasset|uexp|ubulk)$"
TRACKS = os.path.join(WORK, "cutscenes", "tracks.json")   # the scene tracks: what the cutscenes actually play


def load():
    return json.load(open(CLIPS, encoding="utf-8")) if os.path.exists(CLIPS) else []


def save(clips):
    os.makedirs(os.path.dirname(CLIPS), exist_ok=True)
    json.dump(clips, open(CLIPS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def lip_asset(v):
    """The clip's GeppettoDataAsset path (without extension) in work/game_raw, or None."""
    base = os.path.join(WORK, "game_raw", "DS", "Content")
    m = re.match(r"(.*_)(\d+)$", v)
    cands = [v + "_lip"] + ([m.group(1) + f"{int(m.group(2)):03d}_lip"] if m else [])
    return next((c for c in cands if os.path.exists(os.path.join(base, c + ".uexp"))), None)


def scan():
    sys.path.insert(0, os.path.join(ROOT, "tools")); import vo_batch as vb
    raw = os.path.join(WORK, "game_raw")
    subprocess.run(["pwsh", "-NoProfile", "-File", os.path.join(ROOT, "tools", "paktool.ps1"), "extract",
                    "-Pattern", PATTERN, "-OutDir", raw, "-PakFilter", "pakchunk*"], check=True)
    base = os.path.join(raw, "DS", "Content")
    clips = {c["v"]: c for c in load()}
    for f in sorted(glob.glob(os.path.join(base, "Sound", "Cutscene", "*", "CutVoc_*", "*.uexp"))):
        v = os.path.relpath(f[:-5], base).replace("\\", "/")
        if v.endswith("_lip") or v.endswith("_Cue"): continue
        if not os.path.exists(f[:-5] + ".ubulk"):
            print("no .ubulk (not a Bink SoundWave?):", v); continue
        for e in vb.EXTS:
            dst = vb.p(vb.WORK, "game", v + e)
            if not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(os.path.join(base, v + e), dst)
        vb.decode([{"voice": v}])
        c = clips.setdefault(v, {"v": v, "ko": None, "sec": None})
        c.update(scene=v.split("/")[2], speaker=v.split("/")[3].removeprefix("CutVoc_"), lip=lip_asset(v))
    save(sorted(clips.values(), key=lambda c: c["v"]))
    # each cutscene plays one voice track for the whole scene (DS_VOC_<scene>_<date>, through a _Cue): every line
    # mixed in at its moment. These are what get replaced; the CutVoc clips are the per-line sources.
    tracks = {t["v"]: t for t in (json.load(open(TRACKS, encoding="utf-8")) if os.path.exists(TRACKS) else [])}
    for f in sorted(glob.glob(os.path.join(base, "Sound", "Cutscene", "*", "DS_VOC_*.uexp"))):
        v = os.path.relpath(f[:-5], base).replace("\\", "/")
        if v.endswith("_Cue"): continue
        if not os.path.exists(f[:-5] + ".ubulk"):
            print("no .ubulk (not a Bink SoundWave?):", v); continue
        for e in vb.EXTS:
            dst = vb.p(vb.WORK, "game", v + e)
            if not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(os.path.join(base, v + e), dst)
        vb.decode([{"voice": v}])
        tracks.setdefault(v, {"v": v, "scene": v.split("/")[2], "sec": round(vb.bink_seconds(vb.p(vb.WORK, "game", v)), 2)})
    json.dump(sorted(tracks.values(), key=lambda t: t["v"]), open(TRACKS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(tracks)} scene tracks, {sum(t['sec'] for t in tracks.values()) / 60:.1f} minutes")
    n = len(clips); nolip = sum(not c["lip"] for c in clips.values())
    print(f"{n} cutscene clips, {nolip} without a lip-sync asset; run 'transcribe' next for the "
          f"{sum(c['ko'] is None for c in clips.values())} new ones")


def transcribe():
    """Korean Whisper on every clip without a transcript (the voice-design venv has transformers)."""
    sys.path.insert(0, os.path.join(ROOT, "tools")); import config
    import librosa, soundfile as sf, torch
    from transformers import pipeline
    asr = pipeline("automatic-speech-recognition", model=config.get("whisper_model"), dtype=torch.float16, device="cuda")
    clips = load(); n = 0
    for c in clips:
        if c["ko"] is not None: continue
        w, sr = sf.read(os.path.join(WORK, "ko", c["v"] + ".wav")); w = w.mean(1) if w.ndim > 1 else w
        c["sec"] = round(len(w) / sr, 2); c["ko"] = ""
        if c["sec"] > 0.25:
            w16 = librosa.resample(w.astype("float32"), orig_sr=sr, target_sr=16000)
            c["ko"] = asr({"raw": w16, "sampling_rate": 16000}, return_timestamps=c["sec"] > 29,
                          generate_kwargs={"language": "korean", "task": "transcribe"})["text"].strip()
        n += 1
    save(clips); print(f"transcribed {n}")
    # the scene tracks, with timestamps: where each Korean line sits in the scene
    tracks = json.load(open(TRACKS, encoding="utf-8")); m = 0
    for t in tracks:
        if "segments" in t or not t.get("used_by"): continue
        w, sr = sf.read(os.path.join(WORK, "ko", t["v"] + ".wav")); w = w.mean(1) if w.ndim > 1 else w
        w16 = librosa.resample(w.astype("float32"), orig_sr=sr, target_sr=16000)
        out = asr({"raw": w16, "sampling_rate": 16000}, return_timestamps=True, chunk_length_s=30,
                  generate_kwargs={"language": "korean", "task": "transcribe"})
        t["segments"] = [[round(c["timestamp"][0] or 0, 2), round(c["timestamp"][1] or t["sec"], 2), c["text"].strip()]
                         for c in out["chunks"]]
        m += 1
        json.dump(tracks, open(TRACKS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"transcribed {m} scene tracks")


LINES = os.path.join(WORK, "cutscenes", "lines.json")
# StringSceneData's Memo2 (Korean speaker) -> the voice folder / ElevenLabs voice key
SPEAKERS = {"류트": "lute", "카스텔라": "castella", "조니": "johnny", "아리아": "aria", "록시": "roxy", "알렉스": "alex",
            "6영웅 이세라": "ysera", "6영웅 로피": "ropie", "6영웅 에발트": "ewald", "6영웅 바르두크": "barduk",
            "오네트": "ornette", "우르슬라": "ursula", "진룡 가우론": "gauron", "진룡 라르고": "largo", "알브윈": "alvwyn",
            "국왕 칼시온": "kalsion", "칼리엔": "kalien", "테레지아": "theresia", "비올라": "viola",
            "용병 길드장 노덴": "noden", "류트 할아버지": "grandpa", "어린 류트": "young_lute", "교단 병사": "order_soldier",
            "군중": "crowd", "군중들": "crowd"}


def scene_rows(memo):
    """The subtitle rows of a scene (StringSceneData, Memo1 = scene name, "|" = same as the row above), in order."""
    rows, cur = [], None
    for k, v in json.load(open(TABLE, encoding="utf-8-sig"))["Data"].items():
        if v["Memo1"] and v["Memo1"] != "|": cur = v["Memo1"].strip()
        if cur == memo: rows.append(dict(v, id=int(k)))
    return rows


def speech_runs(w, sr, floor=0.03, join=0.25, shortest=0.08):
    """[(start, end)] seconds of sound in a voice track: 10 ms frames above floor x the peak, gaps under join
    seconds merged, runs shorter than shortest dropped."""
    import numpy as np
    hop = int(sr * 0.01); e = np.sqrt((w[:len(w) // hop * hop].reshape(-1, hop) ** 2).mean(1))
    on = np.nonzero(e > max(e.max() * floor, 1e-4))[0]
    runs = []
    for i in on:
        if runs and i - runs[-1][1] <= join * 100: runs[-1][1] = i + 1
        else: runs.append([i, i + 1])
    return [(a / 100, b / 100) for a, b in runs if (b - a) / 100 >= shortest]


def hangul(s):
    return re.sub(r"[^가-힣A-Za-z0-9]", "", s)


def plan(track, memo):
    """Split a scene track into lines: its speech runs, matched to the scene's subtitle rows by their Korean text.
    Rows in the same run by the same speaker are one line; a run no row matches is wordless (a scream, a gasp) and
    becomes an "effort" line with no speaker yet (`who` guesses it). Writes the scene's lines into lines.json and a Korean reference clip for each
    line (work/ko/<line>.wav, for the studio)."""
    sys.path.insert(0, os.path.join(ROOT, "tools")); import config
    import difflib, librosa, numpy as np, soundfile as sf, torch
    from transformers import pipeline
    asr = pipeline("automatic-speech-recognition", model=config.get("whisper_model"), dtype=torch.float16, device="cuda")
    w, sr = sf.read(os.path.join(WORK, "ko", track + ".wav")); w = w.mean(1) if w.ndim > 1 else w
    runs = []
    for a, b in speech_runs(w, sr):
        x = librosa.resample(w[int(max(0, a - 0.1) * sr):int((b + 0.1) * sr)].astype("float32"), orig_sr=sr, target_sr=16000)
        x = np.concatenate([np.zeros(8000, "float32"), x, np.zeros(8000, "float32")])   # Whisper misses very short clips
        text = asr({"raw": x, "sampling_rate": 16000}, return_timestamps=b - a > 28,
                   generate_kwargs={"language": "korean", "task": "transcribe"})["text"].strip()
        runs.append({"start": a, "end": b, "ko": text})
    rows = scene_rows(memo)
    # character-level alignment of the rows' Korean against the runs' transcripts
    R, r_of = "", []
    for i, r in enumerate(rows):
        s = hangul(r["SourceString"]); R += s; r_of += [i] * len(s)
    T, t_of = "", []
    for j, r in enumerate(runs):
        s = hangul(r["ko"]); T += s; t_of += [j] * len(s)
    hits = {}
    for m in difflib.SequenceMatcher(None, R, T, autojunk=False).get_matching_blocks():
        for k in range(m.size): hits.setdefault(r_of[m.a + k], set()).add(t_of[m.b + k])
    lines, unplaced = [], []
    for i, r in enumerate(rows):
        js = hits.get(i)
        if not js: unplaced.append(r); continue
        spk = r["Memo2"].strip()
        if lines and lines[-1]["speaker_ko"] == spk and lines[-1]["runs"] & js:
            lines[-1]["rows"].append(r); lines[-1]["runs"] |= js
        else:
            lines.append({"speaker_ko": spk, "rows": [r], "runs": set(js)})
    scene = track.split("/")[2]; name = track.split("/")[-1]
    old = {l["key"]: l for l in (json.load(open(LINES, encoding="utf-8")) if os.path.exists(LINES) else [])}
    ends = sorted(r["start"] for r in runs)
    slot_end = lambda end: next((t for t in ends if t >= end), round(len(w) / sr, 2))
    def clip(key, start, end):
        dst = os.path.join(WORK, "ko", key + ".wav"); os.makedirs(os.path.dirname(dst), exist_ok=True)
        sf.write(dst, w[int(max(0, start - 0.05) * sr):int((end + 0.05) * sr)], sr, subtype="PCM_16")
    out, used = [], set()
    for n, l in enumerate(lines, 1):
        js = sorted(l["runs"]); used |= set(js)
        start, end = runs[js[0]]["start"], runs[js[-1]]["end"]
        key = f"Sound/Cutscene/{scene}/Lines/{name}_L{n:02d}"
        out.append({"key": key, "kind": "line", "track": track, "memo": memo, "rows": [r["id"] for r in l["rows"]],
                    "speaker_ko": l["speaker_ko"], "speaker": SPEAKERS.get(l["speaker_ko"], ""),
                    "en": " ".join(r["En"].strip() for r in l["rows"]),
                    "ko": " ".join(r["SourceString"].strip() for r in l["rows"]),
                    "start": start, "end": end, "slot_end": slot_end(end)})
        clip(key, start, end)
    # the runs no subtitle matched: screams, gasps, efforts. They have no speaker in the table: `who` guesses one
    # from the voice, and the English take (a sound-tag prompt) replaces the Korean once one is picked.
    for n, r in enumerate((r for j, r in enumerate(runs) if j not in used), 1):
        key = f"Sound/Cutscene/{scene}/Lines/{name}_E{n:02d}"
        prev = old.get(key, {})
        out.append({"key": key, "kind": "effort", "track": track, "memo": memo, "rows": [],
                    "speaker_ko": "", "speaker": prev.get("speaker", ""), "who": prev.get("who"),
                    "who_check": prev.get("who_check", False), "speaker_by": prev.get("speaker_by"),
                    "en": prev.get("en", ""), "ko": r["ko"], "start": r["start"], "end": r["end"],
                    "slot_end": slot_end(r["end"])})
        clip(key, r["start"], r["end"])
    out.sort(key=lambda l: l["start"])
    all_lines = [l for l in old.values() if l["track"] != track]
    json.dump(all_lines + out, open(LINES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    sys.stdout.reconfigure(encoding="utf-8")
    for l in out:
        print(f"{l['start']:6.2f}-{l['end']:6.2f} (slot to {l['slot_end']:6.2f}) {l['key'][-3:]} {l['kind']:6} "
              f"{l['speaker'] or '?':10} {l['en'] or '(no English yet)'}  | {l['ko']}")
    for r in unplaced: print(f"UNPLACED row {r['id']} {r['Memo2']}: {r['SourceString']} | {r['En']}")


LEAD = 0.03         # the Korean line's sound is cut from this long before its start...
TAIL = 0.06         # ...to this long after its end (fades of FADE)
FADE = 0.02
MIN_GAP = 0.12      # a pushed line starts at least this long after the line before it ends
OVER_KO = 1.8       # dB louder than the Korean line it replaces (as the dialogue: level.TARGET -13 vs Korean -14.8)
CEILING = -1.0      # dBFS
EFFORT_FADE = 0.3   # an effort longer than its slot fades out over this long, ending where the next sound starts


def mix(track):
    """The English scene track: the Korean track with each line cut out and the picked English take
    (work/wav/<line>.wav) put in at its place, matched to the Korean line's speech level + OVER_KO dB. A wordless
    sound (an "effort" line) stays Korean until an English take is picked for it. A take that would run into the next line pushes that line later; what still runs past the
    end of the track is reported. Writes work/wav/<track>.wav and .json (the hash the encoder keys on)."""
    import hashlib, numpy as np, soundfile as sf
    sys.path.insert(0, os.path.join(ROOT, "tools")); import voice_banks, level
    picked = lambda l: os.path.exists(os.path.join(WORK, "wav", l["key"] + ".wav"))
    scene = [l for l in json.load(open(LINES, encoding="utf-8")) if l["track"] == track]
    missing = [l["key"] for l in scene if l.get("kind", "line") == "line" and not picked(l)]
    kept = [l for l in scene if l.get("kind") == "effort" and not picked(l)]   # no English effort yet: the Korean stays
    lines = sorted((l for l in scene if picked(l)), key=lambda l: l["start"])
    if missing: sys.exit("no picked take yet (use one in the studio): " + ", ".join(m.split("/")[-1] for m in missing))
    # the track keeps its channels (the scene tracks are stereo, and the game asset must get the same count);
    # k, a mono copy, is only for measuring
    kc, sr = sf.read(os.path.join(WORK, "ko", track + ".wav")); kc = kc if kc.ndim > 1 else kc[:, None]
    k = kc.mean(1)
    out = kc.copy(); env = np.ones(len(k)); f = int(FADE * sr)
    for l in lines:   # cut the Korean speech (the fades keep the cut edges from clicking)
        a, b = int(max(0, l["start"] - LEAD) * sr), min(len(k), int((l["end"] + TAIL) * sr))
        env[a:b] = 0
        env[max(0, a - f):a] = np.minimum(env[max(0, a - f):a], np.linspace(1, 0, a - max(0, a - f)))
        env[b:b + f] = np.minimum(env[b:b + f], np.linspace(0, 1, len(env[b:b + f])))
    out *= env[:, None]
    def speech_db(s):
        hop = int(sr * 0.05); fr = s[:len(s) // hop * hop].reshape(-1, hop)
        r = np.sqrt((fr ** 2).mean(1)) if len(fr) else np.zeros(0)
        r = r[r > r.max() * 0.1] if len(r) and r.max() > 1e-5 else np.zeros(0)
        return 20 * np.log10(float(np.sqrt((r ** 2).mean()))) if len(r) else None
    cursor, report = 0.0, []
    for l in lines:
        w, wsr = sf.read(os.path.join(WORK, "wav", l["key"] + ".wav")); w = w.mean(1) if w.ndim > 1 else w
        if wsr != sr:
            import librosa; w = librosa.resample(w.astype("float32"), orig_sr=wsr, target_sr=sr)
        a, b = voice_banks.sound_span(w, sr) or (0, len(w) / sr)
        x = w[int(a * sr):min(len(w), int((b + TAIL) * sr))].copy()
        x[len(x) - min(len(x), f):] *= np.linspace(1, 0, min(len(x), f))
        ko_db, en_db = speech_db(k[int(l["start"] * sr):int(l["end"] * sr)]), speech_db(x)
        if ko_db is not None and en_db is not None: x *= 10 ** ((ko_db + OVER_KO - en_db) / 20)
        start = max(l["start"], cursor)
        if start > l["start"] + 1e-3: report.append(f"{l['key'][-3:]} pushed {start - l['start']:.2f} s later")
        i = int(start * sr)
        room = int(l["slot_end"] * sr) - i
        if l.get("kind") == "effort" and len(x) > room > 0:
            # a scream or a pant gives way to the dialogue: faded out where the next sound starts, never pushing it
            report.append(f"{l['key'][-3:]} faded out {(len(x) - room) / sr:.2f} s early, at the next line")
            x = x[:room]; fo = min(len(x), int(EFFORT_FADE * sr)); x[len(x) - fo:] *= np.linspace(1, 0, fo)
        if i >= len(out):
            report.append(f"{l['key'][-3:]} pushed past the end of the track: LEFT OUT"); continue
        if i + len(x) > len(out):
            report.append(f"{l['key'][-3:]} runs {(i + len(x) - len(out)) / sr:.2f} s past the end of the track: CUT")
            x = x[:len(out) - i]
        out[i:i + len(x)] += x[:, None]   # the English line, centred
        cursor = start + len(x) / sr + MIN_GAP
        if l.get("kind") == "effort": cursor = min(cursor, l["slot_end"])   # never what makes the next line late
        l["en_start"], l["en_end"] = round(start, 3), round(start + len(x) / sr, 3)
    peak = np.abs(out).max()
    out = level.limit(out, sr, CEILING)   # the dialogue's look-ahead limiter: only the loudest peaks are touched
    if peak > 10 ** (CEILING / 20): report.append(f"peaks up to {20 * np.log10(peak):+.1f} dBFS limited to {CEILING}")
    dst = os.path.join(WORK, "wav", track)
    os.makedirs(os.path.dirname(dst), exist_ok=True); sf.write(dst + ".wav", out, sr, subtype="PCM_16")
    h = hashlib.sha1(open(dst + ".wav", "rb").read()).hexdigest()[:16]
    json.dump({"hash": h, "text": " / ".join(l["en"] for l in lines), "engine": "cutscene mix", "pinned": True,
               "lines": [{k2: l[k2] for k2 in ("key", "start", "en_start", "en_end")} for l in lines]},
              open(dst + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if kept: report.append(f"{len(kept)} wordless sounds still Korean ({', '.join(l['key'][-3:] for l in kept)})")
    print(f"mixed {track.split('/')[-1]}: {len(lines)} English lines; " + ("; ".join(report) or "every line in its slot"))


def build(quality=80):
    """Encode every mixed scene track (work/wav/<track>.wav from mix) and graft it into the game's SoundWave in
    build/root, through vo_batch's own encode and graft. The mix is already levelled line by line against the Korean,
    so its gain is 0 dB here (vo_batch.level_gains would level the whole track as if it were one voice)."""
    sys.path.insert(0, os.path.join(ROOT, "tools")); import vo_batch as vb
    tracks = []
    for t in json.load(open(TRACKS, encoding="utf-8")):
        side = os.path.join(WORK, "wav", t["v"] + ".json")
        if os.path.exists(side): tracks.append({"voice": t["v"], "hash": json.load(open(side, encoding="utf-8"))["hash"]})
    if not tracks: sys.exit("no mixed scene tracks yet: run mix first")
    vb.level_gains = lambda lines: {l["voice"]: 0.0 for l in lines}
    vb.encode(tracks, quality)
    vb.graft(tracks)
    print(f"built {len(tracks)} scene tracks into build/root; run  python -I tools/vo_batch.py pack  next")


WHO_MIN = 0.35      # below this the effort sounds like none of the scene's speakers (a monster? someone off-screen?)
WHO_MARGIN = 0.05   # a best guess closer than this to the runner-up is marked for checking


def who(track):
    """Guess who makes each wordless sound in a scene: CAMPPlus speaker embeddings (tools/voice_similarity.py,
    run in the IndexTTS environment) of the sound, against each of the scene's speakers' Korean voice (their lines
    in this scene and up to 8 of their Korean dialogue clips). Writes speaker and who = {candidate: similarity}."""
    import random
    import numpy as np
    here = os.getcwd(); os.chdir(config_get("indextts_dir"))   # voice_similarity's checkpoint path is relative
    import voice_similarity as vs
    model = vs.load_model(); os.chdir(here)
    all_lines = json.load(open(LINES, encoding="utf-8"))
    scene = [l for l in all_lines if l["track"] == track]
    refs = {}
    for spk in sorted({l["speaker"] for l in scene if l.get("kind", "line") == "line" and l["speaker"]}):
        fs = [os.path.join(WORK, "ko", l["key"] + ".wav") for l in scene if l["speaker"] == spk and l.get("kind", "line") == "line"]
        dlg = glob.glob(os.path.join(WORK, "ko", "Sound", "Voice", "Quest_Voice", "*", f"*_{spk.replace('_', ' ').title().replace(' ', '')}.wav"))
        random.Random(0).shuffle(dlg); fs += dlg[:8]
        e = np.mean([vs.embed(model, f) for f in fs], axis=0); refs[spk] = e / np.linalg.norm(e)
    sys.stdout.reconfigure(encoding="utf-8")
    for l in scene:
        if l.get("kind") != "effort" or not refs or l.get("speaker_by") == "user": continue   # the user's ear wins
        e = vs.embed(model, os.path.join(WORK, "ko", l["key"] + ".wav"))
        sims = {k: round(float(e @ v), 3) for k, v in refs.items()}
        best = sorted(sims, key=sims.get, reverse=True)
        l["who"] = sims
        l["speaker"] = best[0] if sims[best[0]] >= WHO_MIN else ""
        close = len(best) > 1 and sims[best[0]] - sims[best[1]] < WHO_MARGIN
        l["who_check"] = bool(close or not l["speaker"])
        print(f"{l['key'][-3:]} {l['ko']:12} -> {l['speaker'] or '(none of them)':10} {sims}{'  CHECK' if l['who_check'] else ''}")
    json.dump(all_lines, open(LINES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def config_get(k):
    sys.path.insert(0, os.path.join(ROOT, "tools")); import config
    return config.get(k)


def ue4ss_list():
    """tools/ue4ss/CutscenePlayer/Scripts/cutscenes.lua: every cutscene sequence that plays a scene voice track, for
    the development mod that plays a cutscene on demand (asset paths only, no game text)."""
    seqs = {}
    for t in json.load(open(TRACKS, encoding="utf-8")):
        for u in t.get("used_by") or []:
            path = "/Game/" + u[:-len(".uasset")]; name = path.rsplit("/", 1)[1]
            seqs.setdefault(name, {"path": f"{path}.{name}", "tracks": []})["tracks"].append(t["v"].rsplit("/", 1)[1])
    out = os.path.join(ROOT, "tools", "ue4ss", "CutscenePlayer", "Scripts", "cutscenes.lua")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("-- Written by tools/cutscenes.py ue4ss: the cutscenes that play a scene voice track.\nreturn {\n")
        for n in sorted(seqs):
            f.write(f'    {{ name = "{n}", path = "{seqs[n]["path"]}", voice = "{", ".join(seqs[n]["tracks"])}" }},\n')
        f.write("}\n")
    print(f"{out}: {len(seqs)} cutscenes")


def entries(seconds):
    """Line-list entries for the studio (the fields of build_line_review.build), folder "CS_<scene>".
    The Korean length shown ("ks") is the line's slot: from its Korean start to the next sound in the scene, the
    room an English take has before it runs into the next line."""
    out = []
    for i, l in enumerate(json.load(open(LINES, encoding="utf-8")) if os.path.exists(LINES) else []):
        who = {"grandpa": "Lute's Grandfather"}.get(l["speaker"], l["speaker"].replace("_", " ").title()) or "?"
        effort = l.get("kind") == "effort"
        note = f"at {l['start']:.2f} s in {l['track'].split('/')[-1]}; Korean {l['end'] - l['start']:.2f} s"
        if effort:
            note += "; wordless, speaker guessed from the voice: " + ", ".join(f"{k} {v:.2f}" for k, v in (l.get("who") or {}).items())
        out.append({"v": l["key"], "f": "CS_" + l["track"].split("/")[2], "d": "Cutscene effort" if effort else "Cutscene",
                    "n": i, "sp": who, "as": "", "en": l["en"] or f"(wordless: {l['ko']})", "t": l["en"], "ko": l["ko"],
                    "es": seconds(os.path.join(WORK, "wav", l["key"] + ".wav")),
                    "ks": round(l["slot_end"] - l["start"], 2),
                    "h": ["cutscene"] + (["effort"] if effort else []) + (["check"] if l.get("who_check") else []),
                    "k": "", "note": note})
    return out


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "plan":
        plan(sys.argv[2], sys.argv[3]); sys.exit()
    if len(sys.argv) == 3 and sys.argv[1] == "who":
        sys.path.insert(0, os.path.join(ROOT, "tools")); who(sys.argv[2]); sys.exit()
    if len(sys.argv) == 3 and sys.argv[1] == "mix":
        mix(sys.argv[2]); sys.exit()
    cmds = {"scan": scan, "transcribe": transcribe, "build": build, "ue4ss": ue4ss_list}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds: sys.exit(__doc__)
    cmds[sys.argv[1]]()
