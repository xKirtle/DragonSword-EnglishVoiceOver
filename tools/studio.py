"""VO studio: review lines, generate takes yourself, pick them. Replaces review/lines + line_candidates.py's loop.

  python -I tools/studio.py [--host 0.0.0.0] [--port 8766]      then open http://<host>:<port>/

What it does
  * Lists every line (build_line_review.build), with your flags, notes, heard / revisit marks
    (review/choices/line_notes.json, the same file the old line browser used).
  * Takes: generate any number for a line with the text and settings you type, on IndexTTS or CosyVoice 3.
    The engines run as workers that keep their model loaded (tts_line.py --serve, cosy_line.py --serve), so a
    take is ready in seconds; score_worker.py applies [pause]/[natural]/[emph]/[stress] markers and
    transcribes each take with Whisper. Workers start on first use and stop after IDLE_MINUTES unused.
  * "Use" puts a take in place at once: work/wav/<line>.wav (the previous take goes to work/prev_takes/),
    a pinned sidecar, and the wording/settings in voices/spoken_text.csv so batch runs keep it. Nothing is
    encoded or packed: run `python -I tools/run_fast.py --rescan` before installing.
  * Takes made outside the page (by Claude, by scripts) arrive through tools/studio_cli.py and show up
    on their line, marked with who made them.

Files: work/studio/takes.json (every take), work/studio/audio/<take>.wav, work/studio/*.log (worker logs).
The page is studio/web/ (Preact + htm from studio/web/vendor, no build step).
"""
import argparse, csv, functools, http.server, itertools, json, os, queue, re, shutil, subprocess, sys, threading, time, traceback
import gzip, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import vo_batch as vb  # noqa: E402
import build_line_review as blr  # noqa: E402
import voice_banks  # noqa: E402
import cutscenes  # noqa: E402
import story  # noqa: E402
import official_refs  # noqa: E402

ROOT = config.ROOT
WEB = os.path.join(ROOT, "studio", "web")
DIR = os.path.join(ROOT, "work", "studio")
AUDIO_DIR = os.path.join(DIR, "audio")
TAKES = os.path.join(DIR, "takes.json")
NOTES = os.path.join(ROOT, "review", "choices", "line_notes.json")
SPOKEN = os.path.join(ROOT, "voices", "spoken_text.csv")
SPOKEN_COLS = ["voice", "text", "emo_alpha", "emo_vector", "why", "segment_emo", "gap", "engine", "instruct"]
FIXED = os.path.join(ROOT, "work", "fixed_lines.json")
ENGINES = {"indextts": "IndexTTS 2.5", "cosyvoice": "CosyVoice 3"}
IMPORTED = {"elevenlabs": "ElevenLabs"}   # takes made elsewhere and added (no generator here)
IDLE_MINUTES = 20
EXTRA_CATEGORIES = [("cutscene", "Cutscenes", "Scene voice tracks, line by line"),
                    ("bank", "Voice banks", "Combat callouts and grunts, per character")]
MAX_TAKES_PER_REQUEST = 24
MAX_BODY = 4_000_000
NAME_VOICE = "Lute"                      # who reads the Names roll call
NAME_SENTENCE = "Have you met {}?"       # a name alone comes out unreliably; in a sentence it is said naturally
ISSUES = ["Mispronounced", "Wrong emotion", "Garbled / cut off", "Wrong voice", "Pace", "Other"]
MARK = re.compile(r"\[(?:pause|natural|emph|stress)[^\]]*\]")


def unmark(t):
    return re.sub(r"\s+", " ", MARK.sub(" ", t)).strip()


def save_json(path, data, **kw):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, **kw)
    for i in range(50):   # Windows refuses to replace a file another program has open for a moment: retry
        try:
            return os.replace(path + ".tmp", path)
        except PermissionError:
            time.sleep(0.1)
    os.replace(path + ".tmp", path)


def forever(loop):
    """Worker-thread body: one failure is logged and the loop carries on (a dead thread silently stops a queue)."""
    @functools.wraps(loop)
    def run(*a):
        while True:
            try:
                loop(*a)
            except Exception:
                import traceback; traceback.print_exc()
                time.sleep(1)
    return run


def engine_of(voice):
    return "cosyvoice" if "cosy" in str(voice.get("generation", {}).get("engine", "")).lower() else "indextts"


# ---------------------------------------------------------------------------------------------- events
class Events:
    """Server-sent events: every page open gets each change (takes, queue, line updates)."""
    def __init__(self):
        self.clients, self.lock = [], threading.Lock()

    def add(self):
        q = queue.Queue(maxsize=1000)
        with self.lock: self.clients.append(q)
        return q

    def drop(self, q):
        with self.lock:
            if q in self.clients: self.clients.remove(q)

    def send(self, kind, data):
        msg = f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        with self.lock:
            for q in list(self.clients):
                try: q.put_nowait(msg)
                except queue.Full: self.clients.remove(q)


EVENTS = Events()


