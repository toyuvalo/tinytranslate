"""Backend choice, config defaults, version consistency and the context-menu flyout."""
import re
from pathlib import Path

import pytest

import config
from core import backend
from core import translator_hymt as hy

ROOT = Path(__file__).resolve().parent.parent


# ── get_backend ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("cfg,want", [
    ({}, "argos"),
    ({"backend": "argos"}, "argos"),
    ({"backend": "hymt"}, "hymt"),
    ({"backend": " HYMT "}, "hymt"),
    ({"backend": "nonsense"}, "argos"),
    ({"backend": None}, "argos"),
    ({"backend": ""}, "argos"),
])
def test_get_backend(cfg, want):
    assert backend.get_backend(cfg) == want


# ── dispatch ─────────────────────────────────────────────────────────────────

def test_translate_dispatches_to_hymt_with_terminology(monkeypatch):
    calls = {}

    def fake_hy(text, src, tgt, chunk, on_progress, terminology=None, cfg=None):
        calls["hy"] = (text, src, tgt, chunk, terminology)
        return "HY"
    monkeypatch.setattr(hy, "translate", fake_hy)
    import core.translator as tr
    monkeypatch.setattr(tr, "translate", lambda *a, **k: calls.setdefault("argos", True) and "AR")
    cfg = {"backend": "hymt", "chunk_size": 700, "terminology": {"a": "b"}}
    assert backend.translate("hello", cfg, "en", "fr") == "HY"
    assert calls["hy"] == ("hello", "en", "fr", 700, {"a": "b"})
    assert "argos" not in calls


def test_translate_defaults_to_argos(monkeypatch):
    import core.translator as tr
    calls = {}
    monkeypatch.setattr(tr, "translate", lambda text, s, t, chunk, prog: calls.update(a=(text, s, t, chunk)) or "AR")
    monkeypatch.setattr(hy, "translate", lambda *a, **k: pytest.fail("hymt must not run"))
    assert backend.translate("hello", {"chunk_size": 900}, "en", "es") == "AR"
    assert calls["a"] == ("hello", "en", "es", 900)


def test_is_ready_dispatch(monkeypatch):
    import core.translator as tr
    monkeypatch.setattr(tr, "is_pack_installed", lambda s, t: (s, t) == ("en", "fr"))
    monkeypatch.setattr(hy, "is_ready", lambda cfg: True)
    assert backend.is_ready({}, "en", "fr") is True
    assert backend.is_ready({}, "en", "de") is False
    assert backend.is_ready({"backend": "hymt"}, "en", "de") is True


def test_prepare_hymt_installs_engine_then_downloads_model(monkeypatch):
    order = []
    monkeypatch.setattr(hy, "engine_installed", lambda: False)
    monkeypatch.setattr(hy, "is_model_installed", lambda: False)
    monkeypatch.setattr(hy, "install_engine", lambda: order.append("engine"))
    monkeypatch.setattr(hy, "download_model", lambda cb=None: (order.append("model"), cb and cb(50, 100)))
    msgs = []
    backend.prepare({"backend": "hymt"}, "en", "fr", msgs.append)
    assert order == ["engine", "model"]
    assert any("~1.35 GB" in m for m in msgs)
    assert "Downloading Hy-MT3 model... 50%" in msgs


def test_prepare_hymt_does_nothing_with_an_endpoint(monkeypatch):
    monkeypatch.setattr(hy, "install_engine", lambda: pytest.fail("no install"))
    monkeypatch.setattr(hy, "download_model", lambda cb=None: pytest.fail("no download"))
    backend.prepare({"backend": "hymt", "hymt_endpoint": "http://127.0.0.1:1"}, "en", "fr", lambda m: None)


def test_prepare_argos_installs_the_pack(monkeypatch):
    import core.translator as tr
    got = []
    monkeypatch.setattr(tr, "install_language_pack", lambda s, t: got.append((s, t)))
    msgs = []
    backend.prepare({}, "en", "fr", msgs.append)
    assert got == [("en", "fr")] and "~100 MB" in msgs[0]


