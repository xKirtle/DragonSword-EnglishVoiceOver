# DragonSword Awakening: English voice-over

An unofficial fan project that gives **DragonSword Awakening** (Steam, Unreal Engine 5.3) a full English
voice-over, generated locally with open speech models. The game ships with Korean voices and English
subtitles; this pipeline voices every subtitled line in English and packs it as a mod pak.

- **8,000+ lines**, about 40 named characters with designed voices, plus a pool of NPC voices with small
  pitch and pace variations, so background characters don't all sound alike
- spoken with [CosyVoice 3](https://github.com/FunAudioLLM/CosyVoice), cloning each character's designed
  reference clip; [IndexTTS](https://github.com/index-tts/index-tts) remains available per voice
- English audio is placed inside the game's own sound assets, so **lip-sync and timing data are kept**
- automatic checks: Whisper listens to every line and flags wrong or garbled words, runaway takes are
  regenerated, and a local studio lets you listen, flag, retake and pick lines in English and Korean

Not affiliated with the game's developer or publisher. This repository contains **no game data**: the
dialogue, Korean audio and game assets are read from your own install at build time.

## Installing the mod

You only need this section to play with a ready-made pak; building it yourself is described below.

1. Download `zz_EnglishVO-WindowsClient_P.pak` from the
   [Releases](https://github.com/xKirtle/DragonSword-EnglishVoiceOver/releases) page.
2. Close the game.
3. Copy the pak into the game's `DS\Content\Paks\` folder. In Steam: right-click DragonSword Awakening →
   **Manage → Browse local files**, then open `DS\Content\Paks`. With the default Steam library that is
   `C:\Program Files (x86)\Steam\steamapps\common\DragonSword  Awakening\DS\Content\Paks` (the folder name
   has two spaces).
4. Start the game. Keep the game's voice language on Korean: the mod replaces the Korean voice clips, so
   English voices play wherever the Korean ones would.

**Uninstall:** delete the pak from `DS\Content\Paks`. **Update:** replace it with the newer one. If Steam
verifies or updates the game files, check the pak is still there.

Lines the mod doesn't cover yet (a few monster voices, for example) stay in Korean.

## What you need

- Windows, an NVIDIA GPU (developed on an RTX 4090, 24 GB; generation needs roughly 6–8 GB per worker)
- the game, installed from Steam
- PowerShell 7 (`pwsh`), Python 3.11+ for the tools
- [CosyVoice 3](https://github.com/FunAudioLLM/CosyVoice) (`Fun-CosyVoice3-0.5B-2512`, speech generation) in its own
  Python 3.10 venv; its number normalisation needs four files of
  [pengzhendong/wetext](https://www.modelscope.cn/models/pengzhendong/wetext) (`en/tn` and `zh/tn`, `tagger.fst` and
  `verbalizer.fst`) in `wetext_dir`
- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) VoiceDesign in a separate venv (designing voices, crowd lines),
  which also runs [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) via 🤗 Transformers for the checks,
  the [wav2vec2-base-960h](https://huggingface.co/facebook/wav2vec2-base-960h) aligner (pause and stress markers) and
  `praat-parselmouth` (reference clean-up, the `[stress]` marker)
- optional: [IndexTTS](https://github.com/index-tts/index-tts) in its own `uv` environment, for voices set to it
- Unreal Engine **5.3** (Epic Games Launcher): `tools/VOEncoder` uses it to encode Bink Audio
- [vgmstream](https://github.com/vgmstream/vgmstream) CLI in `tools/vgmstream/` (decodes the Korean clips)
- an Oodle decompression DLL (`oo2core_9_win64.dll`) to read the game's paks. It is not included; many
  Unreal Engine games ship one in their install folder.

## Setup

1. Copy `config.example.json` to `config.local.json` and fill it in (game folder, tool and model paths). That file
   is ignored by git.
2. **AES key**: the game's paks are encrypted. Get the key from your own copy of the game, for example with
   [AESDumpster](https://github.com/GHFear/AESDumpster) run on the game's `*-Win64-Shipping.exe`, and put it
   in `aes_key` (`0x` + 64 hex digits). The key is not distributed here.
3. Build the line list from your game: `python -I tools/build_lines.py` (writes `voiced_lines.csv`).

## Making the voice-over

```
python -I tools/run_fast.py            # voice everything; resumable after a crash or power cut
python -I tools/run_fast.py --status   # progress
python -I tools/run_fast.py --rescan   # after changing voices, overrides or text rules
python -I tools/run_fast.py --quest C2_MQ012 --generate-only   # one quest folder, for review in the studio
```
Each line goes through **select → extract → decode → generate → encode → graft**, and the result is packed as
`build/zz_EnglishVO-WindowsClient_P.pak`. Copy it to `<game>/DS/Content/Paks/` with the game closed;
delete it to uninstall. Every step skips work that is already up to date, so reruns only redo what changed.

| Step | What it does | Tool |
|---|---|---|
| select | lines with English text and a cast voice; applies the overrides below and the engine's text rules | `vo_batch.py` |
| extract, decode | the original Korean clips (length checks; IndexTTS follows their emotion) | `paktool.ps1`, `binka_to_ueba.py`, vgmstream |
| generate | English speech, two workers per engine sharing the GPU; runaway takes are retried | `cosy_line.py`, `tts_line.py` |
| encode | Bink Audio through a minimal UE 5.3 project | `VOEncoder/encode.ps1` |
| graft | English audio into the game's own SoundWave assets | `graft_voice.py` |
| pack | the mod pak (and the voice table, for lines the Korean game never voiced) | `pakwriter.py` |

**Engines.** Each voice uses the engine its `voice.json` names (`"generation": {"engine": "CosyVoice-3"}` or
`"IndexTTS-2.5"`); `--engine cosyvoice|indextts` uses one for every voice. CosyVoice copies its reference clip
closely (pitch, recording quality, "s" sounds), so the reference is what to fix when a voice sounds off. Its text
rules (`clean_text_cosy` in `tools/vo_batch.py`) drop dashes and stutters, write all-caps words in normal case,
turn written laughter into `[laughter]` (four takes; the extras go to the studio to pick from) and respell names
from `voices/pronounce_cosy.csv`.

**Your picks.** A take you choose is pinned and kept until its line's text changes. Generation is random, so
picks cannot be remade by rerunning; back them up:
```
python -I tools/vo_batch.py export-picks picked_takes.zip
python -I tools/vo_batch.py import-picks picked_takes.zip
```

## Reviewing: the studio

```
python -I tools/studio.py              # http://127.0.0.1:8766/  (--host 0.0.0.0 to use it from another PC)
```
- **Lines**: every line with its English and Korean audio, automatic hints (length far off the Korean, words
  Whisper heard differently) and your flags, notes and "revisit later" marks. For the selected line you can make
  new takes (text, engine, delivery instruction or emotion, how many); each is transcribed by Whisper and shown
  next to the others. **Use** puts a take in place and pins it (`work/wav`, the old take kept in
  `work/prev_takes`, the wording in `voices/spoken_text.csv`); nothing is packed until `run_fast.py --rescan`.
- **Names**: one voice says every name in `voices/names_check.txt`; mark the wrong ones, try respellings and
  save the one that works to `voices/pronounce_cosy.csv`.
- **Casting**: each character's portrait, description and reference clip, with versions of the clip to compare
  (`tools/clean_reference.py`: de-essed, lower pitch). **Try all versions** makes CosyVoice takes of each;
  **Use this** makes one the reference. The NPC pool is listed too.
- **Queue**: takes being generated or scored, and failures.

The engines run as workers that keep their model loaded (2–4 s a take) and stop after 20 idle minutes.
Text tricks for a take: `[pause 0.4]` (silence there), `[natural 0.25]` (keep only takes that pause there by
themselves), `*word*` (keep only takes that stress the word), `[laughter]`, `first | second` (IndexTTS: said
apart, then joined). Scripts add takes with `tools/studio_cli.py` (`gen spec.json`, `add <line> <wav>`,
`wait <label>`).

From the command line:
```
<voice-design venv>\Scripts\python.exe -I tools/asr_check.py   # Whisper check of every new line
python -I tools/fix_lines.py           # regenerate the lines you flagged: best of 4 takes, picked by Whisper
```

## The cast and the overrides

| File | What it holds |
|---|---|
| `voices/<name>/reference.wav`, `voice.json` | each character's voice (synthetic, designed with Qwen3-TTS VoiceDesign), its transcript and engine |
| `voices/cast.json` | all characters and their voice descriptions |
| `voices/npc_pool.json`, `voices/pool/` | which NPCs share a pool voice; `npc_voices.py` derives per-NPC variants |
| `voices/line_speakers.csv` | lines whose subtitle names the wrong speaker ("???") |
| `voices/spoken_text.csv` | wording, emotion or delivery an engine says better than the subtitle (the subtitle is unchanged); a row is for one engine |
| `voices/pronounce_cosy.csv` | respellings CosyVoice pronounces right ("Aria" → "Ahria") |
| `voices/line_text.csv` | text for clips whose subtitle is empty in the game |
| `voices/extra_lines.csv` | lines the Korean game never voiced (new assets, added to the voice table) |
| `voices/crowd_lines.json` | crowd lines, mixed from several designed voices (`crowd_lines.py`) |

## Third-party software

This repository only calls these projects; it does not include them or their models. Please follow their
licences, in particular for the model weights:
[CosyVoice](https://github.com/FunAudioLLM/CosyVoice),
[IndexTTS](https://github.com/index-tts/index-tts),
[wav2vec2](https://huggingface.co/facebook/wav2vec2-base-960h),
[Parselmouth / Praat](https://github.com/YannickJadoul/Parselmouth) (GPL-3.0),
[Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS),
[Whisper](https://github.com/openai/whisper),
[vgmstream](https://github.com/vgmstream/vgmstream),
Unreal Engine (Epic Games EULA), Oodle (RAD Game Tools / Epic Games).

`studio/web/vendor/preact-htm.js` is the standalone build of [htm](https://github.com/developit/htm)
(Apache-2.0) with [Preact](https://github.com/preactjs/preact) (MIT), included unchanged.

DragonSword Awakening and its content belong to their respective owners.
