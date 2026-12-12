# DragonSword Awakening: English voice-over

An unofficial fan mod that gives **DragonSword Awakening** (Steam) a full English voice-over. The game ships with
Korean voices and English subtitles; this mod replaces the Korean voices with English ones, and also voices lines
the Korean release never had narrated.

Not affiliated with the game's developer or publisher.

## What it covers

- **Story and quest dialogue:** about 8,300 subtitled lines across nearly 100 speakers, from the main cast to
  background NPCs. These play through the game's own voice system, exactly where the Korean lines played.
- **The characters' voice banks:** about 4,300 clips: combat shouts and grunts, skill callouts, the emote wheel,
  switching characters, arena start, victory and defeat lines, opening chests, loot, cooking, equipping gear and idle
  chatter.
- **Lines the Korean release never voiced:** some dialogue has no Korean voice at all. The game can only play a voice
  through a line's row in its voice table, so these need our own approach:
  - **Empty voice rows.** The game ships some rows with no clip (Grandpa's letter, for example). The mod fills them,
    so those lines play like any other.
  - **The voice mod** *(coming in a later release)*. Most unvoiced dialogue has no row at all, and adding rows
    doesn't make the game play them. So a small companion mod watches the dialogue box, recognises the line on
    screen and plays its English clip itself. A proof of concept works in game; it will cover the remaining ~16,000
    unvoiced lines.

### Roadmap

1. **0.1.0 (out now):** story and quest dialogue, the voice banks, and the empty voice rows.
2. **Cutscenes dialogue:** cutscenes have stricter timings for voice overs, and need additional care.
3. **English lip-sync:** mouths currently follow the Korean mouth shapes, stretched to the length of each English
   line. A later release replaces them with mouth shapes made from the English audio.
4. **The voice mod:** voicing the ~16,000 lines the Korean release never narrated, which are silent for now.

## Installing

**With Vortex:** click **Mod Manager Download** on the mod's [Nexus Mods page](https://www.nexusmods.com/dragonswordawakening/mods/351), then enable the mod
in Vortex.

**By hand:**

1. Download `DragonSword-EnglishVoiceOver-<version>.zip` from the
   [Releases](https://github.com/xKirtle/DragonSword-EnglishVoiceOver/releases) page or from
   [Nexus Mods](https://www.nexusmods.com/dragonswordawakening/mods/351) (the same file).
2. Close the game.
3. Extract the zip into the game's main folder, the one that contains the `DS` folder. In Steam: right-click
   DragonSword Awakening → **Manage → Browse local files**. The pak ends up in `DS\Content\Paks\`. With the default
   Steam library that is `C:\Program Files (x86)\Steam\steamapps\common\DragonSword  Awakening\DS\Content\Paks`
   (the folder name has two spaces).
4. Start the game. Keep the game's voice language on Korean: the mod replaces the Korean clips, so English plays
   wherever Korean would.

**Uninstall:** delete `zz_EnglishVO-WindowsClient_P.pak` from `DS\Content\Paks`. **Update:** extract the new zip
the same way and overwrite it. If Steam verifies or updates the game files, check the pak is still there.

## How it's made

Every voice starts from a single **reference clip**: a few seconds of a character's voice, designed to fit their
portrait and personality. You can make one with any voice-design tool, for example
[Qwen3-TTS VoiceDesign](https://github.com/QwenLM/Qwen3-TTS) (runs locally) or
[ElevenLabs Voice Design](https://elevenlabs.io/voice-design). From there, the pipeline voices every line with
[CosyVoice 3](https://github.com/FunAudioLLM/CosyVoice), which clones the reference clip:

1. **Read the game.** The dialogue, the speakers and the original Korean clips come from your own install. The
   repository contains no game data.
2. **Generate.** CosyVoice 3 speaks each English line in its character's voice. Lines without subtitles (combat
   shouts, emotes) are transcribed from the Korean first, and the English is written to match.
3. **Check.** Whisper listens to every take and flags wrong, missing or garbled words, and lines far longer or
   shorter than the Korean.
4. **Level.** Every voice is brought to the same loudness as the Korean voices, with a limiter so nothing clips.
5. **Put it in the game.** The audio is encoded to the game's own format (Bink Audio, through Unreal Engine 5.3) and
   placed inside the game's original sound assets. The timing data stays intact, and the lip-sync keys are stretched
   to the English length. Everything is then packed into a single mod pak.

### The tooling

A big part of this project is the tooling around the voices, not just the voices themselves:

- **VO Studio** (`tools/studio.py`) is a local web app for reviewing the whole voice-over. It lists every line with
  its English and Korean audio side by side, plus Whisper's transcript and automatic hints. From there you can flag
  lines, make new takes with different wording or delivery and pick the best one. It also has a casting page for
  designing and comparing character voices, and a page for checking how names are pronounced. It runs in your browser,
  on your PC or from another device on your network.
- **Working with the game's files:** reading the encrypted paks, writing new ones, grafting English audio into the
  game's sound assets (including streamed and per-language copies), retiming lip-sync, and editing the voice tables.
- **A UE4SS probe** that worked out how the dialogue box draws its text, which made the voice mod possible.

To build the voice-over yourself, see **[DEVELOPMENT.md](DEVELOPMENT.md)**.

## Credits

Built on [CosyVoice](https://github.com/FunAudioLLM/CosyVoice), [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS),
[Whisper](https://github.com/openai/whisper), [vgmstream](https://github.com/vgmstream/vgmstream),
[UE4SS](https://github.com/UE4SS-RE/RE-UE4SS) and Unreal Engine. The full list, with licences, is in
[DEVELOPMENT.md](DEVELOPMENT.md#third-party-software).

DragonSword Awakening and its content belong to their respective owners.
