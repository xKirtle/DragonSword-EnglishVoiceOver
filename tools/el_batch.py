"""Generate lines with the ElevenLabs API, a few at a time, saving each take as it finishes.

  python -I tools/el_batch.py <jobs.json>... --out work/el_johnny [--takes 1] [--workers 8] [--dry-run]

jobs.json: a JSON list of {"voice": <line key>, "voice_id": <ElevenLabs voice>, "text": <prompt>} (the text is sent
exactly as given, audio tags included). Each take is saved as <out>/<voice>.mp3, or <voice>__t<n>.mp3 when --takes > 1.
Takes already on disk are skipped, so an interrupted run resumes where it stopped.

Before starting it checks the model exists and that the credits left this month cover the run (one credit per
character, full API price), and stops rather than run into overage. A 429 (busy or rate limited) is not charged:
the line waits and is retried. The API key comes from config.local.json ("elevenlabs_api_key") or ELEVENLABS_API_KEY.
"""
import argparse, json, os, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config

API = "https://api.elevenlabs.io/v1"
MODEL = "eleven_v4"


def api_key():
    k = os.environ.get("ELEVENLABS_API_KEY")
    if k:
        return k
    try:
        return config.get("elevenlabs_api_key")
    except SystemExit:
        sys.exit("No ElevenLabs API key: add \"elevenlabs_api_key\" to config.local.json (or set ELEVENLABS_API_KEY).")


def call(key, path, body=None):
    req = urllib.request.Request(API + path, headers={"xi-api-key": key, "Content-Type": "application/json"},
                                 data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--takes", type=int, default=1)
    ap.add_argument("--workers", type=int, default=8, help="generations at once (keep it under your plan's concurrency limit)")
    ap.add_argument("--dry-run", action="store_true", help="only count what would be generated and what it costs")
    a = ap.parse_args()

    jobs = [j for f in a.jobs for j in json.load(open(f, encoding="utf-8"))]
    todo = []
    for j in jobs:
        for t in range(1, a.takes + 1):
            dst = os.path.join(a.out, j["voice"] + (f"__t{t}" if a.takes > 1 else "") + ".mp3")
            if not os.path.exists(dst):
                todo.append((j, dst))
    chars = sum(len(j["text"]) for j, _ in todo)
    print(f"{len(jobs)} lines, {len(todo)} takes to make, {chars} characters (~{chars} credits at full API price)")
    if a.dry_run or not todo:
        return

    key = api_key()
    models = json.loads(call(key, "/models"))
    if MODEL not in {m["model_id"] for m in models}:
        sys.exit(f"{MODEL} is not available to this API key; models: {', '.join(m['model_id'] for m in models)}")
    sub = json.loads(call(key, "/user/subscription"))
    left = sub["character_limit"] - sub["character_count"]
    print(f"credits left this month: {left}")
    if chars > left:
        sys.exit("not enough credits left for this run (it would go into overage); nothing generated")

    lock, done, failed, t0 = threading.Lock(), [0], [], time.time()

    def one(item):
        j, dst = item
        body = {"text": j["text"], "model_id": MODEL}
        for attempt in range(8):
            try:
                audio = call(key, f"/text-to-speech/{j['voice_id']}?output_format=mp3_44100_128", body)
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503) and attempt < 7:   # busy: not charged, wait and retry
                    time.sleep(5 * 2 ** min(attempt, 4)); continue
                with lock:
                    failed.append((j["voice"], f"{e.code} {e.read()[:200]!r}"))
                return
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < 7:
                    time.sleep(10); continue
                with lock:
                    failed.append((j["voice"], repr(e)))
                return
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst + ".part", "wb").write(audio); os.replace(dst + ".part", dst)
        with lock:
            done[0] += 1
            if done[0] % 25 == 0 or done[0] == len(todo):
                print(f"  {done[0]}/{len(todo)} ({(time.time() - t0) / 60:.1f} min)", flush=True)

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(one, todo))
    print(f"done: {done[0]} saved, {len(failed)} failed")
    for v, why in failed:
        print("  FAILED", v, why)


if __name__ == "__main__":
    main()