# ── config ───────────────────────────────────────────────────────────────────

def test_defaults_keep_argos_and_add_hymt_keys():
    assert config.DEFAULTS["backend"] == "argos"
    assert config.DEFAULTS["terminology"] == {}
    assert config.DEFAULTS["hymt_endpoint"] == ""
    assert config.DEFAULTS["chunk_size"] == 1500


def test_old_config_files_get_the_new_keys_without_sharing_state(monkeypatch, tmp_path):
    p = tmp_path / "config.json"
    p.write_text('{"source_lang": "en", "target_lang": "he", "chunk_size": 1500}', encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATH", str(p))
    cfg = config.load_config()
    assert cfg["backend"] == "argos" and cfg["target_lang"] == "he"
    cfg["terminology"]["x"] = "y"
    assert config.DEFAULTS["terminology"] == {}
    assert config.load_config()["terminology"] == {}


def test_every_language_in_the_app_has_a_prompt_name():
    for code in config.LANGUAGES:
        assert hy.supports(code)
        assert hy.language_name(code)


# ── version locations ────────────────────────────────────────────────────────

def test_version_is_the_same_in_every_location():
    v = config.VERSION
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    top = re.search(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.M).group(1)
    iss = (ROOT / "installer" / "tinytranslate.iss").read_text(encoding="utf-8")
    iss_ver = re.search(r'#define MyAppVersion "([^"]+)"', iss).group(1)
    iss_hint = re.search(r"/DMyAppVersion=(\S+)", iss).group(1)
    doc = (ROOT / "tinytranslate.py").read_text(encoding="utf-8")
    doc_ver = re.search(r"^TinyTranslate v(\S+)", doc, re.M).group(1)
    assert {top, iss_ver, iss_hint, doc_ver} == {v}


# ── context-menu flyout ──────────────────────────────────────────────────────

def test_flyout_adds_common_targets_only_when_hymt_is_ready(monkeypatch):
    pytest.importorskip("winreg")
    import core.registry as reg
    import core.translator as tr
    monkeypatch.setattr(tr, "list_installed_pairs", lambda: [("en", "fr")])
    monkeypatch.setattr(config, "load_config", lambda: {"backend": "hymt"})
    monkeypatch.setattr(hy, "is_ready", lambda cfg: True)
    codes = {c for c, _ in reg._installed_targets("en")}
    assert {"fr", "es", "he", "de"} <= codes and "en" not in codes
    monkeypatch.setattr(hy, "is_ready", lambda cfg: False)
    assert {c for c, _ in reg._installed_targets("en")} == {"fr"}
    monkeypatch.setattr(config, "load_config", lambda: {"backend": "argos"})
    monkeypatch.setattr(hy, "is_ready", lambda cfg: True)
    assert {c for c, _ in reg._installed_targets("en")} == {"fr"}


def test_flyout_never_offers_the_source_language_as_a_target(monkeypatch):
    pytest.importorskip("winreg")
    import core.registry as reg
    import core.translator as tr
    monkeypatch.setattr(tr, "list_installed_pairs", lambda: [])
    monkeypatch.setattr(config, "load_config", lambda: {"backend": "hymt"})
    monkeypatch.setattr(hy, "is_ready", lambda cfg: True)
    codes = {c for c, _ in reg._installed_targets("fr")}
    assert "fr" not in codes and "es" in codes


def test_flyout_survives_a_broken_optional_engine(monkeypatch):
    pytest.importorskip("winreg")
    import core.registry as reg
    import core.translator as tr
    monkeypatch.setattr(tr, "list_installed_pairs", lambda: [("en", "fr")])
    monkeypatch.setattr(config, "load_config", lambda: {"backend": "hymt"})

    def boom(cfg):
        raise OSError("disk gone")
    monkeypatch.setattr(hy, "is_ready", boom)
    assert [c for c, _ in reg._installed_targets("en")] == ["fr"]
