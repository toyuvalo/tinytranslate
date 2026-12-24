"""
TinyTranslate config loader/saver.
In source/dev mode, config.json lives next to this file (gitignored).
When frozen (PyInstaller --onefile), __file__ points to ephemeral %TEMP%\\_MEIxxxx,
so config.json is stored under %LOCALAPPDATA%\\TinyTranslate (or TINYTRANSLATE_CONFIG_DIR).
"""
import copy
import json
import os
import shutil
import sys
import tempfile

VERSION = "1.1.1"

# Single source of truth for language names — used by settings.py and core/registry.py
LANGUAGES = {
    "af": "Afrikaans",   "ar": "Arabic",       "az": "Azerbaijani",
    "be": "Belarusian",  "bg": "Bulgarian",     "ca": "Catalan",
    "cs": "Czech",       "cy": "Welsh",         "da": "Danish",
    "de": "German",      "el": "Greek",         "en": "English",
    "eo": "Esperanto",   "es": "Spanish",       "et": "Estonian",
    "eu": "Basque",      "fa": "Persian",       "fi": "Finnish",
    "fr": "French",      "ga": "Irish",         "gl": "Galician",
    "gu": "Gujarati",    "he": "Hebrew",        "hi": "Hindi",
    "hr": "Croatian",    "hu": "Hungarian",     "hy": "Armenian",
    "id": "Indonesian",  "is": "Icelandic",     "it": "Italian",
    "ja": "Japanese",    "ka": "Georgian",      "ko": "Korean",
    "lt": "Lithuanian",  "lv": "Latvian",       "mk": "Macedonian",
    "ms": "Malay",       "mt": "Maltese",       "nb": "Norwegian",
    "nl": "Dutch",       "pl": "Polish",        "pt": "Portuguese",
    "ro": "Romanian",    "ru": "Russian",       "sk": "Slovak",
    "sl": "Slovenian",   "sq": "Albanian",      "sr": "Serbian",
    "sv": "Swedish",     "th": "Thai",          "tl": "Filipino",
    "tr": "Turkish",     "uk": "Ukrainian",     "ur": "Urdu",
    "vi": "Vietnamese",  "zh": "Chinese",
}

_DIR = os.path.dirname(os.path.abspath(__file__))


def _default_data_dir() -> str:
    """Return persistent per-user data directory (%LOCALAPPDATA%\\TinyTranslate)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(
        os.path.expanduser("~"), ".local", "share"
    )
    return os.path.join(base, "TinyTranslate")


def get_config_dir() -> str:
    """Resolve the directory holding config.json.

    - TINYTRANSLATE_CONFIG_DIR env override always wins.
    - When frozen (PyInstaller --onefile), store under %LOCALAPPDATA%\\TinyTranslate
      instead of ephemeral %TEMP%\\_MEIxxxx.
    - In dev/source mode, store next to config.py (existing local file/folder).
    """
    override = os.environ.get("TINYTRANSLATE_CONFIG_DIR")
    if override:
        return override
    if getattr(sys, "frozen", False):
        return _default_data_dir()
    return _DIR


def get_config_path() -> str:
    return os.path.join(get_config_dir(), "config.json")


_INITIAL_CONFIG_PATH = get_config_path()
CONFIG_PATH = _INITIAL_CONFIG_PATH

DEFAULTS = {
    "source_lang": "en",
    "target_lang": "fr",
    "chunk_size": 1500,
    # Translation engine: "argos" (default, fast, ~100 MB per language pair) or
    # "hymt" (Tencent Hy-MT3 1.8B, optional ~1.35 GB download, slower, better quality).
    "backend": "argos",
    # Used only by the "hymt" backend. {"source term": "required translation", ...}
    "terminology": {},
    # Optional: a local OpenAI-compatible server (Ollama, llama-server) serving Hy-MT3.
    # When set, "hymt" uses it instead of loading a GGUF file in-process.
    "hymt_endpoint": "",
    "hymt_endpoint_model": "",
}


def _active_config_path() -> str:
    if CONFIG_PATH != _INITIAL_CONFIG_PATH:
        return CONFIG_PATH
    return get_config_path()


def _maybe_migrate_legacy_config(dest_path: str) -> None:
    """When frozen and dest_path does not exist yet, copy a legacy config.json
    sitting next to sys.executable (never from ephemeral sys._MEIPASS)."""
    if not getattr(sys, "frozen", False) or os.environ.get("TINYTRANSLATE_CONFIG_DIR"):
        return
    if os.path.exists(dest_path):
        return
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass and os.path.normcase(os.path.abspath(exe_dir)) == os.path.normcase(os.path.abspath(meipass)):
        return
    legacy = os.path.join(exe_dir, "config.json")
    if not os.path.isfile(legacy):
        return
    if os.path.normcase(os.path.abspath(legacy)) == os.path.normcase(os.path.abspath(dest_path)):
        return
    parent = os.path.dirname(os.path.abspath(dest_path))
    os.makedirs(parent, exist_ok=True)
    shutil.copy2(legacy, dest_path)


def load_config():
    path = _active_config_path()
    _maybe_migrate_legacy_config(path)
    if not os.path.exists(path):
        cfg = copy.deepcopy(DEFAULTS)
        save_config(cfg)
        return cfg
    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    for k, v in DEFAULTS.items():
        if k not in cfg:
            cfg[k] = copy.deepcopy(v)
    return cfg


def save_config(cfg):
    path = _active_config_path()
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".config.", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
