# DragonSword Awakening — English voice-over mod

Generates English VO locally (IndexTTS-2.5 guided by the Korean line's emotion; reference voices
designed with Qwen3-TTS VoiceDesign) and packs it as `zz_EnglishVO-WindowsClient_P.pak` for `DS/Content/Paks`.

- `tools/vo_batch.py run --quest C1_MQ001 [--speaker Lute]` — select → extract → decode → generate → encode → graft → pack
- `voices/<name>/reference.wav` + `voice.json` — the cast; `voices/cast.json` — all characters and voice descriptions
- `voices/reactions.csv` — wordless "......" lines; `voices/extra_lines.csv` — lines the Korean game never voiced
- `tools/voice_similarity.py --gate <folder>` — rejects candidate voices too close to the cast, or too breathy
- `work/`, `build/` are rebuilt by the pipeline and not tracked
