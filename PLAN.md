# English VO plan

What is left to voice, which engine does it, and in what order. Kept up to date as work lands.

## Where we stand (17 Dec 2026): the official English VO is out

DragonSword: Awakening v1.2 (17 Dec 2026) ships an official English voice-over. It voices almost everything the Korean
voiced and nothing the Korean left silent. **The mod's job is now the gaps, in voices that match the official cast.**
Our own replacements of officially voiced lines are retired (see "Retired by v1.2" under Done).

### How v1.2 ships English

Each voiced asset gets copies beside the Korean one: `<name>_en` (and `_zh_CN`), with lip-sync as `<name>_lip_en`
next to `_lip_ko`. Cutscene tracks the same way: `DS_VOC_<scene>_en` and `_Cue_en`. The localized copies
(`L10N/en|ja-JP|ko-KR/Sound/Voice/PC_*`, 12,158 assets each) are unchanged: **the `L10N/en` copies are still the
Korean audio** (byte-identical sizes to ko-KR; Whisper hears Korean).

### What v1.2 covers (counted from the paks, 17 Dec)

| Area | English in v1.2 | Left for the mod |
|---|---|---|
| Quest dialogue (rows with a Korean clip) | 8,263 of 8,279, with English lip-sync (7,704 `_lip_en`) | 16 monster barks (goblin, gnoll, orc dialog clips shared with combat) |
| Empty voice rows (Grandpa's letter etc.) | none | all 24, of which 18 have lines (we had voiced them in 0.1.0: redo, see below) |
| Lines with no voice row | none | 18,940 in v1.2 (16,212 before: v1.2 added character quests, e.g. Ryza 1,074 and Ewald 485 lines, and requests), incl. 9,936 main-cast lines and 452 narration |
| Cutscene voice tracks | 37 of 49 used tracks (49.6 of 55.4 min); 331 of 333 subtitled lines | 12 tracks with no `_en`: 76 wordless efforts (Theresia Awaken 27, Barduk Death P2 25, ...) and 2 lines (Castella in Meet_Ysera_250909, Alex in MQ20_Dragon_Battle) |
| Cutscene lip-sync | none (no English among the 666 cinema lip-sync assets) | mouths follow the Korean timing |
| Voice banks, `Sound/Voice/PC_*`, `Mon_*`, `NPC_*` | 1,361 of 1,555 spoken, 1,024 of 1,063 grunts | ~140 level-up / grade-up lines, ~20 treasure-chest lines, 9 tag lines, ~15 skill lines, 39 grunts |
| Localized-only clips (`L10N/<culture>/`) | none: still Korean | 1,719 clips (emotes, arena, cooking, familiar, system); we shipped English for all of them in 0.1.0 (redo, see below) |

The official cast voices 92 speakers in quest dialogue (Lute 1,756 lines, Johnny 1,014, Castella 976, Aria 634,
Ninian 521, Ornette 369, ... and NPCs such as Merchant Official, Survivor, Seafood Chef, Ropie 65).

### Check in game before building anything

1. **Does our 0.1.0 pak still load on v1.2**, and in English does the game now play the `_en` copies (so our grafts
   into the Korean assets are bypassed)? Expected yes; until confirmed, the 0.1.0 release may also be overriding
   nothing, or overriding the official voices where the game still plays the Korean asset.
2. **Which copy plays for bank clips that exist both ways** (e.g. `Sound/Voice/PC_Lute/.../Lute_Voc_Battle_Skill_Main01_b_en`
   and `L10N/en/.../Lute_Voc_Battle_Skill_Main01_b`): before v1.2 the English game played the `L10N/en` copy. If it
   still does, skill and swap shouts play Korean despite the official `_en` clips, and grafting the `_en` audio into
   the `L10N/en` copy is a cheap win.
3. **Does a new `_en` asset next to a Korean-only clip get picked up?** If the game looks for `<name>_en` by name,
   the gap clips (level-up, chests, cutscene tracks) can be added as new `_en` assets instead of replacing the
   Korean ones, leaving the Korean game untouched.

## Matching the official voices

Every line the mod adds sits next to the official cast, so a character must sound like their official actor.
Already-shipped work in our own voice designs has to be redone for any speaker the official VO voices.

- **References (done 17 Dec):** `tools/official_refs.py` keeps each speaker's range in `work/official/<speaker>/`:
  profile monologues, a battle shout and the clearest line of each emotion (`work/official/README.md`), played in
  Casting by role. Lute's first 3 are the user's picks (`picks.json`). The NPC_* banks (Lily, AnnoyingMan, Child Male,
  MidLifeMan, NPC Woman) only have screams and efforts.
- **New in v1.2:** voice banks the Korean never had: PC_Jerome, PC_Logan, PC_Veronica (with profile monologues),
  NPC_Lily, NPC_Ninian, NPC_AnnoyingMan, NPC_Child_Male, NPC_MidLifeMan. Who they are and where they play is not
  looked into yet.
- **New voices:** design an ElevenLabs voice per speaker to sit close to the official actor (Voice Design: age,
  timbre, accent, delivery), 3 previews in Casting against the official reference, the user picks. Not cloning: the
  official cast are real voice actors who haven't agreed to it.
- **Order:** the speakers with gap lines first: Lute, Johnny, Ornette, Ninian, Ropie (Grandpa), Anne, then the
  playable characters with `L10N`/bank gaps, then NPCs in side content that the official VO voices in the main story.
- Speakers the official VO never voices (most side-quest NPCs, Lofai, the 633 uncast) keep our own designs and the
  pools: nothing to match.
- Save a matched voice under the character's existing folder (`voices/<name>/`) as a new label and switch with
  `tools/use_default.py --label "<new label>" --replace`, so the studio keeps the old takes for comparison.

## Releases

1. **0.2.0, gaps in matched voices:** the 18 empty-row lines (Grandpa's letter, Ornette, Lute, Ninian, Johnny/Lute),
   the 1,719 localized-only clips and the spoken voice-bank gaps (level-up, grade-up, chests, tags). Drops every replacement of an officially voiced line. Replaces
   0.1.0 on GitHub and Nexus (mod 351) with notes saying it now complements the official VO.
2. **The voice mod at scale** (UE4SS): the ~19k lines with no voice row, with UE4SS install steps.
3. **Later:** cutscene lip-sync in English (official has none), if the in-game look is worth it.

## Engines

| Work | Engine | Why |
|---|---|---|
| Everything spoken, grunts and efforts included | **ElevenLabs v4**, sound tags such as `[pained grunt] Ngh!` for grunts | CosyVoice and IndexTTS failed the Lute grunt test; ElevenLabs won the chapter 1 A/B (Dec 2026) |
| The ~19k unvoiced lines | **Undecided** | ElevenLabs for all of it is expensive; CosyVoice 3 is the cheap option. Decide before the scale-up |

## How we run ElevenLabs batches

`tools/el_batch.py` calls the ElevenLabs API, several takes at once, saving each take as it finishes. It skips takes already on disk, so a stopped run resumes. Before starting, it checks that this month's credits cover the run, so it never goes into overage. Use `--dry-run` to see the cost first.

**A character is done when all their gap lines (dialogue, banks, efforts) are voiced.** One character at a time: a
single task keeps the account's concurrency limit nearly full; when it finishes, the next character starts. The 11-12
Dec run split four characters over 16 agents, overflowed the limit (429s), and each agent ran out of context after
about 40 lines.

## Priority order

### 0. In-game checks on v1.2 (blocking)

The three checks under "Check in game before building anything". They decide how the gap clips are packed
(replace the Korean asset, add an `_en` asset, or graft the `L10N/en` copy).

### 1. Matched voices

References and designs for the speakers with gap lines (see "Matching the official voices"). Spend credits only
after the user's picks.

### 2. Redo the shipped gap work in matched voices

- **Empty voice rows (18 lines):** Grandpa's letter (Ropie, 7), Anne (1000903_01), Ornette 100150413, Lute 201099801,
  Ninian 201141301, Johnny/Lute 100691001-005 and 100691201-202. Rows in `voices/extra_lines.csv`; the table routes
  that work are in `route` (see Later). Check in game that v1.2 still leaves these rows empty.
- **The 1,719 localized-only clips:** the English scripts in `work/callouts` and `work/grunts` stay; regenerate in the
  matched voices. 1 take each, redo only what QA flags.

### 3. Voice-bank gaps v1.2 left in Korean

~140 level-up and grade-up lines (`System_LvUp*`, `System_GradeUp*`), ~20 treasure-chest lines
(`Action_Box_Treasure|Common*`, mostly straining), 9 tag lines (`Battle_Tag_<char>`), ~15 skill lines (39 grunts too, dropped 17 Dec: not worth fixing).
`work/voice_banks/clips.json` lists them; a clip is a gap when the game has no `<name>_en` beside it. Monster banks
(goblins, gnolls, ghouls) stay skipped, the 16 barks quest dialogue plays included (dropped 17 Dec).

### 4. Cutscenes v1.2 left in Korean (dropped)

**Dropped (user, 17 Dec):** v1.2 voices the cutscenes; the 12 tracks it left in Korean are mostly grunts and sighs,
not worth fixing. The pipeline notes below stay for reference.

### 5. Voice the unvoiced dialogue with the UE4SS voice mod (proof of concept works, 12 Dec 2026)

Now the main job. The game can't voice a line that has no voice row (see Later), but a mod can:
`tools/ue4ss/EnglishVO` watches the dialogue panel, reads the line on screen, looks its text up in `lines.lua` and
plays our clip itself. Tested in game 12 Dec: Informant Lofai's 10 lines (10-digit dialog) and Anne's greeting
(60000013) all play, coloured words included, and voiced lines are left to the game. How the panel is read is written
at the top of `EnglishVO/Scripts/main.lua` (found with `tools/ue4ss/VOProbe`). Re-test on v1.2: the dialogue panel
may have changed.
- How it's built: rows in `voices/extra_lines.csv` with route `mod` (dlg_id = "dialog:position:string ID") are voiced
  and grafted like any line, packed with no table edit, and `vo_batch.voice_mod_table` writes `lines.lua` (key = the
  game's English text without tags or whitespace; a text a voiced line also shows is left out). `lines.lua` is built
  from the game's text, so it isn't committed: `vo_batch pack` writes it.
- Our new clips aren't in the game's asset registry, so UE4SS's `LoadAsset` can't find them; the mod loads them with
  `KismetSystemLibrary.LoadAsset_Blocking` (the engine's soft-path loader).
- Cost measured in game: idle 0.3-1.8 ms per check every 0.1 s (a FindAllOf search for the panel), 0.6-1.4 ms per
  check with dialogue open, 2-5 ms to read a new line, one ~29 ms spike per load before the loader fix.

To build on it:
- **Voices:** main cast (9,936 lines) and NPCs the official VO voices get matched voices; everyone
  else keeps the NPC plan below (own ElevenLabs voice at 8+ lines, pools below). The studio's Lines and Casting tabs
  (`tools/story.py`) already file every line by where it plays and who says it.
- **Cheaper idle:** find the panel through the dialogue-open event (the panel's BP events fire through ProcessEvent)
  instead of searching every 0.1 s.
- **Not voiced (user, 17 Dec):** books and notes (105 lines, read on screen). Narration in text cuts (347 lines) is.
- **Cost (estimate, 17 Dec):** about 1.39M credits on ElevenLabs at one take per line: dialogue 1.30M, text-cut
  narration 31k, audio tags on dialogue ~1% (13k), and the 0.2.0 gaps 53k (localized clips 45k as sent, bank gaps
  7k, empty rows 1k). Plus about 150k-300k for some 230 voice designs, not measured yet. One take per line, no
  retakes budgeted: the user finds ElevenLabs good enough. CosyVoice 3 for the minor NPCs remains the cheap option
  if credits run short.
  The unvoiced lines are 18,488 spoken by 739 speakers, 1.30M characters of English. The voices they need, per
  speaker, are in `work/unvoiced_voices.md` / `.csv` (17 Dec): main cast 32, NPCs the official VO voices 18,
  NPCs with 8+ lines 178, under 8 lines 508. The tools read the v1.2 tables since 17 Dec (`work/tables`; the old
  ones are in `work/tables_pre_v12`).
- **Same text in several places:** the key is the text alone; a speaker name in the key may be needed when two
  speakers say the same line with different clips.
- **Ship it:** the mod needs UE4SS installed: README install steps, and the mod folder in the release.
- Lofai's speaker is pointed at the Merchant Official voice in `npc_pool.json` only so his pinned CosyVoice test
  takes build; cast him properly when the scale-up starts.

### NPC voices for the voice mod

From the 12 Dec NPC work; applies to speakers the official VO doesn't voice. An NPC it does voice (Merchant
Official, Survivor, Seafood Chef, Drunk Mercenary, Suspicious Person, Merchant, Shanoa, Gauron, Barbecue vendor, ...)
gets a matched voice instead, so the designs below are redone for them.

- **Own voice:** each speaker with about 8+ lines gets a designed voice of their own, in `voices/npc_<name>/` (shown
  in the Casting tab). The user hears 3 previews in Casting before any voice is saved; "robotic" previews get another
  round.
- **Shared pool voices:** speakers with fewer lines share ElevenLabs versions of the pools: `pool:M_adult`,
  `pool:M_gruff`, `pool:M_young`, `pool:W_adult`, `pool:W_young` (and `pool:Sinister`, `pool:W_old`, `pool:M_old` if
  any speaker is left on them). Not started.
- **Children** (Village Child): a young adult with a light, high voice, as for Tarte and Ninian; never a child's
  voice or a fake age.
- Counts (13 Dec): 30 NPCs have a voice (1,016 lines); 633 not cast yet (6,946 lines): 153 with 8+ lines, 480 for
  pools. Generic names ("A Royal Guard") count once; a speaker named "F" (256 townsfolk lines) needs a look.
  Korean-only rows with no English text (3,386 in main quests 11xxx, M999) are left out: not in the English game.

## Cutscene pipeline (reference, for the 12 tracks)

`tools/cutscenes.py` (`scan`, `transcribe`, `plan-all`, `who`) has everything in `work/cutscenes/` (`tracks.json`,
`clips.json`, `lines.json`; git-ignored). Each cutscene's master LevelSequence plays **one voice track for the whole
scene**, `Sound/Cutscene/<scene>/DS_VOC_<scene>_<date>` (a Bink SoundWave, through its `_Cue`); music and effects are a
separate `DS_BGM_SFX_` track. The master also has a SubtitleTrack and a LipSyncTrack (`DsGeppettoCineLipSync`).
- **The scene tracks are stereo.** A mono stream grafted into a stereo SoundWave plays nothing. `vo_batch.encode`
  stages every take with the game asset's channel count, `graft_voice` refuses a mismatch, and `cutscenes.mix` keeps
  the Korean track's channels.
- **Efforts:** `cutscenes.py who` guesses the speaker from the voice but was wrong in the pilot: generate an effort in
  each likely voice and let the user's pick (saved as speaker_by "user") decide. An effort longer than its slot fades
  out where the next line starts; it never pushes dialogue.
- **Building a scene:** fit each take at its Korean onset, ending before the next line (small speed-up up to ~10%,
  run into the silence, or a shorter script), mix, level to the Korean track's loudness, graft into `DS_VOC_<scene>`
  (or a new `_en`, depending on in-game check 3) with `graft_voice` / `graft_chunked`. Test scene by scene with the
  `cs <name>` dev mod.

## Later

- **Dialogue Korean never voiced (counted 12 Dec): only rows that ship empty can be voiced.**
  Voice row key = dialog ID * 100 + the line's position. Tested in game 12 Dec, all silent:
  - Lofai (10-digit dialog ID): the line's own NpcDlgVoc in NPCDialogData, a row under the 12-digit key, a row under
    the int32-wrapped key.
  - Anne's and Modan's greetings (dialogs 102/104): a new row in NPCDialogVocData.table, then also in the server XML
    copy (`__GeneratedGameData__/Server/XML/GameData//NPCDialogVocData.xml`, both slash paths).
  So the ~19k lines with no row can only be voiced by the voice mod (priority 5). The game ships 24 empty rows; the
  18 with lines are in priority 2. `vo_batch.patch_table` keeps the tested routes (`route` column of extra_lines.csv)
  for reference.
- **Cutscene lip-sync in English:** v1.2 ships none. Same problem as dialogue lip-sync in a different asset
  (`Art/Cinema/.../lipsync/<char>/`). The visemes work is in `git stash` ("lip-sync: English visemes from MFA..."):
  asset writer, `tools/visemes.py` (Montreal Forced Aligner, conda env `mfa`), `graft_lipsync` changes and notes.
  The quest dialogue no longer needs it (v1.2 ships `_lip_en`), but our gap lines and the voice mod's lines may.
- Lip-sync for our gap lines: `vo_batch.graft_lipsync` retimes the Korean keys to the English take
  (`tools/lipsync.py`); 6 assets don't parse. Needed because the game stops a line's sound when its lip-sync keys end.
- The 36 quest clips that no dialogue table references.

## Done

- **Retired by v1.2 (17 Dec 2026):** our replacements of officially voiced content leave the release: the quest
  dialogue on ElevenLabs (Lute, Johnny, Castella, Aria and the named cast), chapters 1-2 on CV3, the voice-bank
  callouts and grunts the official VO covers, Ewald's 39 cutscene lines (`work/el_cutscenes`), the Castella's
  entrance cutscene pilot, and the unfinished plans for the rest of Lute's dialogue, the other leads, and grunts for
  every bank. The takes stay in `work/` and the studio. The pipelines (studio, `el_batch`, `vo_batch`, `cutscenes.py`,
  `story.py`) carry over to the gap work.
- **0.1.0 built (12 Dec):** dialogue and voice banks on ElevenLabs, the 1,719 localized-only bank clips, the 18 empty-row
  lines, -13 dB leveling, lip-sync retimed to the English length.
- **1,719 playable-character clips that ship only as localized copies** (12 Dec): emotes, system, arena, mumble
  and skill lines in `L10N/<culture>/Sound/Voice/PC_*`, the same Korean audio in every culture. `voice_banks.py scan`
  adds them to the bank list (marked "l10n"), `vo_batch` decodes them from the ko-KR copy and grafts every copy, with
  no base asset (`game_asset`). English written per character in work/callouts and work/grunts (CHECK notes on the
  guesses). To be regenerated in matched voices (priority 2).
- 30 ElevenLabs-designed reference voices, switched into Casting.
- The chapter 1 A/B test, ElevenLabs vs CV3 (472 lines).
- The voice-bank audit: 2,618 clips, mapped to characters, transcribed, and sorted into spoken and grunts.
