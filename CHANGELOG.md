# Changelog

All notable changes to TinyTranslate will be documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.0.0/)
Versioning: [Semantic Versioning](https://semver.org/spec/v2.0.0.html)

## [1.1.2] — 2026-12-25

### Fixed
- `installer/tinytranslate.iss`: corrected `MyAppURL` from `github.com/dvlce/tinytranslate` to `https://github.com/toyuvalo/tinytranslate`.

---

## [1.1.1] — 2026-12-24

### Fixed
- `config.py`: when running as a PyInstaller `--onefile` executable (`sys.frozen`), `config.json` now persists under `%LOCALAPPDATA%\TinyTranslate` (or `TINYTRANSLATE_CONFIG_DIR`) instead of ephemeral `%TEMP%\_MEIxxxx`, uses atomic temp-file writes, and migrates any legacy `config.json` next to `sys.executable`.
- `core/registry.py`: when frozen, context-menu commands now register the installed executable (`sys.executable` / sibling `TinyTranslate.exe`) with proper quoting and a persistent icon instead of `.venv\Scripts\pythonw.exe` and paths inside `_MEIPASS`.
- `tinytranslate.py`: error logs also write to the persistent config directory when frozen.

---

## [1.1.0] — 2026-12-06

### Added
- Optional **Hy-MT3 1.8B** translation engine (Tencent, Apache-2.0). Off by default; Argos stays the default. Choose it under *Translation engine* in Settings or set `"backend": "hymt"` in `config.json`.
- `core/translator_hymt.py`: runs the model through llama-cpp-python (CPU), or through a local OpenAI-compatible server (Ollama, llama-server) when `hymt_endpoint` is set. Output stays chunked at `chunk_size`; a PDF page that is one long paragraph is split at sentence ends.
- Terminology: `"terminology": {"source term": "required translation"}` in `config.json`. Only the terms found in a chunk are sent with it.
- One-time install step in Settings (`Install Hy-MT3`): installs the wheel-only engine, then downloads the 1.35 GB model from Tencent's Hugging Face repo at a pinned revision, checked against a pinned SHA-256 before it is used.
- `core/backend.py`: picks the engine from `config.json`. A missing or unknown `backend` value means Argos.
- The right-click flyout lists common target languages when Hy-MT3 is ready, so no per-pair pack is needed.
- `bench/`: sample documents and `hymt_bench.py`, to compare Argos and Hy-MT3 on your own CPU.
- `tests/` (pytest) and `requirements-dev.txt`.
- The release workflow runs the test suite before it builds and signs anything.

### Changed
- `config.json` has new keys (`backend`, `terminology`, `hymt_endpoint`, `hymt_endpoint_model`). Old files keep working; missing keys take their defaults.

### Notes
- The packaged `.exe` does not include the Hy-MT3 engine. Install from source, or use `hymt_endpoint`.
- Hy-MT3 is slower than Argos on CPU: about 48 s per page against about 4 s on a 6-core laptop. See the README.
- Windows Smart App Control can block the unsigned `llama.dll` of llama-cpp-python (`WinError 4551`). TinyTranslate shows a plain message and points to the Ollama route (`bench/ollama/Modelfile` + `hymt_endpoint`). It does not try to bypass the policy.

---

## [1.0.4] — 2026-10-17

### Changed
- Release workflow code-signs `TinyTranslate.exe`, `TinyTranslateSettings.exe` and the installer.

---

## [1.0.3] — 2026-08-31

### Security
- Dependency floors: `stanza>=1.12.2`, `Pillow>=12.3.0`.

---

## [1.0.2] — 2026-04-24

### Added
- `.github/workflows/release.yml` — PyInstaller + Inno Setup CI; auto-builds `TinyTranslate-Setup.exe` + portable zip on every push to master and on version tags (`v*.*.*`). Adapted from ripwave via `/wiki-propagate` cross-repo skill-sharing.
- `installer/tinytranslate.iss` — Inno Setup installer. Registers HKCU shell-menu for `.txt`/`.docx`/`.pdf` (no admin), places shortcuts, optional desktop icon.
- Version bump constant `config.py` `VERSION = "1.0.2"`.

### Notes
- Dynamic per-language menu flyout (`core/registry.py`) still requires running the Settings app after new language packs install — the installer only registers the base "Translate with TinyTranslate" entry.

---

## [1.0.1] — 2026-03-23

### Added
- `core/registry.py` — rebuilds context menu from installed packs via `winreg`; called automatically after every language download so new languages appear in the flyout instantly
- Auto-install language model on first use — no error, just downloads and continues
- "Add more languages..." item at bottom of context menu flyout opens Settings
- Language search autocomplete in Settings (50+ languages, filters by name or code)

### Changed
- Context menu flyout is now dynamic — reflects installed packs, not a hardcoded list
- Settings UI simplified: full language names in dropdowns, single contextual "Download pack" button replaces the separate install section
- `LANGUAGES` dict moved to `config.py` as single source of truth
- `_register.ps1` now delegates to `core/registry.py` instead of duplicating logic
- Version bump to 1.0.1

---

## [1.0.0] — 2026-03-22

### Added
- Right-click context menu for `.txt`, `.docx`, `.pdf` files
- Offline translation via Argos Translate (no API key, no cloud)
- Progress window with Catppuccin Mocha theme
- Settings GUI — change source/target language, install new language packs
- Desktop and Start Menu shortcuts to Settings
- `install.ps1` — one-command setup, no admin required (HKCU registry)
- `uninstall.ps1` — clean removal of context menu and shortcuts
- `download_model.py` — CLI tool for adding language packs
- Chunked translation for large files (configurable chunk size)
- Error log at `error.log` for debugging
- Supports 20+ language pairs via Argos Translate package index
