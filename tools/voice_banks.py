"""The characters' voice banks (Sound/Voice/PC_*, Mon_*, NPC_*): battle grunts, skill shouts, menu and profile lines.
Unlike quest dialogue they have no subtitles, so their Korean is transcribed with Whisper and the English is written
per character in work/callouts/<char>.tsv (spoken lines) and work/grunts/<char>.tsv (grunts, as ElevenLabs prompts).

  python -I tools/voice_banks.py scan          extract every bank clip from the game and decode it to work/ko/
  <voice-design python> -I tools/voice_banks.py transcribe     Korean Whisper on clips not transcribed yet (GPU)
  <voice-design python> -I tools/voice_banks.py fit <wav> <ko wav> <kind> <category>   fit a picked take (the studio runs this)

work/voice_banks/clips.json: one entry per clip {v, bank, sec, ko, kind}. kind is "grunt" or "spoken", guessed from the
transcript and corrected by the grunt scripts. The studio lists the clips under "Voice banks" (entries()).
"""
import csv, glob, json, os, re, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
CLIPS = os.path.join(WORK, "voice_banks", "clips.json")

NAMES = {"PC_Cassius": "Kalsion", "PC_Cerise": "Cerese", "PC_Castela": "Castella", "PC_Lute_Awaken": "Lute (awakened)",
         "Mon_Gawron": "Gauron", "Mon_Knight_of_Organa": "Knight of Organa", "Mon_Orbis_Soldier": "Orbis Soldier",
         "Mon_Orbis_Crossbow_Soldier": "Orbis Crossbow Soldier", "NPC_Woman": "NPC Woman"}
SCRIPT_FILE = {"Lute (awakened)": "lute", "Orbis Crossbow Soldier": "orbis_soldier"}   # banks whose English lives in another character's script


def name(bank):
    return NAMES.get(bank) or re.sub(r"^(PC|Mon|NPC)_", "", bank).replace("_", " ")


def load():
    return json.load(open(CLIPS, encoding="utf-8")) if os.path.exists(CLIPS) else []


