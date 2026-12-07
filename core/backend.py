"""
Picks the translation engine from config.json ("backend": "argos" | "hymt").

Argos stays the default. An unknown or missing value means Argos, so a typo in config.json
never breaks the right-click menu.
"""
from typing import Callable, Optional

BACKENDS = ("argos", "hymt")
DEFAULT_BACKEND = "argos"


def get_backend(cfg: dict) -> str:
    value = str(cfg.get("backend") or DEFAULT_BACKEND).strip().lower()
    return value if value in BACKENDS else DEFAULT_BACKEND


def is_ready(cfg: dict, src: str, tgt: str) -> bool:
    """True when translation can start now, with no download or install step."""
    if get_backend(cfg) == "hymt":
        from core import translator_hymt as hy
        return hy.is_ready(cfg)
    from core.translator import is_pack_installed
    return is_pack_installed(src, tgt)


def prepare(cfg: dict, src: str, tgt: str, on_status: Callable[[str], None]) -> None:
    """Do the one-time download or install the chosen engine needs."""
    if get_backend(cfg) == "hymt":
        from core import translator_hymt as hy
        if hy.endpoint_configured(cfg):
            return
        if not hy.engine_installed():
            on_status("Installing the Hy-MT3 engine (one-time)...")
            hy.install_engine()
        if not hy.is_model_installed():
            on_status(f"Downloading Hy-MT3 model (~{hy.MODEL_SIZE / 1e9:.2f} GB, one-time)...")
            last = [-1]

            def _p(done, total):
                pct = int(done * 100 / total) if total else 0
                if pct != last[0]:
                    last[0] = pct
                    on_status(f"Downloading Hy-MT3 model... {pct}%")
            hy.download_model(_p)
        return
    from core.translator import install_language_pack
    on_status(f"Downloading {src.upper()} -> {tgt.upper()} model (~100 MB)...")
    install_language_pack(src, tgt)


def translate(
    text: str,
    cfg: dict,
    src: str,
    tgt: str,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> str:
    chunk_size = cfg.get("chunk_size", 1500)
    if get_backend(cfg) == "hymt":
        from core import translator_hymt as hy
        return hy.translate(
            text, src, tgt, chunk_size, on_progress,
            terminology=cfg.get("terminology"), cfg=cfg,
        )
    from core.translator import translate as argos_translate
    return argos_translate(text, src, tgt, chunk_size, on_progress)
