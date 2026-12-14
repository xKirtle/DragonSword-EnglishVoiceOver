# English VO plan

What is left to voice, which engine does it, and in what order. Kept up to date as work lands.

## Releases

1. **0.1.0:** everything so far: dialogue and voice banks on ElevenLabs, the 1,719 localized-only bank clips, the 18
   lines filled into the empty voice rows, -13 dB leveling, lip-sync retimed to the English length. The pak only; the
   UE4SS voice mod waits for release 4. Test in game, then replace the draft's asset (still the Anne/Modan test pak)
   and rewrite its notes.
2. **Cutscenes dialogue:** the 49 scene voice tracks (see "Top priority: cutscene voices"). Pilot: Castella's
   entrance, built and installed 12 Dec, waiting for the in-game test.
3. **Lip-sync:** English visemes made from our audio instead of the Korean keys stretched (see Later). Shelved
   12 Dec for the cutscene voices: the work is in `git stash` ("lip-sync: English visemes from MFA..."): asset
   writer, `tools/visemes.py` (Montreal Forced Aligner, installed in the conda env `mfa`), `graft_lipsync` changes
   and notes.
4. **The voice mod at scale** (priority 5): the ~16k lines with no voice row, with UE4SS install steps.

## Engines

| Work | Engine | Why |
|---|---|---|
| Grunts and efforts (attacks, hits, deaths, chest straining) | **ElevenLabs v4**, sound tags such as `[pained grunt] Ngh!` | CosyVoice and IndexTTS conversion both failed the Lute grunt test (Dec 2026) |
| Lute's dialogue | **ElevenLabs v4** | Noticeably better than CV3 in the chapter 1 A/B test |
| Other characters' dialogue | **ElevenLabs v4** | The whole named cast was done on ElevenLabs by 12 Dec 2026 |
| Spoken callouts (skill shouts, party swaps, dungeon, level up, profile monologues) | **ElevenLabs v4** | Decided 12 Dec 2026: local CV3 is dropped for callouts |
| NPC pool / crowd voices | **ElevenLabs v4** | Started 12 Dec 2026: see "NPC voices" below |

## How we run ElevenLabs batches

`tools/el_batch.py` calls the ElevenLabs API, several takes at once, saving each take as it finishes. It skips takes already on disk, so a stopped run resumes. Before starting, it checks that this month's credits cover the run, so it never goes into overage. Use `--dry-run` to see the cost first.

**A character is done when their dialogue and their voice banks (spoken callouts and grunts) are all voiced.** While a character's voice-bank scripts are being written, ElevenLabs keeps working on the next character's dialogue. One character at a time. A single task keeps the account's concurrency limit nearly full; when it finishes, the next character starts. The 11-12 Dec run split four characters over 16 agents, overflowed the limit (429s), and each agent ran out of context after about 40 lines.

## On hold (12 Dec 2026): waiting for the official English VO

An official English voice-over was announced for 17 Dec 2026. Spend no more ElevenLabs credits until it is out and
the user has seen what it covers:
- If it voices the quest dialogue, cutscenes and lip-sync, this project shifts entirely to what the game never voiced:
  the empty voice rows (Grandpa's letter and the like) and the ~16k lines with no voice row (the UE4SS voice mod,
  priority 5 below).
- If it leaves gaps, pick the cutscene work up where it stopped (next section).