def save(clips):
    os.makedirs(os.path.dirname(CLIPS), exist_ok=True)
    json.dump(clips, open(CLIPS + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    os.replace(CLIPS + ".tmp", CLIPS)


HALLUCINATIONS = ("감사합니다", "시청해", "구독", "자막", "MBC")
GRUNT_SYLLABLES = re.compile(r"(으|아|하|헉|흐|크|읏|윽|헛|핫|흡|에|우|오|야|햐|흣|읍|후|허|합|앗|얍|큭|쿠|흥|흠|힘|쯧|이|엇|어)+")


def guess_kind(ko, sec):
    t = re.sub(r"[^가-힣]", "", ko)
    if not t or any(h in ko for h in HALLUCINATIONS): return "grunt"
    if len(set(t)) <= 2 or (len(t) <= 2 and sec < 1.2) or GRUNT_SYLLABLES.fullmatch(t): return "grunt"
    return "spoken"


def scan():
    """Extract the banks' sound assets and decode each clip into work/ko/<path>.wav (skips ones already there)."""
    sys.path.insert(0, os.path.join(ROOT, "tools")); import vo_batch as vb
    raw = os.path.join(WORK, "game_raw")
    subprocess.run(["pwsh", "-NoProfile", "-File", os.path.join(ROOT, "tools", "paktool.ps1"), "extract",
                    "-Pattern", r"Sound/Voice/(PC_|Mon_|NPC_)[^/]+/.*\.(uasset|uexp|ubulk)$", "-OutDir", raw,
                    "-PakFilter", "pakchunk*"], check=True)
    base = os.path.join(raw, "DS", "Content")
    have = {c["v"] for c in load()}; clips = load()
    for f in glob.glob(os.path.join(base, "Sound", "Voice", "*", "**", "*.uexp"), recursive=True):
        v = os.path.relpath(f[:-5], base).replace("\\", "/")
        if "/Quest_Voice/" in v or v.endswith("_Cue") or not os.path.exists(f[:-5] + ".ubulk"): continue
        for e in vb.EXTS:
            dst = vb.p(vb.WORK, "game", v + e)
            if not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(os.path.join(base, v + e), dst)
        vb.decode([{"voice": v}])
        if v not in have:
            clips.append({"v": v, "bank": v.split("/")[2], "sec": None, "ko": None, "kind": None})
    # clips that ship only as localized copies (L10N/<culture>/..., the same Korean audio in each): marked "l10n",
    # decoded from the ko-KR copy; vo_batch grafts every copy and no base asset (vo_batch.game_asset)
    loc = os.path.join(base, "L10N")
    for f in glob.glob(os.path.join(loc, "ko-KR", "Sound", "Voice", "*", "**", "*.uexp"), recursive=True):
        v = os.path.relpath(f[:-5], os.path.join(loc, "ko-KR")).replace("\\", "/")
        if not re.match(r"Sound/Voice/(PC_|Mon_|NPC_)", v) or v.endswith("_Cue") or not os.path.exists(f[:-5] + ".ubulk"): continue
        if os.path.exists(os.path.join(base, v + ".uexp")) or v in have: continue
        for cult in os.listdir(loc):
            if not os.path.exists(os.path.join(loc, cult, v + ".uexp")): continue
            for e in vb.EXTS:
                dst = vb.p(vb.WORK, "game", "L10N", cult, v + e)
                if not os.path.exists(dst):
                    os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copyfile(os.path.join(loc, cult, v + e), dst)
        vb.decode([{"voice": v, "l10n_only": True}])
        clips.append({"v": v, "bank": v.split("/")[2], "sec": None, "ko": None, "kind": None, "l10n": True})
        have.add(v)
    save(sorted(clips, key=lambda c: c["v"]))
    print(f"{len(clips)} bank clips ({sum(bool(c.get('l10n')) for c in clips)} only as localized copies); "
          f"run 'transcribe' next for the {sum(c['ko'] is None for c in clips)} new ones")


def transcribe():
    """Korean Whisper on every clip without a transcript (run with the voice-design venv, which has transformers)."""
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
        c["kind"] = guess_kind(c["ko"], c["sec"]); n += 1
        if n % 100 == 0: save(clips); print(n, flush=True)
    save(clips); print(f"transcribed {n}")


def scripts(char):
    """{clip name: English} from work/callouts/<char>.tsv, {clip name: prompt} from work/grunts/<char>.tsv, and
    {clip name: note} from the callouts' note column ("CHECK: ..." marks a guess the user should confirm by ear)."""
    out, notes = [], {}
    for kind, col in (("callouts", "en"), ("grunts", "prompt")):
        f = os.path.join(WORK, kind, char + ".tsv")
        rows = list(csv.DictReader(open(f, encoding="utf-8"), delimiter="\t")) if os.path.exists(f) else []
        out.append({r["clip"]: r[col] for r in rows})
        notes.update({r["clip"]: r["note"].strip() for r in rows if (r.get("note") or "").strip()})
    return out + [notes]


def entries(seconds):
    """Line-list entries for the studio (same fields as build_line_review.build), folder "VB_<character>".
    seconds(path) gives a wav's length, or None."""
    out, cache = [], {}
    for i, c in enumerate(load()):
        who = name(c["bank"])
        key = SCRIPT_FILE.get(who) or who.lower().replace(" ", "_")
        if key not in cache: cache[key] = scripts(key)
        spoken, grunts, notes = cache[key]
        clip = c["v"].split("/")[-1]
        kind = "grunt" if clip in grunts else "spoken" if clip in spoken else (c.get("kind") or "spoken")
        en = grunts.get(clip) or spoken.get(clip) or ""
        cat = re.sub(r"^\d+_", "", c["v"].split("/")[-2]).replace("_", " ")
        out.append({"v": c["v"], "f": "VB_" + who, "d": cat, "n": i, "sp": who.replace(" (awakened)", ""),
                    "as": "awakened" if "(awakened)" in who else "", "en": en or "(no English yet)", "t": en,
                    "ko": c.get("ko") or "", "es": seconds(os.path.join(WORK, "wav", c["v"] + ".wav")),
                    "ks": c.get("sec"), "h": [kind] + (["check"] if "CHECK" in notes.get(clip, "") else []), "k": kind,
                    "note": notes.get(clip, "")})
    return out




# -- fitting a picked take to its Korean clip (run by the studio's "use" on voice-bank clips) -----------------
TIMED = ("Attack", "Hit", "Die", "Dodge", "Falling", "Action", "AirAttack", "Stomp", "Motion")   # cued by animations


def sound_span(w, sr, floor=0.1):
    """(start, end) seconds where the clip is louder than floor x its peak (10 ms frames), or None if silent."""
    import numpy as np
    hop = max(1, int(sr * 0.01))
    e = np.sqrt(np.convolve(w ** 2, np.ones(hop) / hop, "valid")[::hop])
    on = np.nonzero(e > max(e.max() * floor, 1e-4))[0]
    return (on[0] / 100, (on[-1] + 1) / 100) if len(on) else None


def fit(path, ko_path, kind, category):
    """Rewrite the wav at path to sit like the Korean clip: its sound starts when the Korean's does (silence cut or
    padded in front), a short fade after its sound ends, and the same loudness (RMS over the sounding part).
    Nothing is time-stretched; a take much longer than the Korean is left long and shows the studio's 'long' hint."""
    import numpy as np, soundfile as sf
    w, sr = sf.read(path); w = w.mean(1) if w.ndim > 1 else w
    k, ksr = sf.read(ko_path); k = k.mean(1) if k.ndim > 1 else k
    a, b = sound_span(w, sr) or (0, len(w) / sr)
    ka, kb = sound_span(k, ksr) or (0, len(k) / ksr)
    timed = kind == "grunt" or category in TIMED or category.startswith("Skill")
    lead = ka if timed else min(ka, 0.05)                    # menu lines: just a short lead-in
    tail = 0.08
    x = w[int(a * sr):min(len(w), int((b + tail) * sr))].copy()
    f = min(len(x), int(tail * sr)); x[len(x) - f:] *= np.linspace(1, 0, f)
    rms = lambda s: float(np.sqrt(np.mean(s ** 2))) if len(s) else 0.0
    ko_rms, en_rms = rms(k[int(ka * ksr):int(kb * ksr)]), rms(w[int(a * sr):int(b * sr)])
    if ko_rms > 0 and en_rms > 0:
        x *= min(ko_rms / en_rms, 4.0)
    peak = np.abs(x).max()
    if peak > 0.98: x *= 0.98 / peak                         # no clipping
    x = np.concatenate([np.zeros(int(lead * sr)), x])
    sf.write(path, x, sr, subtype="PCM_16")
    return round(len(x) / sr, 2)


if __name__ == "__main__":
    if sys.argv[1] == "fit":   # fit <wav> <korean wav> <kind> <category>  (voice-design python: numpy, soundfile)
        print(fit(*sys.argv[2:6]))
    else:
        {"scan": scan, "transcribe": transcribe}[sys.argv[1]]()
