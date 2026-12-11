"""Insert real pauses into finished takes, where the spoken text marks them: "You... [pause 0.6] Don't tell me..."

The model often runs sentences together (ignores "...", "—", "!"), and generating the pieces apart makes
short pieces sound odd. So the line is generated in one go (markers removed), then a forced aligner
(wav2vec2, aligner_model in config.local.json) finds where each letter of the known text sits in the audio,
to the hundredth of a second, and silence is inserted between the last sound of the word before the marker
and the first sound of the next, so the gap there becomes the marked length ([pause] alone = 0.4 s); a longer gap is shortened to it.
"[stress 3]" after a word emphasizes it directly (stress_word: pitch, length, loudness), on whatever take.
"[emph]" after a word inserts nothing either: the take is kept only if that word came out stressed, drawn out
(1.3x the line's time per letter, or [emph 1.5]) or 2 dB louder, which is how the model stresses when it does.
"[natural 0.25]" inserts nothing: the take is kept only if the model itself paused at least that long there
(a forced pause inside a phrase sounds wrong: the intonation runs on), so generate plenty of takes.
(Whisper's word timestamps were tried first: too coarse, they cut inside words.)

  <voicedesign_dir>\\.venv\\Scripts\\python.exe -I tools/insert_pauses.py items.json [bad.json]
items.json: [[wav, marked text], ...]; each wav is rewritten in place. Prints one line per marker.
A take where the words around a marker do not align (the model skipped or garbled them) is left
unchanged and listed in bad.json, so the caller can drop it.
"""
import json, os, re, sys

import librosa
import numpy as np
import soundfile as sf
import torch
import torchaudio.functional as F
from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402

MARK = re.compile(r"\[(pause|natural|emph|stress)(?:\s+([\d.]+))?\]")
DEFAULT = 0.4
STRESS = 3.0          # [stress N]: raise the word before it N semitones, lengthen it 6%/semitone, +N dB
EMPH = 1.3            # [emph]: the word before it must be this much longer per letter than the others (or +2 dB)
FRAME = 0.02          # wav2vec2: one frame per 20 ms
MIN_SCORE = 0.25      # mean letter probability of the two words around a cut below this: they did not align


def words_of(text):
    """The aligner's words: letters and apostrophes, upper case (its vocabulary)."""
    return [w for w in (re.sub(r"[^A-Z']", "", x.upper().replace("’", "'")) for x in re.sub(r"[—–]", " ", text).split()) if w]


def strip(text):
    """The text without markers: what the TTS should say."""
    return re.sub(r"\s+", " ", MARK.sub(" ", text)).strip()


def markers(text):
    """[(number of words before the marker, pause seconds, "pause" or "natural"), ...]"""
    out, n = [], 0
    for part in re.split(r"(\[(?:pause|natural|emph|stress)(?:\s+[\d.]+)?\])", text):
        m = MARK.fullmatch(part)
        if m:
            out.append((n, float(m.group(2) or {"emph": EMPH, "stress": STRESS}.get(m.group(1), DEFAULT)), m.group(1)))
        else:
            n += len(words_of(part))
    return out


class Aligner:
    def __init__(self):
        path = config.get("aligner_model")
        self.proc = Wav2Vec2Processor.from_pretrained(path)
        self.model = Wav2Vec2ForCTC.from_pretrained(path).cuda().eval()
        self.vocab = self.proc.tokenizer.get_vocab()

    def word_spans(self, mono16, words):
        """[(start s, end s, mean letter probability) or None, ...] per word, by CTC forced alignment."""
        inp = self.proc(mono16, sampling_rate=16000, return_tensors="pt").input_values.cuda()
        with torch.inference_mode():
            em = torch.log_softmax(self.model(inp).logits.float(), dim=-1)
        tokens = []
        for i, w in enumerate(words):
            if i: tokens.append(self.vocab["|"])
            tokens += [self.vocab[c] for c in w]
        ali, scores = F.forced_align(em, torch.tensor([tokens], dtype=torch.int32, device=em.device), blank=0)
        ali, scores = ali[0].tolist(), scores[0].exp().tolist()
        frames_of, prev, ti = {}, 0, -1   # token index -> its frames (a repeated letter is a new token after a blank)
        for f, tok in enumerate(ali):
            if tok == 0:
                prev = 0; continue
            if tok != prev:
                ti += 1
            prev = tok
            frames_of.setdefault(ti, []).append(f)
        spans, k = [], 0
        for i, word in enumerate(words):
            if i: k += 1                         # the "|" between words
            fr = [f for j in range(k, k + len(word)) for f in frames_of.get(j, [])]
            k += len(word)
            spans.append((fr[0] * FRAME, (fr[-1] + 1) * FRAME, float(np.mean([scores[f] for f in fr]))) if fr else None)
        return spans


