# TinyTranslate

Right-click any `.txt`, `.docx`, or `.pdf` → pick a language → translated offline → saved as `filename_FR.txt`. No API key. No cloud. Uses [Argos Translate](https://github.com/argosopentech/argos-translate) local models. Language packs auto-download on first use.

## Screenshots

**Right-click any document in Explorer:**

![Context Menu](screenshots/context_menu.png)

**Translation progress window:**

![Progress](screenshots/progress.png)

**Settings — change language, install new packs:**

![Settings](screenshots/settings.png)

## How it works

1. Right-click any `.txt`, `.docx`, or `.pdf` → **"Translate with TinyTranslate"** → pick a language
2. If the language pack isn't downloaded yet, it downloads automatically (~100 MB, one-time)
3. A progress window shows translation status — no console, no flash
4. Output saved in the same folder — `report.txt` → `report_FR.txt`
5. **Add more languages** from the bottom of the flyout or the Settings window

## Install

### Option A — one-click installer (recommended)

Download `TinyTranslate-Setup.exe` from the [latest release](https://github.com/toyuvalo/tinytranslate/releases/latest) and run it. Registers the right-click menu, creates shortcuts, no admin needed, no Python required.

### Option B — from source

```powershell
git clone https://github.com/toyuvalo/tinytranslate.git
cd tinytranslate
powershell -ExecutionPolicy Bypass -File install.ps1
```

The installer will:
- Create a Python virtual environment (`.venv`)
- Install all dependencies
- Download the EN→FR language pack (~100 MB, one-time)
- Generate the app icon
- Register the right-click menu under HKCU **(no admin required)**
- Create Desktop and Start Menu shortcuts to the Settings window

**Total disk footprint: ~150 MB** (language pack + venv)

## Requirements

- Windows 10 / 11
- Python 3.8+
- Internet for first-time model download, **offline forever after**

## Config

`config.json` is created from the example on first install (gitignored — never committed):

| Key | Default | Description |
|---|---|---|
| `source_lang` | `"en"` | Source language code |
| `target_lang` | `"fr"` | Target language code |
| `chunk_size` | `1500` | Characters per translation chunk (lower = more progress updates) |
| `backend` | `"argos"` | `"argos"` (default) or `"hymt"` (optional, see below) |
| `terminology` | `{}` | Hy-MT3 only. `{"source term": "required translation"}` |
| `hymt_endpoint` | `""` | Hy-MT3 only. A local OpenAI-compatible server, for example `http://127.0.0.1:11434` (Ollama) |
| `hymt_endpoint_model` | `""` | Hy-MT3 only. The model name that server uses |

Change these from **TinyTranslate Settings** (Desktop shortcut) or edit `config.json` directly.

## Optional: Hy-MT3 engine (better quality, slower)

Argos is fast and small, but its output is basic. For contracts, letters and manuals you can switch to **Hy-MT3 1.8B**, a translation model from Tencent (Apache-2.0). It runs fully offline on your CPU and handles 100+ languages with one model, so there is no per-pair pack.

| | Argos (default) | Hy-MT3 1.8B (optional) |
|---|---|---|
| Download | ~100 MB per language pair | ~1.35 GB once, any pair |
| Speed on a laptop CPU (6 cores) | about 4 s per page | about 48 s per page |
| Terminology control | no | yes |
| Needs | nothing extra | `llama-cpp-python` (wheel only, no compiler) |

**Turn it on:** open Settings, set *Translation engine* to Hy-MT3 and press *Install Hy-MT3*. This installs the engine and downloads the model from [Tencent's Hugging Face repo](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF) at a pinned revision, and checks it against a pinned SHA-256 before use. Or edit `config.json`: `"backend": "hymt"`. Switch back to Argos at any time; nothing else changes.

**Manual install (from source):**

```powershell
.venv\Scripts\python.exe -m pip install --only-binary=llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu -r requirements-hymt.txt
```

**Terminology:** add your own terms to `config.json`. Only the terms found in a chunk are sent with it.

```json
"terminology": { "Site Report": "Rapport de chantier", "Quick Sync": "Quick Sync" }
```

**Use Ollama or llama-server instead:** run Hy-MT3 there, then set `"hymt_endpoint": "http://127.0.0.1:11434"` and `"hymt_endpoint_model"` to the model name. No engine install or model download happens in TinyTranslate. The document text is sent to that address, so keep it on your own PC (`127.0.0.1`) or a machine you trust.

**Speed is the cost.** One page is about 500 words. Measured on a Ryzen laptop CPU (6 cores, no GPU): Argos about 4 s per page, Hy-MT3 about 48 s per page (a one-page letter takes under a minute; a 20-page contract takes about 16 minutes). Quality is clearly better on contracts, letters and manuals. The progress window shows each chunk as it finishes.

**Windows Smart App Control.** With Smart App Control on, Windows can block the unsigned `llama.dll` that `llama-cpp-python` loads (`WinError 4551`: "An Application Control policy has blocked this file"). TinyTranslate does not bypass this. If you see that error, use the Ollama route instead; Ollama ships signed binaries. Import the model once with the Modelfile in `bench/ollama/Modelfile` (edit its `FROM` path), then set `hymt_endpoint` as above.

**Notes**

- The packaged `.exe` installer does not include the Hy-MT3 engine. Install from source, or use `hymt_endpoint`.
- Model files live in `%LOCALAPPDATA%\TinyTranslate\models`. Delete that folder to remove the model.
- Hy-MT3 is an LLM. It can add or drop words on hard text, and text inside a document can steer it. Argos can too, but less often. Check important translations.
- Model: [Hy-MT3](https://github.com/Tencent-Hunyuan/Hy-MT3) by Tencent, Apache-2.0, not redistributed here (it downloads straight from Tencent).
- To measure speed on your own CPU: `python bench/hymt_bench.py run hymt --out bench/out/hymt.json` (see `bench/hymt_bench.py`).

## Supported languages

Any pair available in the [Argos Translate package index](https://github.com/argosopentech/argos-translate#supported-languages). Common pairs:

| Code | Language | Code | Language |
|------|----------|------|----------|
| `en` | English  | `de` | German   |
| `fr` | French   | `it` | Italian  |
| `es` | Spanish  | `pt` | Portuguese |
| `ru` | Russian  | `zh` | Chinese  |
| `ja` | Japanese | `ko` | Korean   |
| `ar` | Arabic   | `nl` | Dutch    |
| `pl` | Polish   | `tr` | Turkish  |

Install additional packs from the Settings window (Downloads button) or manually:

```powershell
.venv\Scripts\python.exe download_model.py en de
```

## Output format

| Input | Output |
|---|---|
| `report.txt` | `report_FR.txt` |
| `contract.docx` | `contract_FR.txt` |
| `user_manual.pdf` | `user_manual_FR.txt` |

Output is always plain UTF-8 text. Docx formatting is not preserved (text content only).

> **PDF note:** Image-only / scanned PDFs cannot be extracted. A text layer is required.

## Disk usage

| Component | Size |
|---|---|
| Python venv (deps) | ~50 MB |
| EN→FR language pack | ~100 MB |
| Each additional language pair | ~100 MB |
| Hy-MT3 model (optional) | ~1.35 GB, once, any pair |
| `llama-cpp-python` (optional) | ~30 MB |

## Project Structure

| File | Description |
|---|---|
| `tinytranslate.py` | Main translation entrypoint (invoked by the right-click menu) |
| `tinytranslate.ps1` | PowerShell wrapper launched by the shell registration |
| `config.py` | Config loader / writer (reads `config.json`) |
| `install.ps1` / `uninstall.ps1` | Shell-menu registration scripts (HKCU, no admin) |
| `download_model.py` | Manual Argos language-pack download helper |
| `core/translator_hymt.py` | Optional Hy-MT3 engine: prompts, terminology, chunking, model download |
| `core/backend.py` | Picks Argos or Hy-MT3 from `config.json` |
| `bench/` | Sample documents and the Argos vs Hy-MT3 bench script |
| `tests/` | `pytest` tests (`pip install -r requirements-dev.txt`, then `pytest`) |
| `config.json` | User settings (source/target language, chunk size) — gitignored |
| `.venv/` | Python virtual environment (created by installer) |

## Uninstall

```powershell
powershell -ExecutionPolicy Bypass -File uninstall.ps1
```

Removes the context menu entries and shortcuts. Your `.venv` and `config.json` are left intact.
Delete the `TinyTranslate` folder to remove everything.
Language model files remain at `%LOCALAPPDATA%\argos-translate` — delete that folder manually to free the space.
