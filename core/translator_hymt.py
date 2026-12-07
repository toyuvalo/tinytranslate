"""
TinyTranslate optional backend: Tencent Hy-MT3 1.8B (translation LLM, fully offline).

Off by default. Turn it on with ``"backend": "hymt"`` in config.json or in Settings.

* Model:    tencent/Hy-MT3-1.8B-GGUF, file Hy-MT3-1.8B-Q4_K_M.gguf (~1.35 GB), Apache-2.0.
* Runtime:  llama-cpp-python (optional, see requirements-hymt.txt), or any local
            OpenAI-compatible server (Ollama, llama-server) via ``hymt_endpoint``.
* Prompts:  the English templates from the model card, including the terminology form.

Nothing here is imported unless the "hymt" backend is selected, so the Argos path keeps its
light footprint. The model file is downloaded once, from Tencent's Hugging Face repo at a pinned
revision, and checked against a pinned SHA-256 before it is used.
"""
import hashlib
import importlib.util
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from core.translator import _split_chunks

# ── Pinned model ──────────────────────────────────────────────────────────────
MODEL_REPO = "tencent/Hy-MT3-1.8B-GGUF"
MODEL_REVISION = "02969629feae5b30a9c084179517a5de188f8862"
MODEL_FILE = "Hy-MT3-1.8B-Q4_K_M.gguf"
MODEL_SIZE = 1348432160
MODEL_SHA256 = "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942"
MODEL_URL = f"https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REVISION}/{MODEL_FILE}"
MODEL_LICENSE = "Apache-2.0"

# pip arguments for the optional runtime. Wheel-only: the project publishes prebuilt Windows
# wheels on its own CPU index, so nobody needs a C++ compiler.
ENGINE_PIP_ARGS = [
    "install", "--only-binary=llama-cpp-python",
    "--extra-index-url", "https://abetlen.github.io/llama-cpp-python/whl/cpu",
    "llama-cpp-python>=0.3.19,<0.4",
]