# ---------------------------------------------------------------------------------------------- workers
class Worker:
    """A model process that stays loaded. call() sends one request and waits for its "@@done"/"@@fail" line."""
    def __init__(self, name, cmd, cwd=None):
        self.name, self.cmd, self.cwd = name, cmd, cwd or ROOT
        self.proc, self.lock, self.last, self.state = None, threading.Lock(), 0.0, "stopped"
        self.log = os.path.join(DIR, f"{name}.log")

    def _start(self):
        self._set("starting")
        logf = open(self.log, "a", encoding="utf-8")
        logf.write(f"\n==== {time.strftime('%Y-%m-%d %H:%M:%S')} start\n"); logf.flush()
        self.proc = subprocess.Popen(self.cmd, cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=logf, text=True, encoding="utf-8", errors="replace", bufsize=1,
                                     env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1"))
        self.logf = logf
        while True:   # model loading: everything up to "@@ready" is log
            line = self.proc.stdout.readline()
            if not line:
                self.proc = None; self._set("crashed")
                raise RuntimeError(f"{self.name} worker exited while starting (see {os.path.relpath(self.log, ROOT)})")
            if line.startswith("@@ready"):
                break
            logf.write(line); logf.flush()
        self._set("ready")

    def _set(self, state):
        self.state = state
        EVENTS.send("worker", {"name": self.name, "state": state})

    def call(self, req):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._start()
            self._set("busy")
            try:
                self.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n"); self.proc.stdin.flush()
                while True:
                    line = self.proc.stdout.readline()
                    if not line:
                        self.proc = None
                        raise RuntimeError(f"{self.name} worker crashed (see {os.path.relpath(self.log, ROOT)})")
                    if line.startswith("@@done ") or line.startswith("@@fail "):
                        res = json.loads(line[7:])
                        if res.get("id") != req["id"]:
                            continue
                        if line.startswith("@@fail"):
                            raise RuntimeError(res.get("error", "failed"))
                        return res
                    self.logf.write(line); self.logf.flush()
            finally:
                self.last = time.time()
                if self.proc is not None: self._set("ready")
                elif self.state != "crashed": self._set("crashed")

    def stop_if_idle(self):
        if self.proc is not None and not self.lock.locked() and time.time() - self.last > IDLE_MINUTES * 60:
            with self.lock:
                try: self.proc.stdin.close(); self.proc.wait(timeout=30)
                except Exception: self.proc.kill()
                self.proc = None; self._set("stopped")


WORKERS = {
    "indextts": Worker("indextts", ["python", "-m", "uv", "run", "python", os.path.join(vb.T, "tts_line.py"), "--serve"],
                       cwd=vb.INDEXTTS),
    "cosyvoice": Worker("cosyvoice", [os.path.join(config.get("cosyvoice_dir"), ".venv", "Scripts", "python.exe"), "-I",
                                      os.path.join(vb.T, "cosy_line.py"), "--serve"]),
    "score": Worker("score", [vb.VOICEDESIGN_PY, "-I", os.path.join(vb.T, "score_worker.py")]),
}


# ---------------------------------------------------------------------------------------------- state
class Studio:
    def __init__(self):
        t = time.time()
        self.voices = vb.load_voices()

        class A: quest = None; speaker = None; wordless_only = False
        sel = vb.select(A, self.voices)
        self.plan_lines = {l["voice"]: l for l in sel[0]}
        # quest lines, then the banks' clips, then the cutscene lines, then every line the game never voiced
        self.lines = blr.build(self.voices, sel) + voice_banks.entries(blr.seconds) + cutscenes.entries(blr.seconds)
        self.lines += place_lines(self.lines)
        self.by_v = {x["v"]: x for x in self.lines}
        for x in self.lines: x["em"] = None if x.get("u") else en_stamp(x["v"])
        os.makedirs(AUDIO_DIR, exist_ok=True)
        self.takes = json.load(open(TAKES, encoding="utf-8"))["takes"] if os.path.exists(TAKES) else {}
        resume = []
        for tk in self.takes.values():   # takes cut short by a restart: pick them up again
            if tk["status"] == "scoring" and os.path.exists(os.path.join(AUDIO_DIR, tk["id"] + ".wav")):
                resume.append(("score", tk["id"]))
            elif tk["status"] in ("queued", "generating") and tk.get("job"):
                tk["status"] = "queued"; resume.append((tk["engine"], tk["id"]))
            elif tk["status"] in ("queued", "generating", "scoring"):
                tk["status"], tk["error"] = "failed", "the studio was restarted before this take finished"
        n = json.load(open(NOTES, encoding="utf-8"))["choices"] if os.path.exists(NOTES) else {}
        self.notes = {"notes": n.get("notes", {}), "heard": n.get("heard", []), "revisit": n.get("revisit", [])}
        self.lock = threading.RLock()
        self.seq = itertools.count(int(time.time() * 1000) % 10**9)
        self.q = {e: queue.Queue() for e in ENGINES}
        self.score_q = queue.Queue()
        self.ref_texts = {}
        for e in ENGINES:
            threading.Thread(target=self._engine_loop, args=(e,), daemon=True).start()
        threading.Thread(target=self._score_loop, daemon=True).start()
        threading.Thread(target=self._idle_loop, daemon=True).start()
        threading.Thread(target=self._alt_loop, daemon=True).start()
        for q, tid in resume:
            (self.score_q if q == "score" else self.q[q]).put(tid)
        print(f"studio: {len(self.lines)} lines, {len(self.takes)} takes ({time.time() - t:.0f}s to load)", flush=True)

    # -- persistence
    def save_takes(self):
        with self.lock:
            snap = {k: dict(v) for k, v in self.takes.items()}   # threads update takes while this writes
            save_json(TAKES, {"takes": snap}, indent=0)

    def save_notes(self, data):
        with self.lock:
            self.notes = {"notes": data.get("notes", {}), "heard": data.get("heard", []), "revisit": data.get("revisit", [])}
            save_json(NOTES, {"saved": time.strftime("%Y-%m-%d %H:%M:%S"), "choices": self.notes}, indent=1)

    def public(self, tk):
        return {k: v for k, v in tk.items() if k not in ("job",)}

    def changed(self, tk):
        self.save_takes(); EVENTS.send("take", self.public(tk)); self.send_queue()

    def send_queue(self):
        with self.lock:
            st = [t["status"] for t in self.takes.values()]
        EVENTS.send("queue", {s: st.count(s) for s in ("queued", "generating", "scoring")})

    # -- making takes
    def new_take(self, v, engine, text, label, source, settings):
        tid = f"t{next(self.seq):09d}"
        return {"id": tid, "v": v, "engine": engine, "text": text, "label": label or "", "source": source,
                "settings": settings, "status": "queued", "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                "heard": None, "wer": None, "seconds": None, "error": None, "hidden": False, "used": False}

    def ref_text(self, speaker):
        """Transcript of a voice's reference clip (CosyVoice clones better with it); NPC variants use their source's."""
        if speaker in self.ref_texts: return self.ref_texts[speaker]
        v = self.voices[speaker]; txt = v.get("reference_text")
        if not txt and v.get("variant_of"):
            for d, _, fs in os.walk(os.path.join(ROOT, "voices")):
                if "voice.json" in fs:
                    try: o = json.load(open(os.path.join(d, "voice.json"), encoding="utf-8"))
                    except ValueError: continue
                    if o.get("character") == v["variant_of"] and o.get("reference_text"):
                        txt = o["reference_text"]; break
        self.ref_texts[speaker] = txt
        return txt

    def generate(self, v, engine, text, n, label="", source="you", settings=None):
        settings = {k: str(x) for k, x in (settings or {}).items() if x not in (None, "")}
        if self.by_v.get(v, {}).get("u"):
            raise ValueError("the game has no voice row for this line: it can only be voiced through the voice mod (later)")
        if v not in self.plan_lines: raise ValueError("this line is not generated by a voice (crowd, kept Korean or uncast)")
        if engine not in ENGINES: raise ValueError(f"unknown engine {engine}")
        line = self.plan_lines[v]
        if line.get("crowd"): raise ValueError("crowd lines are mixed from several voices: not generated here")
        text = re.sub(r"\*([\w']+)\*", r"\1 [emph]", text.strip())   # *word*: keep only takes stressing it
        if not unmark(text).replace("|", "").strip(): raise ValueError("no text")
        n = max(1, min(int(n), MAX_TAKES_PER_REQUEST))
        if engine == "indextts":
            lv = dict(line, text=unmark(text), seg_emo=settings.get("segment_emo", ""), gap=settings.get("gap", ""),
                      emo_vector=settings.get("emo_vector", ""), emo_alpha=settings.get("emo_alpha", ""))
            jobs = vb.plan([lv], self.voices, True, keep_pinned=False)
            if not jobs: raise ValueError("nothing to generate (silent line?)")
            job = jobs[0]; job.pop("sidecar", None)
        else:
            voice = self.voices[line["speaker"]]
            job = {"ref_wav": voice["ref_path"], "ref_text": self.ref_text(line["speaker"]),
                   "text": unmark(text).replace("|", " "), "instruct": settings.get("instruct", "")}
        made = []
        with self.lock:
            for _ in range(n):
                tk = self.new_take(v, engine, text, label, source, settings)
                tk["job"] = job; self.takes[tk["id"]] = tk; made.append(tk)
        for tk in made:
            self.q[engine].put(tk["id"]); EVENTS.send("take", self.public(tk))
        self.save_takes(); self.send_queue()
        return [t["id"] for t in made]

    def add(self, v, wav, text, engine, label="", source="claude", settings=None, scored=None):
        """A take made elsewhere (wav anywhere under the repository): copied in, then scored unless scored is given."""
        src = os.path.realpath(wav)
        if not src.startswith(os.path.realpath(ROOT) + os.sep) or not src.endswith(".wav") or not os.path.isfile(src):
            raise ValueError("wav must be a .wav file inside the repository")
        if v not in self.by_v: raise ValueError("unknown line")
        tk = self.new_take(v, engine if engine in ENGINES or engine in IMPORTED else "indextts", text, label, source, settings or {})
        shutil.copyfile(src, os.path.join(AUDIO_DIR, tk["id"] + ".wav"))
        with self.lock: self.takes[tk["id"]] = tk
        if scored:
            tk.update(status="ready", heard=scored.get("heard"), wer=scored.get("wer"),
                      seconds=scored.get("seconds") or round(vb.wav_seconds(os.path.join(AUDIO_DIR, tk["id"] + ".wav")), 2))
            self.changed(tk)
        else:
            tk["status"] = "scoring"; self.changed(tk); self.score_q.put(tk["id"])
        return tk["id"]

    @forever
    def _alt_loop(self):
        """Extra takes the batch made (work/alt_takes/manifest.jsonl, e.g. laughter lines) become takes to pick from."""
        man = os.path.join(vb.ALT_TAKES, "manifest.jsonl")
        while True:
            if os.path.exists(man):
                mine = man + f".{os.getpid()}"
                try: os.replace(man, mine)
                except PermissionError: time.sleep(5); continue   # the batch is appending right now
                for l in open(mine, encoding="utf-8"):
                    if not l.strip(): continue
                    x = json.loads(l)
                    try:
                        if os.path.exists(x["wav"]) and x["v"] in self.by_v:
                            self.add(x["v"], x["wav"], x["text"], "cosyvoice", x.get("label", "batch take"), "batch")
                        if os.path.exists(x["wav"]): os.remove(x["wav"])
                    except Exception:
                        traceback.print_exc()
                os.remove(mine)
                self.save_takes()
            time.sleep(30)

    @forever
    def _engine_loop(self, engine):
        while True:
            tid = self.q[engine].get()
            tk = self.takes.get(tid)
            if not tk or tk["status"] != "queued": continue
            tk["status"] = "generating"; self.changed(tk)
            try:
                job = dict(tk["job"])
                if engine == "indextts":
                    job["voice"] = tid
                    WORKERS["indextts"].call({"id": tid, "job": job, "out_dir": AUDIO_DIR})
                else:
                    WORKERS["cosyvoice"].call({"id": tid, "job": job, "out": os.path.join(AUDIO_DIR, tid + ".wav")})
                tk["status"] = "scoring"; tk.pop("job", None); self.changed(tk)
                self.score_q.put(tid)
            except Exception as e:
                tk.update(status="failed", error=str(e)); tk.pop("job", None); self.changed(tk)

    @forever
    def _score_loop(self):
        while True:
            tid = self.score_q.get()
            tk = self.takes.get(tid)
            if not tk: continue
            try:
                r = WORKERS["score"].call({"id": tid, "path": os.path.join(AUDIO_DIR, tid + ".wav"), "text": tk["text"]})
                if r["ok"]:
                    tk.update(status="ready", heard=r["heard"], wer=r["wer"], seconds=r["seconds"])
                else:
                    tk.update(status="dropped", error="failed its marker check (no natural pause / word not stressed)")
            except Exception as e:
                tk.update(status="failed", error=str(e))
            self.changed(tk)

    @forever
    def _idle_loop(self):
        while True:
            time.sleep(60)
            for w in WORKERS.values(): w.stop_if_idle()

    # -- names: the pronunciation roll call (Names view)
    def names(self):
        """voices/names_check.txt, each with its CosyVoice respelling from voices/pronounce_cosy.csv."""
        say = dict(vb.cosy_pronunciations())
        f = os.path.join(ROOT, "voices", "names_check.txt")
        ns = [l.strip() for l in open(f, encoding="utf-8") if l.strip() and not l.startswith("#")] if os.path.exists(f) else []
        return [{"name": n, "say": say.get(n, "")} for n in ns]

    def gen_name(self, name, say, n=2, speaker=NAME_VOICE):
        """Takes of `speaker` saying the name (as respelled) in a short sentence; one word alone comes out unreliably."""
        return self.gen_sample("name:" + name, speaker, NAME_SENTENCE.format(say or name), say or name, n)

    def gen_sample(self, key, speaker, text, label, n=2, ref=None, ref_text=None):
        """CosyVoice takes of a voice saying any text, filed under `key` (not a game line): names, cast checks.
        ref: another reference clip for the voice (a candidate in the Casting view); ref_text: what that clip says,
        when it isn't the voice's own reference text."""
        voice = self.voices[speaker]
        job = {"ref_wav": ref or voice["ref_path"], "ref_text": ref_text or self.ref_text(speaker), "text": text}
        made = []
        with self.lock:
            for _ in range(max(1, min(int(n), 8))):
                tk = self.new_take(key, "cosyvoice", text, label, "you", {})
                tk["job"] = job; self.takes[tk["id"]] = tk; made.append(tk)
        for tk in made:
            self.q["cosyvoice"].put(tk["id"]); EVENTS.send("take", self.public(tk))
        self.save_takes(); self.send_queue()
        return [t["id"] for t in made]

    def set_say(self, name, say):
        """Save (or with an empty / identical say, remove) a name's respelling in voices/pronounce_cosy.csv."""
        f = os.path.join(ROOT, "voices", "pronounce_cosy.csv")
        rows = list(csv.DictReader(open(f, encoding="utf-8"))) if os.path.exists(f) else []
        rows = [r for r in rows if r["word"] != name]
        if say and say != name:
            rows.append({"word": name, "say": say, "why": f"Names view, {time.strftime('%Y-%m-%d')}"})
        with open(f + ".tmp", "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["word", "say", "why"]); w.writeheader(); w.writerows(rows)
        os.replace(f + ".tmp", f)
        EVENTS.send("names", self.names())

    # -- casting: the cast and the NPC pool (Casting view)
    def cast(self):
        info = {c["name"]: c for c in json.load(open(os.path.join(ROOT, "voices", "cast.json"), encoding="utf-8"))}
        npc = json.load(open(os.path.join(ROOT, "voices", "npc_pool.json"), encoding="utf-8"))
        count, side = {}, {}   # lines the game voices (quest dialogue, cutscenes); lines it never voiced
        for x in self.lines:
            if x["f"].startswith("VB_"): continue
            if x.get("u"): side[x["sp"]] = side.get(x["sp"], 0) + 1
            else: count[x["sp"]] = count.get(x["sp"], 0) + 1
        own = {}   # voice -> minor speakers who use it (disguises, "own:" voices)
        for spk, x in npc.items():
            kind, _, who = x.get("voice", "").partition(":")
            if kind in ("cast", "own") and who != spk: own.setdefault(who, []).append(spk)
        # the main cast in cast.json order, then every other character with a voice of their own (Barduk, Gauron...);
        # NPC variants of the pool voices are listed under the NPC pool instead
        names = list(info) + sorted(n for n, v in self.voices.items()
                                    if n not in info and v.get("character") == n and "/_npc/" not in v["ref_path"].replace("\\", "/"))
        pcs = set(story.playable())   # playable characters count as main cast (the official VO voices them)
        off = {s: [{"file": c["file"], "heard": c["heard"], "sec": c["sec"], "role": c.get("role", "")} for c in cs if c["pick"]]
               for s, cs in official_refs.load(official_refs.INDEX, {}).items()}   # the official English VO's clips
        cast = []
        for n in names:
            v = self.voices.get(n); c = info.get(n, {})
            if not v: continue
            g = v.get("generation", {})
            por = c.get("portrait") or "Icon_Character_" + n.replace(" ", "")
            cands, cur = self.candidates(n)
            cast.append({"name": n, "lines": count.get(n, 0), "unvoiced": side.get(n, 0), "main": n in info or n in pcs,
                         "profile": c.get("profile", ""),
                         "candidates": cands, "current": cur, "official": off.get(n, []),
                         "description": v.get("description", ""), "engine": g.get("engine", ""),
                         "settings": {k: g[k] for k in ("emo_alpha", "duration_factor", "exclaim_pause") if k in g},
                         "why": g.get("why", ""), "also": own.get(n, []), "sample": self.sample_line(n),
                         "portrait": f"/img/cast/{por}.png" if por and os.path.exists(os.path.join(ROOT, "review", "cast", por + ".png")) else ""})
        pool = [{"speaker": spk, "voice": x.get("voice", ""), "why": x.get("why", ""), "lines": count.get(spk, x.get("lines", 0)),
                 "unvoiced": side.get(spk, 0), "official": off.get(spk, []),
                 "playable": spk in self.voices} for spk, x in npc.items()]
        pool.sort(key=lambda p: -p["lines"])
        # speakers nobody has cast yet: everyone with lines who has no voice and no npc_pool.json entry
        known = set(self.voices) | set(npc) | set(info) | pcs
        new = {}
        for x in self.lines:
            if x["sp"] not in known and x["sp"] != "Narration" and not x["f"].startswith("VB_"):
                n = new.setdefault(x["sp"], {"speaker": x["sp"], "lines": 0, "unvoiced": 0, "cats": {}})
                n["lines"] += 1; n["unvoiced"] += 1 if x.get("u") else 0
                n["cats"][x.get("c", "")] = n["cats"].get(x.get("c", ""), 0) + 1
        prof = npc_profiles()
        for n in new.values(): n["profile"] = prof.get(n["speaker"]); n["official"] = off.get(n["speaker"], [])
        return {"cast": cast, "pool": pool, "new": sorted(new.values(), key=lambda n: -n["lines"]),
                "own_voice_lines": story.OWN_VOICE_LINES}

    def candidates(self, name):
        """voices/<voice>/candidates (tools/clean_reference.py, later redesigns): [{id, label, pitch, ...}], and the
        one the voice uses now (voice.json "reference_from", "original" until one is picked)."""
        d = os.path.dirname(self.voices[name]["ref_path"])
        cf = os.path.join(d, "candidates", "candidates.json")
        if not os.path.exists(cf): return [], "original"
        c = json.load(open(cf, encoding="utf-8"))
        vj = json.load(open(os.path.join(d, "voice.json"), encoding="utf-8"))
        return [dict(id=k, **v) for k, v in c.items()], vj.get("reference_from", "original")

    def cand_path(self, name, cid):
        d = os.path.join(os.path.dirname(self.voices[name]["ref_path"]), "candidates")
        path = os.path.realpath(os.path.join(d, cid + ".wav"))
        if not path.startswith(os.path.realpath(d) + os.sep) or not os.path.isfile(path): raise ValueError("unknown candidate")
        return path

    def cand_text(self, name, cid):
        """What a candidate says, when it isn't the voice's reference text (candidates.json "text")."""
        f = os.path.join(os.path.dirname(self.cand_path(name, cid)), "candidates.json")
        return (json.load(open(f, encoding="utf-8")).get(cid, {}).get("text") if os.path.exists(f) else None) or None

    def use_candidate(self, name, cid):
        """Make a candidate the voice's reference (the as-cast clip stays as candidates/original.wav). Every line of
        the voice regenerates on the next run, since its hash includes the reference."""
        src = self.cand_path(name, cid)
        d = os.path.dirname(self.voices[name]["ref_path"])
        vf = os.path.join(d, "voice.json"); vj = json.load(open(vf, encoding="utf-8"))
        ref = os.path.join(d, vj["reference_wav"]); cdir = os.path.dirname(src)
        cf = os.path.join(cdir, "candidates.json"); cands = json.load(open(cf, encoding="utf-8")) if os.path.exists(cf) else {}
        same = lambda a, b: os.path.getsize(a) == os.path.getsize(b) and open(a, "rb").read() == open(b, "rb").read()
        prev = vj.get("reference_from", "original")
        if os.path.exists(ref) and not any(same(ref, os.path.join(cdir, k + ".wav")) for k in list(cands) + ["original"]
                                           if os.path.isfile(os.path.join(cdir, k + ".wav"))):
            # the reference in use is on no card (edited by hand, or a card since removed): keep it as a version, so
            # this switch can be undone
            prev = "previous_" + time.strftime("%Y%m%d_%H%M%S")
            shutil.copyfile(ref, os.path.join(cdir, prev + ".wav"))
            cands[prev] = {"label": f"in use before {cid} ({time.strftime('%d %b %H:%M')})", "text": vj.get("reference_text", "")}
            save_json(cf, cands, indent=2)
        tmp = ref + ".new"; shutil.copyfile(src, tmp)
        for attempt in range(10):   # Windows refuses to replace a file another reader holds open: wait for it
            try: os.replace(tmp, ref); break
            except OSError:
                if attempt == 9:
                    os.remove(tmp)
                    raise RuntimeError(f"{name}'s reference.wav is in use by another program; nothing was changed, try again")
                time.sleep(0.5)
        hist = vj.setdefault("reference_history", [])   # what was in use before each switch, newest last
        hist.append({"from": prev, "to": cid, "at": time.strftime("%Y-%m-%d %H:%M:%S")}); del hist[:-20]
        vj["reference_from"] = cid
        text = self.cand_text(name, cid)
        if text:   # the clip says other words: the transcript CosyVoice clones with has to follow it
            vj.setdefault("reference_text_original", vj.get("reference_text", ""))
            vj["reference_text"] = text
        elif "reference_text_original" in vj:   # back to a clip of the original script
            vj["reference_text"] = vj.pop("reference_text_original")
        save_json(vf, vj, indent=2)
        with self.lock:
            self.voices = vb.load_voices(); self.ref_texts.clear()

    def sample_line(self, speaker):
        """One of the speaker's own lines, 8-20 words, for a cast check."""
        for x in self.lines:
            if x["sp"] == speaker and not x["f"].startswith("VB_") and 8 <= len(x["en"].split()) <= 20 and "\n" not in x["en"]:
                return vb.clean_text_cosy(x["en"])
        return ""

    # -- using a take
    def use_many(self, ids):
        """use() for many takes, writing spoken_text.csv and fixed_lines.json once at the end."""
        batch = {"rows": {r["voice"]: r for r in csv.DictReader(open(SPOKEN, encoding="utf-8"))} if os.path.exists(SPOKEN) else {},
                 "fixed": json.load(open(FIXED, encoding="utf-8")) if os.path.exists(FIXED) else {}}
        done, errors = 0, []
        for tid in ids:
            try: self.use(tid, batch); done += 1
            except Exception as e: errors.append(f"{tid}: {e}")
        self.write_spoken(batch["rows"]); save_json(FIXED, batch["fixed"], indent=1)
        return {"done": done, "errors": errors[:20]}

    def write_spoken(self, rows):
        with open(SPOKEN + ".tmp", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=SPOKEN_COLS); w.writeheader()
            for r in rows.values(): w.writerow({c: r.get(c) or "" for c in SPOKEN_COLS})
        os.replace(SPOKEN + ".tmp", SPOKEN)

    def use(self, tid, batch=None):
        tk = self.takes[tid]
        if tk["status"] != "ready": raise ValueError("only finished takes can be used")
        v, src = tk["v"], os.path.join(AUDIO_DIR, tid + ".wav")
        dst = vb.p(vb.WORK, "wav", v)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        side = json.load(open(dst + ".json")) if os.path.exists(dst + ".json") else {}
        if os.path.exists(dst + ".wav"):
            prev = os.path.join(ROOT, "work", "prev_takes", v.split("/")[-1] + time.strftime("__%Y%m%d-%H%M%S.wav"))
            os.makedirs(os.path.dirname(prev), exist_ok=True); shutil.copyfile(dst + ".wav", prev)
        shutil.copyfile(src, dst + ".wav.part"); os.replace(dst + ".wav.part", dst + ".wav")
        seconds = tk["seconds"]
        if "/Quest_Voice/" not in v and v in self.by_v and self.by_v[v].get("k"):   # voice-bank clip: fit it to the Korean
            ko = vb.p(vb.WORK, "ko", v) + ".wav"
            if os.path.exists(ko):
                r = subprocess.run([vb.VOICEDESIGN_PY, "-I", os.path.join(vb.T, "voice_banks.py"), "fit", dst + ".wav", ko,
                                    self.by_v[v]["k"], self.by_v[v]["d"]], capture_output=True, text=True)
                if r.returncode: raise RuntimeError("fitting the clip failed: " + r.stderr[-300:])
                seconds = float(r.stdout.strip().splitlines()[-1])
        s = tk.get("settings") or {}
        rows = batch["rows"] if batch else ({r["voice"]: r for r in csv.DictReader(open(SPOKEN, encoding="utf-8"))} if os.path.exists(SPOKEN) else {})
        rows[v] = {"voice": v, "text": tk["text"], "emo_alpha": s.get("emo_alpha", ""), "emo_vector": s.get("emo_vector", ""),
                   "why": "studio: " + (tk.get("label") or f"take {tid}"), "segment_emo": s.get("segment_emo", ""),
                   "gap": s.get("gap", ""), "engine": "" if tk["engine"] == "indextts" else tk["engine"],
                   "instruct": s.get("instruct", "")}
        if not batch: self.write_spoken(rows)
        save_json(dst + ".json", {"hash": vb.sha("studio", tid), "text": tk["text"], "speaker": side.get("speaker", ""),
                                  "pinned": True, "picked": f"studio {tid}", "engine": tk["engine"],
                                  "time": time.strftime("%Y-%m-%d %H:%M")})
        fixed = batch["fixed"] if batch else (json.load(open(FIXED, encoding="utf-8")) if os.path.exists(FIXED) else {})
        n = self.notes["notes"].get(v, {})
        fixed[v] = dict(fixed.get(v, {}), time=time.strftime("%Y-%m-%d %H:%M"), picked=f"studio {tid}",
                        flag={"tags": sorted(n.get("tags", [])), "note": n.get("note", "")})
        if not batch: save_json(FIXED, fixed, indent=1)
        with self.lock:
            for o in self.takes.values():
                if o["v"] == v and o.get("used"):
                    o["used"] = False; EVENTS.send("take", self.public(o))
            tk["used"] = True
            x = self.by_v[v]
            x.update(t=tk["text"], es=seconds, heard=tk["heard"], wer=tk["wer"], em=en_stamp(v))
            h = [k for k in x["h"] if k not in ("words differ", "regenerated", "pinned", "long", "short", "very long")]
            x["h"] = h + blr.hints(x["es"], x["ks"], {}) + (["words differ"] if (tk["wer"] or 0) > blr.WER_HINT else []) + ["pinned"]
        self.changed(tk); EVENTS.send("line", x)


def npc_profiles():
    """voices/npc_profiles.json (tools/npc_profiles.py): who each uncast NPC is and how they should sound."""
    f = os.path.join(ROOT, "voices", "npc_profiles.json")
    return json.load(open(f, encoding="utf-8")) if os.path.exists(f) else {}


def place_lines(lines):
    """File every line under the story tree (tools/story.py), and return the dialogue lines not listed yet: those
    the game never voiced, as entries with no audio ("u": 1, v = "dlg/<dialog>/<index>").
    Fields added to each line: c (category), g / gt (group key / title), q / qt (quest key / title), o (play order)."""
    units = story.build()
    by_sid, by_dlg = {}, {}
    for x in units:
        by_sid.setdefault((x["dlg"], x["sid"]), x); by_sid.setdefault((None, x["sid"]), x); by_dlg.setdefault(x["dlg"], x)
    covered = set()
    for r in vb.load_extra():   # mod-route rows: "dialog:position:string ID"
        if ":" in r["dlg_id"]: covered.add(int(r["dlg_id"].split(":")[2]))

    def put(x, c, g, gt, q, qt, o):
        x.update(c=c, g=g, gt=gt, q=str(q) if q is not None else "", qt=qt or "", o=o)

    for x in lines:
        f = x["f"]
        if f.startswith("VB_"):
            put(x, "bank", f, f[3:], x["d"], x["d"], 0); continue
        if f.startswith("CS_"):
            m = re.match(r"CS_C(\d+)_", f)
            put(x, "cutscene", f"c{m.group(1)}" if m else "other", f"Chapter {m.group(1)}" if m else "Other scenes",
                f[3:], f[3:].replace("_", " "), x.get("n", 0)); continue
        try: d = int(x["d"])
        except ValueError: d = 0
        u = by_sid.get((d, x["n"])) or by_sid.get((None, x["n"])) or by_dlg.get(d)
        covered.add(x["n"])
        if u:
            put(x, u["cat"], u["group"], u["gtitle"], u["quest"], u["qtitle"], d * 1000 + u["idx"]); continue
        m = re.match(r"C(\d+)_MQ(\d+)", f)
        if m:
            put(x, "main", f"c{m.group(1)}", f"Chapter {m.group(1)}", 10000 + int(m.group(2)), f, d * 1000)
        else:
            put(x, "other", "other", "Other", f, f, d * 1000)
    out = []
    for u in units:
        if u["sid"] in covered: continue
        covered.add(u["sid"])   # the same string shown by several dialogs: listed once
        e = {"v": f"dlg/{u['dlg']}/{u['idx']}", "f": "", "d": str(u["dlg"]), "n": u["sid"], "sp": u["sp"], "as": "",
             "en": u["en"], "t": "", "ko": u["ko"], "es": None, "ks": None, "h": [], "note": "", "u": 1, "ty": u["type"]}
        put(e, u["cat"], u["group"], u["gtitle"], u["quest"], u["qtitle"], u["dlg"] * 1000 + u["idx"])
        out.append(e)
    return out


def en_stamp(v):
    """When the line's English audio was last written (whole seconds), or None: "heard" is per recording, so a line
    is unheard again once it is regenerated (or purged)."""
    try: return int(os.path.getmtime(os.path.join(ROOT, "work", "wav", v + ".wav")))
    except OSError: return None


# ---------------------------------------------------------------------------------------------- http
class Handler(http.server.SimpleHTTPRequestHandler):
    studio: Studio = None

    def log_message(self, fmt, *args):   # quiet: audio requests would flood the console
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        if len(body) > 100_000 and "gzip" in self.headers.get("Accept-Encoding", ""):   # /api/init is ~14 MB raw
            body = gzip.compress(body, 5); self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def send_file(self, path, ctype):
        data = open(path, "rb").read()
        self.send_response(200); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        S = self.studio
        if path == "/api/init":
            with S.lock:
                takes = [S.public(t) for t in S.takes.values() if not t.get("hidden")]
            voices = {k: {"engine": engine_of(v), "ref_text": bool(S.ref_text(k))}
                      for k, v in S.voices.items()}
            rl = story.roles(S.voices)
            return self.send_json({"lines": S.lines, "notes": S.notes, "takes": takes, "voices": voices,
                                   "engines": ENGINES, "issues": ISSUES, "roles": rl, "role_titles": story.ROLE_TITLES,
                                   "categories": story.CATEGORIES + EXTRA_CATEGORIES, "side": sorted(story.SIDE),
                                   "own_voice_lines": story.OWN_VOICE_LINES, "profiles": npc_profiles(),
                                   "workers": {n: w.state for n, w in WORKERS.items()}})
        if path == "/api/names":
            return self.send_json(S.names())
        if path == "/api/cast":
            return self.send_json(S.cast())
        if path.startswith("/img/cast/"):
            base = os.path.realpath(os.path.join(ROOT, "review", "cast"))
            full = os.path.realpath(os.path.join(base, urllib.parse.unquote(path[len("/img/cast/"):])))
            if not full.endswith(".png") or not full.startswith(base + os.sep) or not os.path.isfile(full):
                return self.send_error(404)
            return self.send_file(full, "image/png")
        if path.startswith("/audio/cand/"):   # /audio/cand/<voice>/<candidate>.wav
            name, _, cid = urllib.parse.unquote(path[len("/audio/cand/"):]).rpartition("/")
            try: return self.send_file(S.cand_path(name, cid.removesuffix(".wav")), "audio/wav")
            except (KeyError, ValueError): return self.send_error(404)
        if path.startswith("/audio/ref/"):   # a voice's reference clip
            v = S.voices.get(urllib.parse.unquote(path[len("/audio/ref/"):]))
            if not v or not os.path.isfile(v["ref_path"]): return self.send_error(404)
            return self.send_file(v["ref_path"], "audio/wav")
        if path == "/api/takes":   # scripts: ?label=<prefix> -> those takes (never read takes.json directly)
            lab = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("label", [""])[0]
            with S.lock:
                return self.send_json([S.public(t) for t in S.takes.values() if t["label"].startswith(lab)])
        if path == "/api/events":
            q = EVENTS.add()
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            try:
                while True:
                    try: msg = q.get(timeout=15)
                    except queue.Empty: msg = ": ping\n\n"
                    self.wfile.write(msg.encode("utf-8")); self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                EVENTS.drop(q)
            return
        if path.startswith("/audio/"):
            kind, _, rel = path[len("/audio/"):].partition("/")
            rel = urllib.parse.unquote(rel)
            base = {"en": os.path.join(ROOT, "work", "wav"), "ko": os.path.join(ROOT, "work", "ko"), "take": AUDIO_DIR,
                    "official": official_refs.LIB}.get(kind)
            full = os.path.realpath(os.path.join(base, rel)) if base else ""
            if not base or not full.endswith(".wav") or not full.startswith(os.path.realpath(base) + os.sep) \
                    or not os.path.isfile(full):
                return self.send_error(404)
            return self.send_file(full, "audio/wav")
        rel = "index.html" if path in ("/", "") else urllib.parse.unquote(path.lstrip("/"))
        full = os.path.realpath(os.path.join(WEB, rel))
        if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
            return self.send_error(404)
        ctype = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}.get(os.path.splitext(full)[1], "application/octet-stream")
        return self.send_file(full, ctype)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= MAX_BODY: return self.send_error(413)
        try: d = json.loads(self.rfile.read(n))
        except ValueError: return self.send_error(400)
        S = self.studio
        try:
            if path == "/api/notes":
                S.save_notes(d); return self.send_json({"ok": True})
            if path == "/api/generate":
                ids = S.generate(d["v"], d.get("engine", "indextts"), d["text"], d.get("n", 2), d.get("label", ""),
                                 "claude" if d.get("source") == "claude" else "you", d.get("settings"))
                return self.send_json({"ok": True, "ids": ids})
            if path == "/api/add":
                if self.client_address[0] not in ("127.0.0.1", "::1", self.server.server_address[0]):
                    return self.send_error(403)   # only from this machine: it reads a file path
                tid = S.add(d["v"], d["wav"], d.get("text", ""), d.get("engine", "indextts"), d.get("label", ""),
                            d.get("source", "claude"), d.get("settings"), d.get("scored"))
                return self.send_json({"ok": True, "id": tid})
            if path == "/api/use":
                S.use(d["id"]); return self.send_json({"ok": True})
            if path == "/api/use_many":   # scripts: {"ids": [...]} -> {"done", "errors"}
                return self.send_json(S.use_many(d["ids"]))
            if path == "/api/names/gen":
                return self.send_json({"ok": True, "ids": S.gen_name(d["name"], d.get("say", ""), d.get("n", 2))})
            if path == "/api/cast/try":
                if d["name"] not in S.voices: raise ValueError("unknown voice")
                text = vb.clean_text_cosy(d["text"])
                cid = d.get("cid")
                ref = S.cand_path(d["name"], cid) if cid else None
                key = "cast:" + d["name"] + (":" + cid if cid else "")
                return self.send_json({"ok": True, "ids": S.gen_sample(key, d["name"], text, cid or "CosyVoice check", d.get("n", 2), ref,
                                                                       S.cand_text(d["name"], cid) if cid else None)})
            if path == "/api/cast/use":
                if d["name"] not in S.voices: raise ValueError("unknown voice")
                S.use_candidate(d["name"], d["cid"]); return self.send_json({"ok": True})
            if path == "/api/names/say":
                S.set_say(d["name"], d.get("say", "").strip()); return self.send_json({"ok": True})
            if path == "/api/hide":
                tk = S.takes[d["id"]]; tk["hidden"] = bool(d.get("hidden", True)); S.changed(tk)
                return self.send_json({"ok": True})
        except (KeyError, ValueError, RuntimeError) as e:
            return self.send_json({"ok": False, "error": str(e)}, 400)
        return self.send_error(404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=config.get("review_host"))
    ap.add_argument("--port", type=int, default=8766)
    a = ap.parse_args()
    Handler.studio = Studio()
    srv = http.server.ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    print(f"studio on http://{a.host}:{a.port}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
