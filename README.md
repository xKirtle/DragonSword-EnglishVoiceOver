# DragonSword Awakening: English voice-over

An unofficial fan project that gives **DragonSword Awakening** (Steam, Unreal Engine 5.3) a full English
voice-over, generated locally with open speech models. The game ships with Korean voices and English
subtitles; this pipeline voices every subtitled line in English and packs it as a mod pak.

- **8,000+ lines**, about 40 named characters with designed voices, plus a pool of NPC voices with small
  pitch and pace variations, so background characters don't all sound alike
- each English line follows the **emotion of the original Korean line** (the Korean clip guides the model)
- English audio is placed inside the game's own sound assets, so **lip-sync and timing data are kept**
- automatic checks: Whisper listens to every line and flags wrong or garbled words, runaway takes are
  regenerated, and a browser page lets you listen to and flag any line in English and Korean

Not affiliated with the game's developer or publisher. This repository contains **no game data**: the
dialogue, Korean audio and game assets are read from your own install at build time.

## What you need

- Windows, an NVIDIA GPU (developed on an RTX 4090, 24 GB; generation needs roughly 6–8 GB per worker)
- the game, installed from Steam
- PowerShell 7 (`pwsh`), Python 3.11+ for the tools
- [IndexTTS](https://github.com/index-tts/index-tts) (speech generation) in its own `uv` environment
- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) VoiceDesign in a separate venv (designing voices, crowd lines),
  which also runs [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) via 🤗 Transformers for the checks
- Unreal Engine **5.3** (Epic Games Launcher): `tools/VOEncoder` uses it to encode Bink Audio
- [vgmstream](https://github.com/vgmstream/vgmstream) CLI in `tools/vgmstream/` (decodes the Korean clips)
- an Oodle decompression DLL (`oo2core_9_win64.dll`) to read the game's paks. It is not included; many
  Unreal Engine games ship one in their install folder.

## Setup

1. Copy `config.example.json` to `config.local.json` and fill it in. That file is ignored by git.
2. **AES key**: the game's paks are encrypted. Get the key from your own copy of the game, for example with
   [AESDumpster](https://github.com/GHFear/AESDumpster) run on the game's `*-Win64-Shipping.exe`, and put it
   in `aes_key` (`0x` + 64 hex digits). The key is not distributed here.
3. Build the line list from your game: `python -I tools/build_lines.py` (writes `voiced_lines.csv`).

## Making the voice-over

```
python -I tools/run_fast.py            # voice everything; resumable after a crash or power cut
python -I tools/run_fast.py --status   # progress
python -I tools/run_fast.py --rescan   # after changing voices, overrides or text rules
```
Each line goes through **select → extract → decode → generate → encode → graft**, and the result is packed as
`build/zz_EnglishVO-WindowsClient_P.pak`. Copy it to `<game>/DS/Content/Paks/` with the game closed;
delete it to uninstall. Every step skips work that is already up to date, so reruns only redo what changed.

| Step | What it does | Tool |
|---|---|---|
| select | lines with English text and a cast voice; applies the overrides below | `vo_batch.py` |
| extract, decode | the original Korean clips, as emotion references | `paktool.ps1`, `binka_to_ueba.py`, vgmstream |
| generate | English speech, two workers sharing the GPU; runaway takes are retried | `tts_line.py` |
| encode | Bink Audio through a minimal UE 5.3 project | `VOEncoder/encode.ps1` |
| graft | English audio into the game's own SoundWave assets | `graft_voice.py` |
| pack | the mod pak (and the voice table, for lines the Korean game never voiced) | `pakwriter.py` |

## Reviewing

```
python -I tools/build_line_review.py   # line data for the browser
python tools/review_server.py          # http://127.0.0.1:8765/lines/  (--host 0.0.0.0 to use it from another PC)
<voice-design venv>\Scripts\python.exe -I tools/asr_check.py   # Whisper check of every new take
python -I tools/fix_lines.py           # regenerate the lines you flagged: best of 4 takes, picked by Whisper
```
The line browser plays every line in English and Korean, lets you play a scene through, shows automatic
hints (length far off the Korean, words Whisper heard differently) and saves your flags and notes.

## The cast and the overrides

| File | What it holds |
|---|---|
| `voices/<name>/reference.wav`, `voice.json` | each character's voice (synthetic, designed with Qwen3-TTS VoiceDesign) |
| `voices/cast.json` | all characters and their voice descriptions |
| `voices/npc_pool.json`, `voices/pool/` | which NPCs share a pool voice; `npc_voices.py` derives per-NPC variants |
| `voices/line_speakers.csv` | lines whose subtitle names the wrong speaker ("???") |
| `voices/spoken_text.csv` | wording or emotion the model says better than the subtitle (the subtitle is unchanged) |
| `voices/line_text.csv` | text for clips whose subtitle is empty in the game |
| `voices/extra_lines.csv` | lines the Korean game never voiced (new assets, added to the voice table) |
| `voices/crowd_lines.json` | crowd lines, mixed from several designed voices (`crowd_lines.py`) |

## Third-party software

This repository only calls these projects; it does not include them or their models. Please follow their
licences, in particular for the model weights:
[IndexTTS](https://github.com/index-tts/index-tts),
[Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS),
[Whisper](https://github.com/openai/whisper),
[vgmstream](https://github.com/vgmstream/vgmstream),
Unreal Engine (Epic Games EULA), Oodle (RAD Game Tools / Epic Games).

DragonSword Awakening and its content belong to their respective owners.
