# English VO plan

What is left to voice, which engine does it, and in what order. Kept up to date as work lands.

## Engines

| Work | Engine | Why |
|---|---|---|
| Grunts and efforts (attacks, hits, deaths, chest straining) | **ElevenLabs v4**, sound tags such as `[pained grunt] Ngh!` | CosyVoice and IndexTTS conversion both failed the Lute grunt test (Dec 2026) |
| Lute's dialogue | **ElevenLabs v4** | Noticeably better than CV3 in the chapter 1 A/B test |
| Other characters' dialogue | CV3 (local) by default; ElevenLabs case by case, per character | Decided one character at a time, weighing cost against quality |
| Spoken callouts (skill shouts, party swaps, dungeon, level up, profile monologues) | **ElevenLabs v4** | Decided 12 Dec 2026 after the Pro upgrade: local CV3 is dropped for callouts |
| NPC pool / crowd voices | ElevenLabs, later | Not started |

## Limits

- **Monthly credits (Pro):** about 697,000 left as of 11 Dec 2026; they reset on **11 Jan 2027**. Speech is about 0.5 credits per character while the 50% MCP discount lasts, and that discount can end without warning.
- **Daily generation cap:** gone. The account moved to Pro on 11 Dec 2026, after the free tier stopped us at about 580 generations that day.
- **Concurrency (Pro):** 10 generations at a time on v4; extra requests wait in a queue. Past the monthly credits, overage is billed automatically, so check usage between big batches.
- **Voice slots:** 29 of 160 used on Pro. Grunts are text to speech, so every character with grunts needs a saved voice, and there is room for all of them.

## How we run ElevenLabs batches

`tools/el_batch.py` calls the ElevenLabs API, 8 takes at once, saving each take as it finishes. It skips takes already on disk, so a stopped run resumes. Before starting, it checks that this month's credits cover the run, so it never goes into overage. The API costs full price, about 1 credit per character; the 50% discount applies only through the MCP connection. Use `--dry-run` to see the cost first.

**A character is done when their dialogue and their voice banks (spoken callouts and grunts) are all voiced.** While a character's voice-bank scripts are being written, ElevenLabs keeps working on the next character's dialogue. One character at a time. A single task keeps the 10-at-once limit nearly full; when it finishes, the next character starts. The 11-12 Dec run split four characters over 16 agents, overflowed the limit (429s), and each agent ran out of context after about 40 lines.

## Priority order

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

## Later

- Lip-sync: the `_KO` GeppettoDataAssets hold timed phonemes. Not started.
- The 36 quest clips that no dialogue table references.
- NPC pool voices on ElevenLabs.

## Done

- 30 ElevenLabs-designed reference voices, switched into Casting.
- Chapters 1 and 2 on CV3 (1,042 lines), all in the studio as "CV3 batch".
- The chapter 1 A/B test, ElevenLabs vs CV3 (472 lines).
- The voice-bank audit: 2,618 clips, mapped to characters, transcribed, and sorted into spoken and grunts.
