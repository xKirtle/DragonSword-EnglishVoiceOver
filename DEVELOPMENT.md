# Building the voice-over yourself

This is the developer side of the project: what to install, how the pipeline runs, and where everything lives. For
what the mod is and how to install it, see the [README](README.md). Plans and open questions are in [PLAN.md](PLAN.md).

The repository holds **no game data**. The dialogue, the Korean audio and the game's assets are read from your own
install at build time, and the pak AES key stays in your untracked `config.local.json`.

## What you need

- Windows, an NVIDIA GPU (developed on 24 GB; generation needs roughly 6–8 GB per worker)
- the game, installed from Steam
- PowerShell 7 (`pwsh`), Python 3.11+ for the tools
- [CosyVoice 3](https://github.com/FunAudioLLM/CosyVoice) (`Fun-CosyVoice3-0.5B-2512`, speech generation) in its own
  Python 3.10 venv. Its number normalisation needs four files of
  [pengzhendong/wetext](https://www.modelscope.cn/models/pengzhendong/wetext) (`en/tn` and `zh/tn`, `tagger.fst` and
  `verbalizer.fst`) in `wetext_dir`.
- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) VoiceDesign in a separate venv (designing voices, crowd lines). The
  same venv runs [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) through 🤗 Transformers
  for the checks, the [wav2vec2-base-960h](https://huggingface.co/facebook/wav2vec2-base-960h) aligner (pause and
  stress markers) and `praat-parselmouth` (reference clean-up, the `[stress]` marker).