# Sampling values recommended by the model card for the 1.8B and 7B models.
SAMPLING = {"temperature": 0.7, "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05}
N_CTX = 4096
MAX_OUT_TOKENS = 2048

# The model card asks for full English language names in the prompt. config.LANGUAGES holds
# them, and every code in it is a language Hy-MT3 supports.
def language_name(code: str) -> str:
    from config import LANGUAGES
    return LANGUAGES.get(code) or code


def supports(code: str) -> bool:
    from config import LANGUAGES
    return code in LANGUAGES


# ── Model file ────────────────────────────────────────────────────────────────

def models_dir() -> Path:
    """Where the GGUF file lives. TINYTRANSLATE_MODELS_DIR overrides (tests, bench)."""
    override = os.environ.get("TINYTRANSLATE_MODELS_DIR")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "TinyTranslate" / "models"


def model_path() -> Path:
    return models_dir() / MODEL_FILE


def is_model_installed() -> bool:
    p = model_path()
    return p.is_file() and p.stat().st_size == MODEL_SIZE


def engine_installed() -> bool:
    """True when llama-cpp-python can be imported."""
    return importlib.util.find_spec("llama_cpp") is not None


def endpoint_configured(cfg: dict) -> bool:
    return bool(str(cfg.get("hymt_endpoint") or "").strip())


def is_ready(cfg: dict) -> bool:
    """True when a translation can start right now with no download or install."""
    if endpoint_configured(cfg):
        return True
    return engine_installed() and is_model_installed()


def download_model(
    on_progress: Optional[Callable[[int, int], None]] = None,
    url: str = MODEL_URL,
    dest: Optional[Path] = None,
    expected_sha256: str = MODEL_SHA256,
    expected_size: int = MODEL_SIZE,
) -> Path:
    """
    Download the GGUF once. Writes to a .part file, checks size and SHA-256, then renames.
    A wrong download is deleted and raises; the final file never holds unchecked bytes.
    """
    dest = Path(dest) if dest else model_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    if part.exists():
        part.unlink()

    scheme = urllib.parse.urlparse(url).scheme
    if scheme not in ("https", "http"):
        raise RuntimeError(f"Refusing to download from a non-http URL: {url!r}")
    sha = hashlib.sha256()
    done = 0
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "TinyTranslate"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(part, "wb") as out:  # nosec B310
            total = int(resp.headers.get("Content-Length") or expected_size)
            while True:
                block = resp.read(1024 * 1024)
                if not block:
                    break
                out.write(block)
                sha.update(block)
                done += len(block)
                if on_progress:
                    on_progress(done, total)
        if done != expected_size:
            raise RuntimeError(
                f"Model download is incomplete ({done} of {expected_size} bytes). Try again."
            )
        if sha.hexdigest() != expected_sha256:
            raise RuntimeError("Model download failed its SHA-256 check and was discarded.")
        os.replace(part, dest)
    except BaseException:
        if part.exists():
            part.unlink()
        raise
    return dest


def install_engine() -> None:
    """pip-install llama-cpp-python (wheel only). Not possible inside the packaged .exe."""
    import subprocess  # nosec B404 - fixed argument list, no shell
    import sys
    if getattr(sys, "frozen", False):
        raise RuntimeError(
            # Line 1 alone must say what to do: the Settings status label shows only line 1.
            "No Hy-MT3 engine in this build: set hymt_endpoint (see README).\n"
            "This packaged build cannot install it. Install TinyTranslate from source, or set "
            "hymt_endpoint in config.json to a local Ollama or llama-server that serves Hy-MT3."
        )
    proc = subprocess.run(  # nosec B603
        [sys.executable, "-m", "pip"] + ENGINE_PIP_ARGS,
        capture_output=True, text=True, timeout=1800,
    )
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-600:]
        raise RuntimeError(f"Could not install llama-cpp-python:\n{tail}")
    # The same process checks engine_installed() next; drop stale import-finder caches.
    importlib.invalidate_caches()


# ── Terminology + prompt ──────────────────────────────────────────────────────

def normalize_terminology(raw) -> List[Tuple[str, str]]:
    """
    Accept {"term": "translation"}, [["term", "translation"], ...] or ["term = translation"].
    Returns clean (source, target) pairs; anything malformed is skipped.
    """
    pairs: List[Tuple[str, str]] = []
    if isinstance(raw, dict):
        items = list(raw.items())
    elif isinstance(raw, (list, tuple)):
        items = []
        for it in raw:
            if isinstance(it, (list, tuple)) and len(it) == 2:
                items.append((it[0], it[1]))
            elif isinstance(it, str) and "=" in it:
                a, b = it.split("=", 1)
                items.append((a, b))
    else:
        return pairs
    for a, b in items:
        if isinstance(a, str) and isinstance(b, str) and a.strip() and b.strip():
            pairs.append((a.strip(), b.strip()))
    return pairs


