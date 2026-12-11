"""Machine-specific settings, read from config.local.json in the repository root (not tracked).

Copy config.example.json to config.local.json and fill it in; see README.md for where the AES key and
the Oodle DLL come from. Values may use environment variables (%USERPROFILE%).
"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, "config.local.json")
DEFAULTS = {
    "game_dir": r"C:\Program Files (x86)\Steam\steamapps\common\DragonSword  Awakening",
    "indextts_dir": r"%USERPROFILE%\index-tts",
    "voicedesign_dir": r"%USERPROFILE%\voice-design",
    "whisper_model": r"%USERPROFILE%\models\whisper-large-v3-turbo",
    "aligner_model": r"%USERPROFILE%\models\wav2vec2-base-960h",   # facebook/wav2vec2-base-960h: tools/insert_pauses.py
    "review_host": "127.0.0.1",
    "cosyvoice_dir": r"%USERPROFILE%\cosyvoice",                          # github.com/FunAudioLLM/CosyVoice, own .venv
    "cosyvoice_model": r"%USERPROFILE%\models\Fun-CosyVoice3-0.5B-2512",  # tools/cosy_line.py
    "wetext_dir": r"%USERPROFILE%\models\wetext",                          # its number normalisation data
    "cosyvoice_llm": "rl",
}
_cfg = None


def get(key):
    global _cfg
    if _cfg is None:
        _cfg = dict(DEFAULTS, **(json.load(open(FILE, encoding="utf-8")) if os.path.exists(FILE) else {}))
    v = _cfg.get(key)
    if not v or "<" in str(v):
        sys.exit(f"config: '{key}' is not set. Copy config.example.json to config.local.json and fill it in (see README.md).")
    return os.path.expandvars(v) if isinstance(v, str) else v


def aes_key():
    return bytes.fromhex(get("aes_key").removeprefix("0x"))


def voicedesign_python():
    return os.path.join(get("voicedesign_dir"), ".venv", "Scripts", "python.exe")