Where the cutscene work stopped:
- All 49 used scene tracks are planned (`cutscenes.py plan-all`, source clips placed first, then Whisper):
  333 lines and 569 wordless sounds in `work/cutscenes/lines.json` (git-ignored, like `memos.json`, the track ->
  subtitle scene map). The pilot (Castella's entrance) is built, accepted in game and in the local test pak.
- `who` has run on every track: 23 sounds settled by a source clip, 289 guessed from the voice (weak, leans Lute),
  255 close to no one. Open decision: voice only sounds with a known or guessed speaker, or all of them.
- Ewald's 39 lines are generated (work/el_cutscenes) and in the studio, label "cutscenes: Ewald",
  not yet picked. Next characters one at a time; Largo and young Lute need designed voices; Viola, the Order soldier
  and the crowd go to pools; ysera -> npc_saintess_ysera, alex -> npc_alex, grandpa -> ropie.
- The intro flashback (young Lute and his grandfather): no Korean speech found in any intro track and its source
  clips match nowhere. Check by ear with `cs intro` whether it is spoken at all.
- Unplaced subtitle rows are mostly never spoken in the tracks the game plays (e.g. most of Ornette's eulogy).

### Prepared while on hold (13 Dec 2026): every quest line in the studio

`tools/story.py` files all of NPCDialogData by where it plays (main chapters, episode, character and request quests,
promotion exams, townsfolk, tutorials, books), voiced or not, and the studio shows it all: **Overview** (lines and
speakers per part of the game), **Lines** (a Story tree or a Characters list by role), **Casting** (main cast, NPC
voices, NPC assignments, not cast yet). Playable characters count as main cast. Counts (13 Dec):
- Side content: 17,717 lines, 1.29M characters of English, 694 speakers.
- Main cast in side content: 9,509 lines from 28 characters, never voiced in Korean either: wait for the official VO.
- NPCs: 30 already have a voice (1,016 lines); **633 not cast yet** (6,946 lines): 153 with 8+ lines (own voice),
  480 for pool voices. Generic names ("A Royal Guard") count once; a speaker named "F" (256 townsfolk lines) needs a look.
- Korean-only rows with no English text (3,386 in main quests 11xxx, M999) are left out: not in the English game.

## Priority order

### Top priority: cutscene voices (found 12 Dec 2026: not voiced in 0.1.0)

Cutscenes play in Korean: the mod never replaced their audio. `tools/cutscenes.py` (`scan`, `transcribe`) has extracted
and transcribed everything below into `work/cutscenes/` (`tracks.json`, `clips.json`).

**What plays.** Each cutscene's master LevelSequence (e.g. `Art/Cinema/World01/PC/Chap01_PC/C1_MQ01_Meet_Castella`)
plays **one voice track for the whole scene**: `Sound/Cutscene/<scene>/DS_VOC_<scene>_<date>` (a Bink SoundWave,
through its `_Cue`), with every line mixed in at its moment. Music and effects are a separate `DS_BGM_SFX_` track, so
the voice track can be replaced as a whole. The master also has a SubtitleTrack (SubtitleID events) and a LipSyncTrack
(`DsGeppettoCineLipSync`, one asset per character for the scene).
- **Wordless sounds are voiced too** ("effort" lines E01..: screams, pants), so a redesigned voice never sits
  next to its Korean original. `cutscenes.py who` guesses the speaker from the voice, but in the pilot it was
  wrong on both (scream -> Lute, really Castella; panting undecided): treat it as a hint, generate an effort in
  each likely voice and let the user's pick (saved as speaker_by "user") decide. An effort longer than its slot
  fades out where the next line starts; it never pushes dialogue. Pilot accepted in game 12 Dec.
- **The scene tracks are stereo.** A mono stream grafted into a stereo SoundWave plays nothing (the pilot's first
  build was silent). `vo_batch.encode` now stages every take with the game asset's channel count, `graft_voice`
  refuses a mismatch, and `cutscenes.mix` keeps the Korean track's channels. The same fault had left one 0.1.0
  clip silent: Johnny's `Summon_Johnny_Voc_Laugh_01` (fixed in the next pak).
- **54 scene tracks, 49 in use (55.4 minutes).** The 5 unreferenced ones are 2024 drafts. `tracks.json` lists which
  assets reference each track (`used_by`).
- The `CutVoc_<speaker>/` folders hold **167 per-line clips** (with `_lip` Geppetto assets) for about half the scenes.
  These are sources, not what the game plays, but they're clean single-speaker audio with exact lengths: handy for
  placing lines.

**The text.** `Design/GameData/StringSceneData.table`: Memo1 = scene ("|" = same as above), Memo2 = speaker (Korean),
SourceString = Korean, En = English (and the other languages). **390 rows in 31 scenes, 12,286 English characters**,
plus 14 rows marked unused (미사용 대사). A row is often half a sentence ("I'm Castella." / "A mercenary."): voice
runs of rows by the same speaker as one utterance.
- Speakers by rows: Johnny 46, Ewald 39, Lute 37, Ysera 31, Aria 29, Ursula 29, Castella 28, Barduk 24, Alvwyn 23,
  Ornette 21, Gauron 18, Largo 11, Lute's grandfather 10, young Lute 10, Ropie 6, Order soldier 4, King Kalsion 4,
  Roxy 3, Alex 3, Viola 3, Kalien 3, "text cutscene" 2, Noden 2, crowd 3, Theresia 1. Check which have saved
  ElevenLabs voices (Ewald, Largo, Ropie, Viola and Noden may not). Young Lute follows the children rule: a light
  young adult voice.
- 49 used tracks but only 31 subtitled scenes: find out what the other tracks hold (efforts and screams only?
  subtitles in another table, such as StringReminiscenceData?).

**Placing the lines.** Whisper on each track (with timestamps, in `tracks.json`) reads the same lines in the same
order as the subtitle rows, but its times are rough (whole seconds, and sometimes one segment covers 30 s). Get exact
onsets from silence detection on the track, cross-checked against the CutVoc clips where a scene has them.

**Building a scene.**
1. Pair each subtitle run with its Korean utterance (onset, length, speaker).
2. Generate the English on ElevenLabs with the speaker's voice. That's about 12k characters, roughly 6k credits
   through MCP or 12k through the API, before retakes. Pick takes in the studio, as for dialogue.
3. Fit each take into its slot: it starts at the Korean onset and should end before the next line starts.
   Options for a take that runs long: a small speed-up (up to ~10%), running into the silence after it, or a shorter
   script.
4. Mix the scene track (silence + the English lines at their onsets), level it to the Korean track's loudness, and
   graft it into `DS_VOC_<scene>` with `graft_voice` (the long tracks are probably streamed: `graft_chunked`).
5. Test in game, scene by scene.

**Later: lip-sync in cutscenes.** The cine lip-sync assets follow the Korean timing, so mouths will be off under
English. It's the same problem as the dialogue lip-sync (release 2, stashed), in a different asset
(`Art/Cinema/.../lipsync/<char>/`).

### 0. NPC voices on ElevenLabs (in progress, 12 Dec 2026)

Minor NPCs leave the CosyVoice pools (pitch-shifted copies of 9 pool voices) for ElevenLabs. **Every NPC line gets an ElevenLabs voice, the shared pool voices included, not just the named characters.**

- **Own voice:** each speaker with about 8+ lines gets a designed voice of their own, in `voices/npc_<name>/` (shown in the Casting tab). The user hears 3 previews in Casting before any voice is saved; "robotic" previews get another round. Done: Merchant Official, Survivor, Seafood Chef, Drunk Mercenary, Suspicious Person, Merchant, Shanoa, Gauron (dialogue + voice bank); Suspicious Old Man uses Barduk's voice.
- **Shared pool voices:** the speakers with fewer lines share ElevenLabs versions of the pools: `pool:M_adult`, `pool:M_gruff`, `pool:M_young`, `pool:W_adult`, `pool:W_young` (and `pool:Sinister`, `pool:W_old`, `pool:M_old` if any speaker is left on them). Not started.
- **Still to design (8–19 lines):** Barbecue vendor, Cautious Mercenary, Leisurely Old Woman, Rubens, Carter, Organa Acolyte, Dragon Worshipper, The Old Man at the Port, Merchant Bodyguard, Village Child, A cynical mercenary, Ordinary Mercenary, Port Merchant, Orbis Resident.
- **Children** (Village Child): a young adult with a light, high voice, as for Tarte and Ninian; never a child's voice or a fake age.
- **Voice banks still missing:** Othello, Sion, Charlotte (also the Informant's 8 lines), Alex (also his 5 story lines), Ysera (48 grunts, plus Saintess Ysera's one story line). Previews are in Casting (12 Dec); after the picks, write their callout and grunt scripts and generate. Monster banks (goblins, gnolls, ghouls...) are skipped.
- **Switching a recast voice:** `tools/use_default.py --label "<new label>" --replace` (whole voice) or `--replace --lines <file>` (only listed lines).

### 1. Grunts on ElevenLabs

1,063 wordless clips across 31 banks. **Lute's 85 clips are queued (11 Dec 2026)**, 2 takes each. The prompts are in `work/grunts/lute.tsv`, with the treasure-chest straining lines included; takes go to `work/el_grunts/`.

| Bank | Grunts | Saved voice? |
|---|---|---|
| Lute (+ awakened) | 39 + 39 | yes |
| Eileen, Dana, Cerese, Ryza, Astria, Tarte, Ornette, Kalien, Kalsion, Roxy, Reina, Theresia, Castella, Johnny, Aria | 20–58 each | yes |
| Othello, Sion, Charlotte, Alex | 42–50 each | **no**: design and save |
| Ysera (grunts only) | 48 | **no**: design and save |
| Knight of Organa, Gauron | 39, 30 | Gauron's design exists but isn't saved; the Knight has none |
| Ursula, Orbis Soldier (+ crossbow 14) | 19, 34 | yes |
| Goblin, Gnoll, Ghoul, NPC Woman | 10 total | skip or reuse a monster voice |

- **Cost:** a tagged grunt costs about 20 credits per take. With 2 takes each, that's about **42,000 credits** for all of them.
- **New voices to save:** Othello, Sion, Charlotte, Alex, Ysera, Gauron and the Knight of Organa. Slots are no longer a problem, so no saved voices need deleting.
- **Steps for each bank:**
  1. Write an English grunt and a tag for each clip, from its Korean transcript and length.
  2. Generate 2 takes per clip.
  3. Trim the silence and match the original length.
  4. Pick takes in the studio, with Whisper and length flags only.
  5. Graft them into the bank's sound assets.
- The Lute test set (12 clips) is in `work/grunt_test/` (local, not in git).

### 2. Lute's dialogue on ElevenLabs

- **1,751 lines in Lute's voice:** 98 done in the chapter 1 test, plus **572 done on 11 Dec**. **1,035 are left**, about 27,000 credits; about 46 silent or empty lines are skipped.
- The remaining parts are `el_lute_part1-6.json` in the scratchpad. Each one picks up where its agent stopped, skipping voices already in its results file.
- **Downloaded takes:** `work/el_lute/`. They are imported into the studio as "ElevenLabs v4" takes, and become the takes in use once checked.

### 3. Other characters on ElevenLabs (user's pick)

- **Johnny, Castella, Aria:** started on 11-12 Dec, then paused to go one character at a time. A few hundred lines are done, in `work/el_johnny|el_castella|el_aria/`. The rest go next, one character per run, skipping files that already exist.

Options, cheapest first:
- **Small roles:** Gauron, Ursula, Eileen and Theresia, about 3,600 credits.
- **Leads:** Johnny (~27k), Castella (~29k), Aria (~21k).

### 4. Spoken callouts (ElevenLabs)

- **Unclear words** (skill names Whisper garbled, marked `CHECK:` in the scripts' note column) are tagged *check* in the studio: Lines tab → **Unclear words** filter. Confirm them by ear and fix the script, then regenerate those clips.
- **Repeated grunts:** ElevenLabs often says a one-word grunt twice ("Hah!" comes out "Ha! Ha!"); about 1 take in 4. Rewording didn't help (12 Dec test, 10 of Lute's clips: "Hah." 17/20 repeated, "said once" in the tag 20/20 and spoken aloud, "Hah!..." 13/20, original 17/20). Fix: `tools/first_sound.py` cuts each take Whisper heard repeated after its first burst and adds it as a new studio take, "ElevenLabs v4 (first sound)". **Rerun it after each batch of grunts is imported and scored.**
- Reviewed in the studio: Lines tab → **Voice banks** group, one folder per character, with a grunts/callouts filter. The clip list is `work/voice_banks/clips.json`, built by `tools/voice_banks.py`.
- **Lute's 106 callouts** run after Castella's dialogue (`work/el_callouts/`).

- About 1,500 clips. Lute's English script is drafted in `work/callouts/lute.tsv`. Three skill names still need confirming: Main01_a, Signal01_a and Sub01_b.
- The 5-second treasure-chest clips are mostly straining. Do them with the grunts on ElevenLabs.
- **New voices to design and save:** Sion, Othello, Charlotte and Alex.

### 5. Voice the unvoiced dialogue with the UE4SS voice mod (proof of concept works, 12 Dec 2026)

The game can't voice a line that has no voice row (see Later), but a mod can: `tools/ue4ss/EnglishVO` watches the
dialogue panel, reads the line on screen, looks its text up in `lines.lua` and plays our clip itself. Tested in game
12 Dec: Informant Lofai's 10 lines (10-digit dialog) and Anne's greeting (60000013) all play, coloured words included,
and voiced lines are left to the game. How the panel is read is written at the top of `EnglishVO/Scripts/main.lua`
(found with `tools/ue4ss/VOProbe`).
- How it's built: rows in `voices/extra_lines.csv` with route `mod` (dlg_id = "dialog:position:string ID") are voiced
  and grafted like any line, packed with no table edit, and `vo_batch.voice_mod_table` writes `lines.lua` (key = the
  game's English text without tags or whitespace; a text a voiced line also shows is left out). `lines.lua` is built
  from the game's text, so it isn't committed: `vo_batch pack` writes it.
- Our new clips aren't in the game's asset registry, so UE4SS's `LoadAsset` can't find them; the mod loads them with
  `KismetSystemLibrary.LoadAsset_Blocking` (the engine's soft-path loader).
- Cost measured in game: idle 0.3-1.8 ms per check every 0.1 s (a FindAllOf search for the panel), 0.6-1.4 ms per
  check with dialogue open, 2-5 ms to read a new line, one ~29 ms spike per load before the loader fix.

To build on it:
- **Cheaper idle:** find the panel through the dialogue-open event (the panel's BP events fire through ProcessEvent)
  instead of searching every 0.1 s.
- **Scale up:** the ~16k lines with no voice row (12,250 short-ID, 3,984 10-digit, 117 gaps inside voiced
  conversations, 334 with no speaker), voiced per speaker: own ElevenLabs voices at 8+ lines, pools below. Cost needs
  a decision first (ElevenLabs for all of it is expensive; CosyVoice 3 is the cheap option).
- **Same text in several places:** the key is the text alone; a speaker name in the key may be needed when two
  speakers say the same line with different clips.
- **Ship it:** the mod needs UE4SS installed: README install steps, and the mod folder in the release.
- Lofai's speaker is pointed at the Merchant Official voice in `npc_pool.json` only so his pinned CosyVoice test
  takes build; cast him properly when the scale-up starts.

## Later

- **Verify in game (fixed 12 Dec, untested):**
  - Character-switch lines played Korean because the playable characters' voice banks also ship as localized copies
    (`L10N/en`, `ja-JP`, `ko-KR`: 4,051 each) and the game loads the one for its language. `vo_batch.extract`/`graft`
    now graft every copy.
  - English lines longer than the Korean were cut off at the Korean length: the game stops a line's sound when its
    lip-sync keys (`<voice>_KO`, GeppettoDataAsset) end. `vo_batch.graft_lipsync` ships them retimed to the English
    take (`tools/lipsync.py`); 6 assets don't parse and stay as they were.
- **Dialogue Korean never voiced (counted 12 Dec): only rows that ship empty can be voiced.**
  Voice row key = dialog ID * 100 + the line's position. Tested in game 12 Dec, all silent:
  - Lofai (10-digit dialog ID): the line's own NpcDlgVoc in NPCDialogData, a row under the 12-digit key, a row under
    the int32-wrapped key.
  - Anne's and Modan's greetings (dialogs 102/104): a new row in NPCDialogVocData.table, then also in the server XML
    copy (`__GeneratedGameData__/Server/XML/GameData//NPCDialogVocData.xml`, both slash paths).
  So the ~16k lines with no row (12,250 short-ID, 3,984 10-digit) can only be voiced by the voice mod (priority 5). The game ships 24 empty rows; 7 are
  Grandpa's letter (works). Still fillable: Ornette 100150413, Lute 201099801, Ninian 201141301, Johnny/Lute
  100691001-005 and 100691201-202 (11 lines; the rest are roars, narration or rows with no line).
  `vo_batch.patch_table` keeps the tested routes (`route` column of extra_lines.csv) for reference.

- Lip-sync: the `_KO` GeppettoDataAssets hold timed mouth-shape keys; ours are the Korean keys stretched to the English length (see tools/lipsync.py). Real English visemes would need the keys made from our audio.
- The 36 quest clips that no dialogue table references.

## Done

- **1,719 playable-character clips that ship only as localized copies** (12 Dec): emotes, system, arena, mumble
  and skill lines in `L10N/<culture>/Sound/Voice/PC_*`, the same Korean audio in every culture. `voice_banks.py scan`
  adds them to the bank list (marked "l10n"), `vo_batch` decodes them from the ko-KR copy and grafts every copy, with
  no base asset (`game_asset`). English written per character in work/callouts and work/grunts (CHECK notes on the
  guesses), 1 ElevenLabs take each (1,701 lines; 18 are placeholders named TEST / Voice_0001), all in use.

- 30 ElevenLabs-designed reference voices, switched into Casting.
- Chapters 1 and 2 on CV3 (1,042 lines), all in the studio as "CV3 batch".
- The chapter 1 A/B test, ElevenLabs vs CV3 (472 lines).
- The voice-bank audit: 2,618 clips, mapped to characters, transcribed, and sorted into spoken and grunts.
