"""Voice the whole game, one folder at a time, so it can be stopped and resumed at any point.

  python run_all.py            start, or resume after a crash, power cut or reboot (same command)
  python run_all.py --status   how far it got

Each folder runs through vo_batch (generate, encode, graft) and is then listed in work/run_all_done.txt.
A rerun skips listed folders, and inside a folder vo_batch skips every line already generated (tts_line
marks each line done as soon as its WAV is written), so an interruption costs at most the line in progress
and the folder's encode. A folder that fails is retried once, then skipped and reported at the end.
The pak is built once, after the last folder. Progress goes to work/run_all.log. While it runs, Windows
is asked not to idle-sleep (no setting is changed; the request ends with the process).
"""
import argparse, collections, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools")); sys.argv = sys.argv[:1] + [x for x in sys.argv[1:]]
import vo_batch as vb

LOG = os.path.join(ROOT, "work", "run_all.log")
DONE = os.path.join(ROOT, "work", "run_all_done.txt")
FLAGS = os.path.join(ROOT, "work", "run_all_flagged.txt")


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")


def folders():
    class A: quest = None; speaker = None; wordless_only = False
    lines, _, _ = vb.select(A, vb.load_voices())
    return collections.Counter(l["voice"].split("/")[-2] for l in lines)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--status", action="store_true"); a = ap.parse_args()
    todo = folders()
    done = set(open(DONE, encoding="utf-8").read().split()) if os.path.exists(DONE) else set()
    left = {f: n for f, n in todo.items() if f not in done}
    total, rest = sum(todo.values()), sum(left.values())
    if a.status:
        return print(f"{len(todo) - len(left)} of {len(todo)} folders done; {total - rest} of {total} lines; {rest} to go")
    log(f"start: {len(left)} of {len(todo)} folders to go ({rest} of {total} lines)")
    # Ask Windows not to idle-sleep while this runs (ES_CONTINUOUS | ES_SYSTEM_REQUIRED); it ends with the process.
    import ctypes; ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    t0, voiced, failed = time.time(), 0, []
    for i, (f, n) in enumerate(sorted(left.items()), 1):
        for attempt in (1, 2):
            log(f"[{i}/{len(left)}] {f}: {n} lines" + (" (retry)" if attempt == 2 else ""))
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "vo_batch.py"), "run", "--quest", f, "--no-pack"],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
            with open(LOG, "a", encoding="utf-8") as lf:
                lf.writelines("      " + l + "\n" for l in r.stdout.splitlines()
                              if l.startswith(("select", "generate", "encode", "graft", "done", "Traceback", "encoder", "FLAG"))
                              or "Error" in l)
            fl = vb.p(vb.WORK, "wav", "_flagged.txt")
            if os.path.exists(fl):
                with open(FLAGS, "a", encoding="utf-8") as out: out.write(open(fl, encoding="utf-8").read())
                os.remove(fl)
            if r.returncode == 0: break
            log(f"  {f} FAILED (exit {r.returncode}); last output:\n" + "\n".join(r.stdout.splitlines()[-8:]))
        else:
            failed.append(f); continue
        with open(DONE, "a", encoding="utf-8") as d: d.write(f + "\n")
        voiced += n; el = time.time() - t0
        log(f"  {f} done. {voiced} of {rest} lines this session, {el / 3600:.1f} h; "
            f"about {(rest - voiced) * el / voiced / 3600:.1f} h left")
    if failed:
        log(f"FAILED folders (rerun run_all.py to retry): {' '.join(failed)}")
    log("packing the mod")
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "vo_batch.py"), "pack"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    log(r.stdout.strip().splitlines()[-1] if r.stdout.strip() else f"pack exit {r.returncode}")
    log(f"finished in {(time.time() - t0) / 3600:.1f} h" + (f"; {len(failed)} folders failed" if failed else ""))


if __name__ == "__main__":
    main()
