"""Voice the whole game faster than run_all.py: the model loads once, several generators share the GPU,
and finished folders are encoded and grafted while the GPU keeps generating.

  python run_fast.py               start, or resume after a crash, power cut or reboot (same command)
  python run_fast.py --workers 1   one generator (if two run out of GPU memory)
  python run_fast.py --status      how far it got (same as run_all.py --status)

Same bookkeeping as run_all.py: tts_line marks each line done as its WAV is written, and a folder goes
into work/run_all_done.txt once it is encoded and grafted, so either runner can resume the other's work.
  1. prep (CPU): extract and decode the Korean clips, work out which lines need generating
  2. N tts_line workers, each with its share of the jobs (folders in order, dealt out round-robin)
  3. meanwhile, a loop encodes + grafts every folder whose lines are all generated, a batch at a time
  4. pack once at the end   (--generate-only: just step 2, for reviewing in the line browser)
Progress goes to work/run_all.log; each worker's own output to work/run_fast_<engine>_w<N>.log.
Each voice uses its voice.json engine (IndexTTS or CosyVoice 3), or every voice --engine's.
"""
import argparse, collections, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import vo_batch as vb
from run_all import DONE, FLAGS, log, folders


class A:
    quest = None; speaker = None; wordless_only = False; banks = True   # banks: in-use voice-bank takes too


def ready(l):
    """The line's WAV is generated for its current hash."""
    side = vb.p(vb.WORK, "wav", l["voice"] + ".json")
    if not os.path.exists(side) or not os.path.exists(vb.p(vb.WORK, "wav", l["voice"] + ".wav")):
        return False
    try:
        return json.load(open(side)).get("hash") == l["hash"]
    except ValueError:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--quality", type=int, default=80)
    ap.add_argument("--rescan", action="store_true", help="recheck folders marked done (after text or voice changes)")
    ap.add_argument("--engine", choices=["cosyvoice", "indextts"], help="voice every line with this engine (default: each voice.json's)")
    ap.add_argument("--quest", help="only this quest folder, e.g. C2_MQ012 (a test run)")
    ap.add_argument("--generate-only", action="store_true",
                    help="regenerate changed lines for review, no encoding or packing (a later --rescan does that)")
    a = ap.parse_args()
    vb.ENGINE = a.engine; A.quest = a.quest
    if a.status:
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "run_all.py"), "--status"])
    import ctypes; ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # no idle sleep while running
    t0 = time.time()
    done = set(open(DONE, encoding="utf-8").read().split()) if os.path.exists(DONE) else set()
    voices = vb.load_voices()
    lines, _, _ = vb.select(A, voices)
    if not a.rescan:
        lines = [l for l in lines if l["voice"].split("/")[-2] not in done]
    if not lines:
        log("run_fast: nothing left to voice")
    else:
        log(f"run_fast: {len(lines)} lines in {len({l['voice'].split('/')[-2] for l in lines})} folders; "
            f"{a.workers} generators")
        vb.extract(lines)
        lines = [l for l in lines if l["voice"] not in vb.MISSING]
        vb.decode(lines)
        jobs = vb.plan(lines, voices, False)
        if a.rescan:   # keep only folders with something to generate or re-encode
            gain = vb.level_gains(lines)   # the cook key includes each line's leveling gain (vb.encode)
            def stale(l):
                side = vb.p(vb.WORK, "cooked", l["voice"] + ".json")
                return not os.path.exists(side) or \
                    json.load(open(side))["key"] != vb.sha(l["hash"], a.quality, gain.get(l["voice"], 0.0), vb.LEVEL_VERSION)
            busy = {j["voice"].split("/")[-2] for j in jobs} | {l["voice"].split("/")[-2] for l in lines if stale(l)}
            lines = [l for l in lines if l["voice"].split("/")[-2] in busy]
            log(f"  rescan: {len(busy)} folders need work: {' '.join(sorted(busy))}")
        log(f"  prep done in {(time.time() - t0) / 60:.1f} min: {len(jobs)} lines to generate")
        bydir = collections.defaultdict(list)
        for l in lines:
            bydir[l["voice"].split("/")[-2]].append(l)

        # 2. generators: deal the jobs out round-robin so every worker moves through the folders in order
        jobs.sort(key=lambda j: j["voice"])
        procs = vb.start_workers(jobs, vb.p(vb.WORK, "wav"), a.workers, "run_fast")

        # 3. encode + graft folders as they become complete
        pending, failed, n_done = ({} if a.generate_only else dict(sorted(bydir.items()))), [], 0
        while pending:
            running = any(pr.poll() is None for pr in procs)
            batch = {f: ls for f, ls in pending.items() if all(ready(l) for l in ls)}
            if not batch:
                if not running:
                    failed = sorted(pending); break
                time.sleep(10); continue
            flat = [l for ls in batch.values() for l in ls]
            try:
                vb.encode(flat, a.quality); vb.graft(flat)
            except (SystemExit, subprocess.CalledProcessError) as e:
                log(f"  encode/graft FAILED for {' '.join(batch)}: {e}")
                failed += list(batch)
                for f in batch: pending.pop(f)
                continue
            with open(DONE, "a", encoding="utf-8") as d:
                d.writelines(f + "\n" for f in batch)
            for f in batch: pending.pop(f)
            n_done += len(flat); el = time.time() - t0
            log(f"  {len(batch)} folders done ({' '.join(batch)}); {n_done} of {len(lines)} lines, "
                f"{el / 60:.0f} min; {len(pending)} folders left")
        for pr in procs:
            pr.wait()
        fl = vb.p(vb.WORK, "wav", "_flagged.txt")
        if os.path.exists(fl):
            with open(FLAGS, "a", encoding="utf-8") as out: out.write(open(fl, encoding="utf-8").read())
            os.remove(fl)
        if failed:
            log(f"FAILED folders (rerun run_fast.py to retry; worker logs in work/run_fast_*_w*.log): {' '.join(failed)}")
    if a.generate_only:
        log(f"run_fast: generated only, not packed ({(time.time() - t0) / 60:.0f} min); run --rescan before installing")
        return
    log("packing the mod")
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "vo_batch.py"), "pack"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    log(r.stdout.strip().splitlines()[-1] if r.stdout.strip() else f"pack exit {r.returncode}")
    log(f"run_fast finished in {(time.time() - t0) / 60:.0f} min")


if __name__ == "__main__":
    main()