def relevant_terms(chunk: str, terms: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Only the terms that occur in this chunk, so short chunks stay short."""
    low = chunk.lower()
    return [(a, b) for a, b in terms if a.lower() in low]


def build_prompt(chunk: str, target_name: str, terms: Optional[List[Tuple[str, str]]] = None) -> str:
    """The model card's English prompts: default, or the terminology form."""
    ask = (
        f"Translate the following text into {target_name}. Note that you must ONLY output "
        f"the translated result without any additional explanation:\n\n{chunk}"
    )
    if not terms:
        return ask
    lines = "\n".join(f"{a} translates to {b}" for a, b in terms)
    return f"Reference the following translations:\n{lines}\n\n{ask}"


# ── Chunking (adds a sentence-level fallback for oversize paragraphs) ─────────

_SENTENCE_END = re.compile(r"(?<=[.!?。！？؟])\s+")


def _hard_cut(text: str, max_size: int) -> List[str]:
    out = []
    while len(text) > max_size:
        cut = text.rfind(" ", 0, max_size)
        if cut < max_size // 2:
            cut = max_size
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        out.append(text)
    return out


def _split_line(line: str, max_size: int) -> List[str]:
    """Split one long line at sentence ends, then at spaces, never above max_size."""
    pieces: List[str] = []
    cur = ""
    for sent in _SENTENCE_END.split(line):
        for part in _hard_cut(sent, max_size) if len(sent) > max_size else [sent]:
            if cur and len(cur) + 1 + len(part) > max_size:
                pieces.append(cur)
                cur = part
            else:
                cur = f"{cur} {part}" if cur else part
    if cur:
        pieces.append(cur)
    return pieces


def _split_oversize(chunk: str, max_size: int) -> List[Tuple[str, str]]:
    """
    Split a chunk that is clearly too long (PDF pages arrive as one long paragraph).
    Returns [(text, separator_before)] with "" before the first piece.
    """
    if len(chunk) <= int(max_size * 1.25):
        return [(chunk, "")]
    units: List[Tuple[str, str]] = []
    for li, line in enumerate(chunk.split("\n")):
        line_sep = "\n" if li else ""
        if len(line) <= max_size:
            units.append((line, line_sep))
        else:
            for si, piece in enumerate(_split_line(line, max_size)):
                units.append((piece, line_sep if si == 0 else " "))
    groups: List[Tuple[str, str]] = []
    cur: Optional[str] = None
    cur_sep = ""
    for text, sep in units:
        if cur is None:
            cur, cur_sep = text, sep
        elif len(cur) + len(sep) + len(text) <= max_size:
            cur += sep + text
        else:
            groups.append((cur, cur_sep))
            cur, cur_sep = text, sep
    groups.append((cur or "", cur_sep))
    return groups


def chunk_text(text: str, max_size: int) -> List[Tuple[str, str]]:
    """Chunks as [(text, separator_before)]. Paragraph chunks use a blank line."""
    out: List[Tuple[str, str]] = []
    for chunk in _split_chunks(text, max_size):
        for i, (piece, sep) in enumerate(_split_oversize(chunk, max_size)):
            out.append((piece, "\n\n" if i == 0 else sep))
    return out


# ── Engines ───────────────────────────────────────────────────────────────────

class Completion:
    __slots__ = ("text", "truncated")

    def __init__(self, text: str, truncated: bool = False):
        self.text = text
        self.truncated = truncated


class LlamaCppEngine:
    """In-process GGUF inference through llama-cpp-python (CPU)."""

    def __init__(self, path: Path, n_ctx: int = N_CTX, n_threads: Optional[int] = None):
        from llama_cpp import Llama
        self._llm = Llama(
            model_path=str(path), n_ctx=n_ctx, n_threads=n_threads, verbose=False, seed=0,
        )

    def complete(self, prompt: str, max_tokens: int = MAX_OUT_TOKENS) -> Completion:
        out = self._llm.create_chat_completion(
            messages=[{"role": "user", "content": prompt}],
            max_tokens=max_tokens, temperature=SAMPLING["temperature"],
            top_p=SAMPLING["top_p"], top_k=SAMPLING["top_k"],
            repeat_penalty=SAMPLING["repeat_penalty"],
        )
        choice = out["choices"][0]
        return Completion(choice["message"]["content"], choice.get("finish_reason") == "length")


class HttpEngine:
    """A local OpenAI-compatible server (Ollama, llama-server) that serves Hy-MT3."""

    def __init__(self, endpoint: str, model: str = ""):
        parsed = urllib.parse.urlparse(endpoint.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise RuntimeError(f"hymt_endpoint must be an http(s) URL, got {endpoint!r}")
        self._url = endpoint.strip().rstrip("/") + "/v1/chat/completions"
        self._model = model or "hy-mt3"

    def complete(self, prompt: str, max_tokens: int = MAX_OUT_TOKENS) -> Completion:
        body = json.dumps({
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens, "stream": False,
            "temperature": SAMPLING["temperature"], "top_p": SAMPLING["top_p"],
            "top_k": SAMPLING["top_k"], "repeat_penalty": SAMPLING["repeat_penalty"],
        }).encode("utf-8")
        req = urllib.request.Request(
            self._url, data=body,
            headers={"Content-Type": "application/json", "User-Agent": "TinyTranslate"},
        )
        with urllib.request.urlopen(req, timeout=900) as resp:  # nosec B310
            data = json.loads(resp.read().decode("utf-8"))
        choice = data["choices"][0]
        return Completion(choice["message"]["content"], choice.get("finish_reason") == "length")


def _import_llama_cpp():
    import llama_cpp
    return llama_cpp


def _engine_load_error(exc: Exception) -> str:
    text = str(exc)
    if "4551" in text or "Application Control" in text:
        return (
            "Windows (Smart App Control) blocked the Hy-MT3 engine file llama.dll.\n"
            "TinyTranslate does not bypass this. Use Ollama instead: import the model with "
            "bench/ollama/Modelfile and set hymt_endpoint in config.json (see the README), "
            "or switch the engine back to Argos in Settings."
        )
    return f"The Hy-MT3 engine could not be loaded: {text[:300]}\nSwitch the engine back to Argos in Settings."


def make_engine(cfg: dict):
    """Build the engine the config asks for. Raises RuntimeError with a plain next step."""
    if endpoint_configured(cfg):
        return HttpEngine(cfg["hymt_endpoint"], str(cfg.get("hymt_endpoint_model") or ""))
    if not engine_installed():
        raise RuntimeError(
            "The Hy-MT3 engine (llama-cpp-python) is not installed.\n"
            "Open TinyTranslate Settings and press 'Install Hy-MT3', or switch the engine "
            "back to Argos."
        )
    if not is_model_installed():
        raise RuntimeError(
            "The Hy-MT3 model is not downloaded.\n"
            "Open TinyTranslate Settings and press 'Install Hy-MT3'."
        )
    try:
        _import_llama_cpp()
    except (ImportError, OSError, RuntimeError) as exc:
        raise RuntimeError(_engine_load_error(exc)) from exc
    return LlamaCppEngine(model_path())


# ── Translate ─────────────────────────────────────────────────────────────────

def _translate_piece(engine, piece: str, target_name: str, terms, depth: int = 0) -> str:
    if not piece.strip():
        return piece
    prompt = build_prompt(piece, target_name, relevant_terms(piece, terms) if terms else None)
    result = engine.complete(prompt)
    if result.truncated and depth < 3 and len(piece) > 200:
        # The reply hit the token limit: split the input in two and translate each half.
        halves = _split_oversize(piece, max(100, len(piece) // 2))
        if len(halves) > 1:
            return "".join(
                sep + _translate_piece(engine, part, target_name, terms, depth + 1)
                for part, sep in halves
            )
    return result.text.strip()


def translate(
    text: str,
    from_code: str,
    to_code: str,
    chunk_size: int = 1500,
    on_progress: Optional[Callable[[int, int], None]] = None,
    terminology=None,
    engine=None,
    cfg: Optional[Dict] = None,
) -> str:
    """Translate text with Hy-MT3. Calls on_progress(chunk_num, total) before each chunk."""
    if not supports(to_code):
        raise RuntimeError(f"Hy-MT3 has no language entry for '{to_code}'.")
    if engine is None:
        engine = make_engine(cfg or {})
    terms = normalize_terminology(terminology)
    target_name = language_name(to_code)
    text = text.replace("\r\n", "\n").replace("\r", "\n")   # blank lines must be "\n\n"
    chunks = chunk_text(text, chunk_size)
    out: List[str] = []
    for i, (piece, sep) in enumerate(chunks):
        if on_progress:
            on_progress(i + 1, len(chunks))
        translated = _translate_piece(engine, piece, target_name, terms)
        out.append(translated if i == 0 else sep + translated)
    return "".join(out)
