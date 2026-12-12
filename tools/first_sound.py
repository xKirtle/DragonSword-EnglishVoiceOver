"""ElevenLabs often says a very short grunt prompt twice ("Hah!" -> "Ha! Ha!"). For each voice-bank take where Whisper
heard the sound repeated, cut the take after its first burst of sound and add the result to the studio as a new take
(label "ElevenLabs v4 (first sound)"); the original take stays. Takes already cut are remembered, so this can be
rerun as more takes arrive. Run with the voice-design python (numpy, soundfile); the studio must be running.

  <voice-design python> -I tools/first_sound.py [--dry-run]
"""
import json, os, re, sys, urllib.request
import numpy as np, soundfile as sf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools")); import config
B = f"http://{config.get('review_host')}:8766"
OUT = os.path.join(ROOT, "work", "el_first_sound"); DONE = os.path.join(OUT, "done.txt")
LABEL = "ElevenLabs v4 (first sound)"
GAP = 0.08     # silences shorter than this stay inside a burst
TAIL = 0.06    # kept after the burst, faded out


def words(s):
    return re.findall(r"[a-z']+", re.sub(r"\[[^\]]*\]", "", (s or "").lower()))


def repeated(t):
    p, h = words(t["text"]), words(t.get("heard"))
    return bool(p) and len(p) <= 3 and len(h) >= 2 * len(p)


def bursts(w, sr):
    """[(start, end)] seconds of sound: 10 ms frames louder than 10% of the peak, gaps under GAP bridged."""
    hop = int(sr * 0.01)
    e = np.sqrt(np.convolve(w ** 2, np.ones(hop) / hop, "valid")[::hop])
    on = e > max(e.max() * 0.1, 1e-4)
    out, i, n, g = [], 0, len(on), int(GAP * 100)
    while i < n:
        if not on[i]: i += 1; continue
        j = i
        while j < n and on[j:j + g].any(): j += 1
        out.append((i / 100, j / 100)); i = j
    return out


def cut(src, dst):
    w, sr = sf.read(src); w = w.mean(1) if w.ndim > 1 else w
    b = bursts(w, sr)
    if len(b) < 2: return False
    end = min(len(w), int((b[0][1] + TAIL) * sr)); fade = int(TAIL * sr)
    x = w[:end].copy(); x[-fade:] *= np.linspace(1, 0, fade)
    sf.write(dst, x, sr, subtype="PCM_16"); return True


def main():
    dry = "--dry-run" in sys.argv
    takes = json.load(urllib.request.urlopen(B + "/api/takes?label=ElevenLabs v4".replace(" ", "%20")))
    done = set(open(DONE).read().split()) if os.path.exists(DONE) else set()
    todo = [t for t in takes if t["label"].startswith("ElevenLabs v4") and "(first sound)" not in t["label"] and "/Quest_Voice/" not in t["v"] and t["v"].startswith("Sound/Voice/")
            and t.get("heard") is not None and repeated(t) and t["id"] not in done]
    print(f"{len(todo)} repeated takes to cut")
    if dry: return
    os.makedirs(OUT, exist_ok=True); n = skip = 0
    for t in todo:
        dst = os.path.join(OUT, t["id"] + ".wav")
        if cut(os.path.join(ROOT, "work", "studio", "audio", t["id"] + ".wav"), dst):
            urllib.request.urlopen(urllib.request.Request(B + "/api/add", headers={"Content-Type": "application/json"}, data=json.dumps(
                {"v": t["v"], "wav": dst, "text": t["text"], "engine": "elevenlabs", "label": LABEL, "source": "claude"}).encode())).read()
            n += 1
        else: skip += 1
        open(DONE, "a").write(t["id"] + "\n")
    print(f"cut {n}; {skip} had a single burst (left as they are)")


if __name__ == "__main__":
    main()