- Unreal Engine **5.3** (Epic Games Launcher): `tools/VOEncoder` uses it to encode Bink Audio
- [vgmstream](https://github.com/vgmstream/vgmstream) CLI in `tools/vgmstream/` (decodes the Korean clips)
- an Oodle decompression DLL (`oo2core_9_win64.dll`) to read the game's paks. It is not included; many Unreal Engine
  games ship one in their install folder.
- optional: [IndexTTS](https://github.com/index-tts/index-tts) in its own `uv` environment, for voices set to it
- optional: an [ElevenLabs](https://elevenlabs.io) API key, for `tools/el_batch.py` (designing references, or voicing
  lines through the API)
- optional: [UE4SS](https://github.com/UE4SS-RE/RE-UE4SS), for the voice mod in `tools/ue4ss/` (see below)

## Setup

1. Copy `config.example.json` to `config.local.json` and fill it in (game folder, tool and model paths). That file is
   ignored by git.
2. **AES key:** the game's paks are encrypted. Get the key from your own copy of the game, for example with
   [AESDumpster](https://github.com/GHFear/AESDumpster) run on the game's `*-Win64-Shipping.exe`, and put it in
   `aes_key` (`0x` + 64 hex digits). The key is not distributed here.
3. Build the line list from your game: `python -I tools/build_lines.py` (writes `voiced_lines.csv`, which stays local).

## Making the voice-over

```
python -I tools/run_fast.py            # voice everything; resumable after a crash or power cut
python -I tools/run_fast.py --status   # progress
python -I tools/run_fast.py --rescan   # after changing voices, picks, overrides or text rules
python -I tools/run_fast.py --quest C2_MQ012 --generate-only   # one quest folder, for review in the studio
python -I tools/vo_batch.py pack       # repack only (incremental: unchanged files are copied from the last pak)
```

Each line goes through **select → extract → decode → generate → level → encode → graft**, and the result is packed as
`build/zz_EnglishVO-WindowsClient_P.pak`. Every step skips work that is already up to date, so reruns only redo what
changed.

| Step | What it does | Tool |
|---|---|---|
| select | lines with English text and a cast voice; applies the overrides below and the engine's text rules | `vo_batch.py` |
| extract, decode | the original Korean clips (length checks; IndexTTS follows their emotion) | `paktool.ps1`, `binka_to_ueba.py`, vgmstream |
| generate | English speech, two workers per engine sharing the GPU; runaway takes are retried | `cosy_line.py`, `tts_line.py` |
| level | one gain per voice to −13 dB speech RMS, a look-ahead limiter at −1 dBFS (about the Korean loudness) | `level.py` |
| encode | Bink Audio through a minimal UE 5.3 project | `VOEncoder/encode.ps1` |
| graft | English audio into the game's own SoundWave assets, including streamed (multi-chunk) clips and the localized copies under `L10N/<culture>/` | `graft_voice.py` |
| lip-sync | the line's mouth-shape keys retimed to the English length (the game stops a line when its keys end) | `lipsync.py` |
| pack | the mod pak, the filled voice-table rows, and the voice mod's lookup table | `pakwriter.py` |

**Engines.** Each voice uses the engine its `voice.json` names (`"generation": {"engine": "CosyVoice-3"}` or
`"IndexTTS-2.5"`); `--engine cosyvoice|indextts` uses one for every voice. CosyVoice copies its reference clip closely
(pitch, recording quality, "s" sounds), so the reference is what to fix when a voice sounds off. Its text rules
(`clean_text_cosy` in `tools/vo_batch.py`) drop dashes and stutters, write all-caps words in normal case, turn written
laughter into `[laughter]` and respell names from `voices/pronounce_cosy.csv`. Takes made elsewhere (for example with
`tools/el_batch.py`) go into the studio and are used like any other take.

**Your picks.** A take you choose is pinned and kept until its line's words change (delivery tags and punctuation
don't count). Generation is random, so picks cannot be remade by rerunning; back them up:
```
python -I tools/vo_batch.py export-picks picked_takes.zip
python -I tools/vo_batch.py import-picks picked_takes.zip
```

**Installing a test build:** copy the pak to `<game>\DS\Content\Paks\` with the game closed.

## Releasing

1. Build (`run_fast.py`) and play the pak: install it to `<game>\DS\Content\Paks\` with the game closed.
2. Package it: `python -I tools/make_release.py <version>` writes `build/DragonSword-EnglishVoiceOver-<version>.zip`,
   holding only `DS/Content/Paks/zz_EnglishVO-WindowsClient_P.pak`. The zip mirrors the game's folders from its
   install folder, the layout Vortex deploys for this game, so the same file goes to GitHub and Nexus Mods. The
   script checks the pak in the zip is byte for byte the built one.
3. Create the GitHub release `v<version>` (as a draft, with its notes), then `make_release.py <version> --upload`
   attaches the zip. Publish it, and upload the same zip to Nexus Mods.

## Voice banks

The characters' banks (`Sound/Voice/PC_*`: combat grunts, skill shouts, emotes, menu, arena and idle lines) have no
subtitles, so their Korean is transcribed and the English written per character:

```
python -I tools/voice_banks.py scan                     # extract and decode every bank clip (and the localized-only ones)
<voice-design python> -I tools/voice_banks.py transcribe   # Korean Whisper on new clips (GPU)
```

The English lives in `work/callouts/<character>.tsv` (spoken lines: `clip`, `en`, `note`; a note starting with
"CHECK" marks a guess at a misheard line) and `work/grunts/<character>.tsv` (wordless sounds, as prompts with a
delivery tag). The studio lists the banks under "Voice banks". When a take is used, it is fitted to the Korean clip's
length (`voice_banks.py fit`).

Some bank clips ship only as localized copies (`L10N/en`, `ja-JP`, `ko-KR`, the same Korean audio in each). They are
marked `"l10n"` in `work/voice_banks/clips.json`, decoded from the ko-KR copy, and every copy is grafted.

## Lines the Korean game never voiced

The game plays a line's voice only through its row in the voice table (`NPCDialogVocData`, key = dialog ID × 100 +
the line's position). `voices/extra_lines.csv` holds lines with no Korean voice, voiced like any other line and
packed as new assets. Its `route` column says how the game reaches them:

- *(empty)*: fill a row the game ships empty. This works (Grandpa's letter, 18 lines in all).
- `mod`: no table edit. The UE4SS voice mod plays the clip (below).
- `add`, `row64`, `row32`, `unit`: adding rows, or pointing a line at a clip. All tested in game, all silent; kept
  for reference.

**The voice mod** (`tools/ue4ss/EnglishVO`, proof of concept) reads the dialogue line on screen and plays our clip
itself, which covers lines that have no row. `vo_batch.py pack` writes its lookup table (`Scripts/lines.lua`, built
from the game's text, so it isn't committed). How the dialogue panel is read is written at the top of its
`main.lua`; `tools/ue4ss/VOProbe` is the probe that found it. To try it, install UE4SS into
`<game>\DS\Binaries\Win64\` and copy the `EnglishVO` folder into UE4SS's `Mods\` with an empty `enabled.txt`.

## Cutscenes

Each cutscene plays one mixed voice track (`Sound/Cutscene/<scene>/DS_VOC_<scene>_<date>`), not per-line clips.
`tools/cutscenes.py` voices it: `scan` and `transcribe` read the tracks, `plan <track> <scene>` matches the subtitles
to the Korean speech (sounds with no subtitle become "effort" lines, and `who` guesses their speaker), the studio
takes the picks, `mix <track>` puts the English takes in place over the Korean track and `build` grafts the result.
The tracks are stereo: the encoder and the graft keep each asset's channel count.

**Playing a cutscene on demand:** `tools/ue4ss/CutscenePlayer` is a development mod (not in the release). Copy it into
UE4SS's `Mods\` with an empty `enabled.txt`, then in the game console type `cs` to list the cutscenes, `cs <part of a
name>` to play one, `cs stop` to stop it; F7 replays the last one. The sound is right anywhere; the scenery only near
where the scene takes place. `python -I tools/cutscenes.py ue4ss` regenerates its list.

## Official English voice references

v1.2's own English VO is the target our voices match (PLAN.md, "Matching the official voices"). `tools/official_refs.py`
keeps each speaker's range in `work/official/<speaker>/` (git-ignored: it is the game's audio): their profile
monologues, one battle shout, and the clearest line of each emotion, named `<role> - <asset>.wav`; the other
candidates are in `more/`.
```
<index-tts venv>\Scripts\python.exe -I tools/official_refs.py emotions   # tag every quest line's English with an emotion
python -I tools/official_refs.py scan                          # extract and decode each speaker's candidates
<voice-design venv>\Scripts\python.exe -I tools/official_refs.py transcribe   # English Whisper, scored against the script
<index-tts venv>\Scripts\python.exe -I tools/official_refs.py emotions   # again: bank clips are tagged from their transcript
python -I tools/official_refs.py pick                          # choose the references; work/official/README.md lists them
```
Emotions (happy, angry, sad, afraid, disgusted, melancholic, surprised, calm) come from IndexTTS's text emotion model
on the English, so they are a guide, not a verdict. Candidates are each speaker's longest quest lines, the two clearest
of each emotion, the largest `System_` bank clips (profile monologues) and `Battle_Skill`/`Battle_Tag` shouts. To keep
a clip among a speaker's references, add its file name to `work/official/picks.json` and run `scan` and `pick`. The
Casting view plays the references by role.

## Reviewing: the studio

```
python -I tools/studio.py              # http://127.0.0.1:8766/  (--host 0.0.0.0 to use it from another PC)
```
- **Lines:** every line with its English and Korean audio, automatic hints (length far off the Korean, words Whisper
  heard differently) and your flags, notes and "revisit later" marks. For the selected line you can make new takes
  (text, engine, delivery instruction or emotion, how many); each is transcribed by Whisper and shown next to the
  others. **Use** puts a take in place and pins it (`work/wav`, the old take kept in `work/prev_takes`, the wording
  in `voices/spoken_text.csv`); nothing is packed until `run_fast.py --rescan`.
- **Names:** one voice says every name in `voices/names_check.txt`; mark the wrong ones, try respellings and save the
  one that works to `voices/pronounce_cosy.csv`.
- **Casting:** each character's portrait, description and reference clip, with versions of the clip to compare
  (`tools/clean_reference.py`: de-essed, lower pitch). **Try all versions** makes takes of each; **Use this** makes
  one the reference. The NPC pool is listed too. "Official English" plays the official VO's reference clips.
- **Queue:** takes being generated or scored, and failures.

The engines run as workers that keep their model loaded (2–4 s a take) and stop after 20 idle minutes. Text tricks
for a take: `[pause 0.4]` (silence there), `[natural 0.25]` (keep only takes that pause there by themselves),
`*word*` (keep only takes that stress the word), `[laughter]`, `first | second` (IndexTTS: said apart, then joined).
Scripts add takes with `tools/studio_cli.py` (`gen spec.json`, `add <line> <wav>`, `wait <label>`); the studio's
`/api/use_many` and `/api/hide` take lists of takes.

From the command line:
```
<voice-design venv>\Scripts\python.exe -I tools/asr_check.py   # Whisper check of every new line
python -I tools/fix_lines.py           # regenerate the lines you flagged: best of 4 takes, picked by Whisper
```

## The cast and the overrides

| File | What it holds |
|---|---|
| `voices/<name>/reference.wav`, `voice.json` | each character's voice: the reference clip, its transcript and engine |
| `voices/cast.json` | all characters and their voice descriptions |
| `voices/npc_pool.json`, `voices/pool/` | which NPCs have their own voice, share a pool voice or keep the Korean |
| `voices/line_speakers.csv` | lines whose subtitle names the wrong speaker ("???") |
| `voices/spoken_text.csv` | wording, emotion or delivery a take says better than the subtitle (the subtitle is unchanged) |
| `voices/pronounce_cosy.csv` | respellings CosyVoice pronounces right ("Aria" → "Ahria") |
| `voices/line_text.csv` | text for clips whose subtitle is empty in the game |
| `voices/extra_lines.csv` | lines the Korean game never voiced (see above) |
| `voices/crowd_lines.json` | crowd lines, mixed from several designed voices (`crowd_lines.py`) |

## Third-party software

This repository only calls these projects; it does not include them or their models. Please follow their licences,
in particular for the model weights:
[CosyVoice](https://github.com/FunAudioLLM/CosyVoice),
[IndexTTS](https://github.com/index-tts/index-tts),
[wav2vec2](https://huggingface.co/facebook/wav2vec2-base-960h),
[Parselmouth / Praat](https://github.com/YannickJadoul/Parselmouth) (GPL-3.0),
[Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS),
[Whisper](https://github.com/openai/whisper),
[vgmstream](https://github.com/vgmstream/vgmstream),
[UE4SS](https://github.com/UE4SS-RE/RE-UE4SS),
Unreal Engine (Epic Games EULA), Oodle (RAD Game Tools / Epic Games).

`studio/web/vendor/preact-htm.js` is the standalone build of [htm](https://github.com/developit/htm) (Apache-2.0)
with [Preact](https://github.com/preactjs/preact) (MIT), included unchanged.