def cut_point(mono, sr, end, start):
    """The quietest 10 ms between the end of one word and the start of the next, and the silence already there."""
    hop = int(sr * 0.01)
    e = np.sqrt((mono[:len(mono) // hop * hop].reshape(-1, hop) ** 2).mean(axis=1))
    quiet = e < 0.03 * e.max()
    a = min(int(end * 100), len(e) - 1)
    b = min(max(a + 1, int(start * 100)), len(e))
    f = a + int(np.argmin(e[a:b]))
    l = f
    while l > 0 and quiet[l - 1]: l -= 1
    r = f
    while r < len(quiet) and quiet[r]: r += 1
    return f * hop, (r - l) * 0.01, l * hop, r * hop


def stress(mono, sr, words, spans, k):
    """(time per letter of word k / median of the other words, loudness of word k - median of the others in dB)"""
    if not 0 <= k < len(words) or spans[k] is None:
        return None
    def db(s):
        seg = mono[int(s[0] * sr):int(s[1] * sr)]
        return 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9) if len(seg) else -99.0
    per = lambda i: (spans[i][1] - spans[i][0]) / len(words[i])
    others = [i for i in range(len(words)) if i != k and spans[i]]
    if not others:
        return None
    return per(k) / np.median([per(i) for i in others]), db(spans[k]) - np.median([db(spans[i]) for i in others])


def stress_word(wav, sr, t0, t1, semis):
    """Emphasize the word at t0..t1 s: pitch up `semis` semitones, 6% longer per semitone, `semis` dB louder,
    each easing in and out over 40 ms. Praat's PSOLA resynthesis, so the voice itself is kept."""
    import parselmouth
    from parselmouth.praat import call
    mono = wav if wav.ndim == 1 else wav.mean(axis=1)
    snd = parselmouth.Sound(mono.astype(np.float64), sampling_frequency=sr)
    dur, r = snd.get_total_duration(), 0.04
    man = call(snd, "To Manipulation", 0.01, 75, 600)
    pt = call(man, "Extract pitch tier")
    f = 2 ** (semis / 12)
    call(pt, "Formula", f"if x >= {t0} and x <= {t1} then self * {f} else if x > {t0 - r} and x < {t0} then "
                        f"self * (1 + ({f} - 1) * (x - {t0 - r}) / {r}) else if x > {t1} and x < {t1 + r} then "
                        f"self * (1 + ({f} - 1) * ({t1 + r} - x) / {r}) else self fi fi fi")
    call([pt, man], "Replace pitch tier")
    stretch = 1 + 0.06 * semis
    dt = call("Create DurationTier", "stress", 0, dur)
    for t, v in ((max(0, t0 - r), 1), (t0, stretch), (t1, stretch), (min(dur, t1 + r), 1)):
        call(dt, "Add point", t, v)
    call([dt, man], "Replace duration tier")
    out = call(man, "Get resynthesis (overlap-add)").values[0].astype(np.float32)
    # louder over the (now longer) word
    n1 = (t1 - t0) * stretch
    t = np.arange(len(out)) / sr
    g = np.clip(np.minimum((t - (t0 - r)) / r, ((t0 + n1 + r) - t) / r), 0, 1)
    out = out * (1 + (10 ** (semis / 20) - 1) * g)
    return out if wav.ndim == 1 else np.repeat(out[:, None], wav.shape[1], axis=1)


def main():
    items = json.load(open(sys.argv[1], encoding="utf-8"))
    al = Aligner()
    bad = [path for path, text in items if not process(al, path, text)]
    if len(sys.argv) > 2:
        json.dump(bad, open(sys.argv[2], "w", encoding="utf-8"))


def process(al, path, text):
    """Apply the markers in text to the take at path (rewritten in place). False: the take fails a marker's check
    (no clean spot, no natural pause, word not stressed) and should be dropped."""
    wav, sr = sf.read(path, dtype="float32")
    mono = wav if wav.ndim == 1 else wav.mean(axis=1)
    words = words_of(strip(text))
    spans = al.word_spans(librosa.resample(mono, orig_sr=sr, target_sr=16000), words)
    name, pts, ok = os.path.basename(path), [], True
    for k, want, kind in markers(text):
        if kind == "stress":
            if not 0 < k <= len(words) or spans[k - 1] is None:
                ok = False; print(f"{name}: stress word {k}: not found"); continue
            pts.append((int(spans[k - 1][0] * sr), "stress", spans[k - 1][0], spans[k - 1][1], want))
            print(f"{name}: '{words[k - 1]}' stressed {want:+.1f} semitones", flush=True)
            continue
        if kind == "emph":   # keep the take only if the word before the mark came out stressed (drawn out or louder)
            r = stress(mono, sr, words, spans, k - 1)
            good = r is not None and (r[0] >= want or r[1] >= 2.0)
            ok = ok and good
            print(f"{name}: '{words[k - 1]}': " + ("not found" if r is None else
                  f"x{r[0]:.2f} per letter, {r[1]:+.1f} dB: " + ("stressed" if good else "flat, dropped")))
            continue
        if not 0 < k < len(words) or spans[k - 1] is None or spans[k] is None:
            ok = False; print(f"{name}: after word {k}: not found"); continue
        (_, end, s1), (start, _, s2) = spans[k - 1], spans[k]
        if min(s1, s2) < MIN_SCORE:
            ok = False; print(f"{name}: after '{words[k - 1]}': words did not align (score {min(s1, s2):.2f})"); continue
        at, had, ql, qr = cut_point(mono, sr, end, start)
        if kind == "natural":   # keep the take only if the model paused there by itself; insert nothing
            if had < want:
                ok = False
            print(f"{name}: after '{words[k - 1]}': natural pause {had:.2f}s " + ("ok" if had >= want else f"< {want}: dropped"))
            continue
        pts.append((at, "pause", had, want, (ql, qr)))
        print(f"{name}: after '{words[k - 1]}' at {at / sr:.2f}s: had {had:.2f}s, now {want:.2f}s", flush=True)
    if not ok:
        return False
    for at, op, a1, a2, a3 in sorted(pts, key=lambda p: p[0], reverse=True):   # from the end: earlier positions stay valid
        if op == "stress":
            wav = stress_word(wav, sr, a1, a2, a3); continue
        had, want, (ql, qr) = a1, a2, a3
        if had > want + 0.02:   # too long: take silence out of the middle of the quiet stretch
            cut = int((had - want) * sr); mid = (ql + qr) // 2
            wav = np.concatenate([wav[:mid - cut // 2], wav[mid - cut // 2 + cut:]])
            continue
        add = int(max(0.0, want - had) * sr)
        if add:
            fl = int(sr * 0.006)   # short fades so a cut inside a sound does not click
            ramp = np.linspace(1.0, 0.0, fl, dtype=wav.dtype).reshape((-1,) + (1,) * (wav.ndim - 1))
            wav = wav.copy(); seg = wav[max(0, at - fl):at]; seg *= ramp[-len(seg):]
            seg = wav[at:at + fl]; seg *= ramp[::-1][:len(seg)]
            wav = np.concatenate([wav[:at], np.zeros((add,) + wav.shape[1:], dtype=wav.dtype), wav[at:]])
    sf.write(path, wav, sr)
    return True


if __name__ == "__main__":
    main()
