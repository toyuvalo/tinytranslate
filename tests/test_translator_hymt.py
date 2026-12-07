"""Tests for the optional Hy-MT3 backend. No model file and no llama-cpp-python needed."""
import hashlib
import http.server
import json
import threading

import pytest

from core import translator_hymt as hy


class FakeEngine:
    """Records every prompt. Replies "T:<first 12 chars of the source text>"."""

    def __init__(self, truncate_over=None):
        self.prompts = []
        self.truncate_over = truncate_over

    def complete(self, prompt, max_tokens=2048):
        self.prompts.append(prompt)
        body = prompt.split("\n\n")[-1] if "\n\n" in prompt else prompt
        text = "T:" + body[:12]
        truncated = bool(self.truncate_over and len(prompt) > self.truncate_over)
        return hy.Completion(text, truncated)


def _serve(handler_cls):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


def _file_server(payload: bytes):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *a):
            pass
    return _serve(H)


# ── prompt ───────────────────────────────────────────────────────────────────

def test_default_prompt_uses_model_card_wording():
    p = hy.build_prompt("Hello there.", "French")
    assert p.startswith("Translate the following text into French.")
    assert "ONLY output the translated result without any additional explanation" in p
    assert p.endswith("\n\nHello there.")
    assert "Reference the following translations" not in p


def test_terminology_prompt_lists_terms_before_the_request():
    p = hy.build_prompt("Open the Site Report.", "French",
                        [("Site Report", "Rapport de chantier"), ("Quick Sync", "Quick Sync")])
    assert p.startswith("Reference the following translations:\n")
    assert "Site Report translates to Rapport de chantier\n" in p
    assert "Quick Sync translates to Quick Sync\n" in p
    assert p.index("translates to") < p.index("Translate the following text into French")
    assert p.endswith("\n\nOpen the Site Report.")


def test_language_names():
    assert hy.language_name("fr") == "French"
    assert hy.language_name("he") == "Hebrew"
    assert hy.language_name("nb") == "Norwegian"
    assert hy.language_name("zh") == "Chinese"


# ── terminology ──────────────────────────────────────────────────────────────

def test_normalize_terminology_accepts_three_shapes():
    want = [("a", "b"), ("c", "d")]
    assert hy.normalize_terminology({"a": "b", "c": "d"}) == want
    assert hy.normalize_terminology([["a", "b"], ["c", "d"]]) == want
    assert hy.normalize_terminology(["a = b", "c=d"]) == want


def test_normalize_terminology_skips_junk():
    raw = {"": "x", "a": "", "ok": "fine", 5: "x", "n": None}
    assert hy.normalize_terminology(raw) == [("ok", "fine")]
    assert hy.normalize_terminology(None) == []
    assert hy.normalize_terminology("a=b") == []
    assert hy.normalize_terminology([["only-one"], 7, "no equals"]) == []


def test_relevant_terms_matches_case_insensitively_and_drops_others():
    terms = [("Site Report", "R"), ("Crew Calendar", "C")]
    assert hy.relevant_terms("open the site report now", terms) == [("Site Report", "R")]
    assert hy.relevant_terms("nothing here", terms) == []


def test_translate_sends_only_terms_found_in_each_chunk():
    eng = FakeEngine()
    text = "Open the Site Report.\n\n" + ("filler words " * 20) + "\n\nThe Crew Calendar is new."
    hy.translate(text, "en", "fr", chunk_size=40, engine=eng,
                 terminology={"Site Report": "Rapport", "Crew Calendar": "Calendrier"})
    with_site = [p for p in eng.prompts if "Open the Site Report" in p]
    with_crew = [p for p in eng.prompts if "The Crew Calendar is new" in p]
    filler = [p for p in eng.prompts if "filler words" in p]
    assert len(with_site) == 1 and "Site Report translates to Rapport" in with_site[0]
    assert "Crew Calendar translates to" not in with_site[0]
    assert len(with_crew) == 1 and "Crew Calendar translates to Calendrier" in with_crew[0]
    assert filler and all("translates to" not in p for p in filler)


# ── chunking + translate ─────────────────────────────────────────────────────

def test_translate_chunks_at_chunk_size_and_joins_with_blank_lines():
    eng = FakeEngine()
    paras = [f"Paragraph number {i} " + "x" * 80 for i in range(6)]
    out = hy.translate("\n\n".join(paras), "en", "es", chunk_size=250, engine=eng)
    assert len(eng.prompts) == 3                     # two paragraphs per chunk
    assert all("Translate the following text into Spanish." in p for p in eng.prompts)
    assert out.count("\n\n") == 2
    assert len(out.split("\n\n")) == 3


def test_translate_reports_progress_for_every_chunk():
    eng = FakeEngine()
    seen = []
    hy.translate("a\n\nb\n\nc", "en", "fr", chunk_size=1, engine=eng,
                 on_progress=lambda i, n: seen.append((i, n)))
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_one_huge_paragraph_is_split_on_sentences():
    sentence = "This is a sentence of moderate length that ends cleanly. "
    page = sentence * 60                              # one paragraph, ~3400 chars, no blank line
    eng = FakeEngine()
    hy.translate(page.strip(), "en", "fr", chunk_size=1000, engine=eng)
    assert len(eng.prompts) >= 4
    for p in eng.prompts:
        body = p.split("\n\n", 1)[1]
        assert len(body) <= 1000
        assert body.endswith(".")                     # never cut mid-sentence


def test_oversize_split_keeps_every_word():
    words = [f"w{i}" for i in range(900)]
    text = " ".join(words)
    pieces = hy.chunk_text(text, 500)
    assert len(pieces) > 1
    rebuilt = "".join(sep + t if i else t for i, (t, sep) in enumerate(pieces))
    assert rebuilt.split() == words
    assert all(len(t) <= 500 for t, _ in pieces)


def test_slightly_oversize_chunk_is_not_split():
    text = "a" * 520
    assert hy.chunk_text(text, 500) == [(text, "\n\n")]


def test_truncated_reply_retries_in_halves():
    sent = "A fairly ordinary sentence for the test. "
    text = (sent * 20).strip()                        # ~800 chars, one paragraph
    eng = FakeEngine(truncate_over=600)               # the full-size prompt "truncates"
    out = hy.translate(text, "en", "fr", chunk_size=2000, engine=eng)
    assert len(eng.prompts) >= 3                      # 1 full + halves
    assert out.count("T:") >= 2


def test_windows_line_endings_still_split_into_paragraph_chunks():
    eng = FakeEngine()
    out = hy.translate("First paragraph here.\r\n\r\nSecond paragraph here.", "en", "fr",
                       chunk_size=25, engine=eng)
    assert len(eng.prompts) == 2
    assert "\r" not in "".join(eng.prompts)
    assert out.count("\n\n") == 1


def test_empty_piece_is_not_sent_to_the_model():
    eng = FakeEngine()
    assert hy.translate("   ", "en", "fr", engine=eng) == "   "
    assert eng.prompts == []


def test_unknown_target_language_is_rejected():
    with pytest.raises(RuntimeError, match="no language entry"):
        hy.translate("hi", "en", "xx", engine=FakeEngine())


# ── model file + download ────────────────────────────────────────────────────

def test_model_url_is_pinned_to_tencent_and_a_revision():
    assert hy.MODEL_URL.startswith("https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/")
    assert hy.MODEL_REVISION in hy.MODEL_URL
    assert len(hy.MODEL_SHA256) == 64
    assert hy.MODEL_URL.endswith(hy.MODEL_FILE)


def test_models_dir_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("TINYTRANSLATE_MODELS_DIR", str(tmp_path))
    assert hy.model_path() == tmp_path / hy.MODEL_FILE


def test_is_model_installed_checks_exact_size(monkeypatch, tmp_path):
    monkeypatch.setenv("TINYTRANSLATE_MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(hy, "MODEL_SIZE", 10)
    assert not hy.is_model_installed()
    (tmp_path / hy.MODEL_FILE).write_bytes(b"123")
    assert not hy.is_model_installed()
    (tmp_path / hy.MODEL_FILE).write_bytes(b"0123456789")
    assert hy.is_model_installed()


def test_download_good_file_is_verified_and_moved_into_place(tmp_path):
    payload = b"fake gguf bytes" * 1000
    srv = _file_server(payload)
    try:
        seen = []
        dest = tmp_path / "m" / "model.gguf"
        out = hy.download_model(
            on_progress=lambda d, t: seen.append((d, t)),
            url=f"http://127.0.0.1:{srv.server_port}/model.gguf", dest=dest,
            expected_sha256=hashlib.sha256(payload).hexdigest(), expected_size=len(payload))
    finally:
        srv.shutdown()
    assert out == dest and dest.read_bytes() == payload
    assert not (tmp_path / "m" / "model.gguf.part").exists()
    assert seen and seen[-1] == (len(payload), len(payload))


def test_download_with_wrong_hash_is_discarded(tmp_path):
    payload = b"tampered bytes" * 500
    srv = _file_server(payload)
    dest = tmp_path / "model.gguf"
    try:
        with pytest.raises(RuntimeError, match="SHA-256"):
            hy.download_model(url=f"http://127.0.0.1:{srv.server_port}/m", dest=dest,
                              expected_sha256="0" * 64, expected_size=len(payload))
    finally:
        srv.shutdown()
    assert not dest.exists()
    assert not (tmp_path / "model.gguf.part").exists()


def test_download_with_wrong_size_is_discarded(tmp_path):
    payload = b"short" * 10
    srv = _file_server(payload)
    dest = tmp_path / "model.gguf"
    try:
        with pytest.raises(RuntimeError, match="incomplete"):
            hy.download_model(url=f"http://127.0.0.1:{srv.server_port}/m", dest=dest,
                              expected_sha256=hashlib.sha256(payload).hexdigest(),
                              expected_size=len(payload) + 1)
    finally:
        srv.shutdown()
    assert not dest.exists() and not (tmp_path / "model.gguf.part").exists()


def test_download_refuses_non_http_urls(tmp_path):
    with pytest.raises(RuntimeError, match="non-http"):
        hy.download_model(url="file:///etc/passwd", dest=tmp_path / "x.gguf")


def test_existing_file_survives_a_failed_download(tmp_path):
    dest = tmp_path / "model.gguf"
    dest.write_bytes(b"good old model")
    payload = b"bad" * 100
    srv = _file_server(payload)
    try:
        with pytest.raises(RuntimeError):
            hy.download_model(url=f"http://127.0.0.1:{srv.server_port}/m", dest=dest,
                              expected_sha256="1" * 64, expected_size=len(payload))
    finally:
        srv.shutdown()
    assert dest.read_bytes() == b"good old model"


# ── engines ──────────────────────────────────────────────────────────────────

def test_make_engine_says_what_is_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("TINYTRANSLATE_MODELS_DIR", str(tmp_path))
    monkeypatch.setattr(hy, "engine_installed", lambda: False)
    with pytest.raises(RuntimeError, match="engine .*not installed"):
        hy.make_engine({})
    monkeypatch.setattr(hy, "engine_installed", lambda: True)
    with pytest.raises(RuntimeError, match="model is not downloaded"):
        hy.make_engine({})


def test_blocked_engine_dll_gives_a_plain_message_with_the_ollama_route(monkeypatch):
    monkeypatch.setattr(hy, "engine_installed", lambda: True)
    monkeypatch.setattr(hy, "is_model_installed", lambda: True)

    def blocked():
        raise RuntimeError("Failed to load shared library 'llama.dll': [WinError 4551] "
                           "An Application Control policy has blocked this file")
    monkeypatch.setattr(hy, "_import_llama_cpp", blocked)
    with pytest.raises(RuntimeError) as err:
        hy.make_engine({})
    msg = str(err.value)
    assert "Smart App Control" in msg and "hymt_endpoint" in msg and "Argos" in msg
    assert "Traceback" not in msg


def test_other_engine_load_failures_also_get_a_plain_message(monkeypatch):
    monkeypatch.setattr(hy, "engine_installed", lambda: True)
    monkeypatch.setattr(hy, "is_model_installed", lambda: True)

    def broken():
        raise ImportError("DLL load failed while importing llama_cpp")
    monkeypatch.setattr(hy, "_import_llama_cpp", broken)
    with pytest.raises(RuntimeError, match="could not be loaded"):
        hy.make_engine({})


def test_is_ready_needs_engine_and_model_unless_an_endpoint_is_set(monkeypatch):
    monkeypatch.setattr(hy, "engine_installed", lambda: True)
    monkeypatch.setattr(hy, "is_model_installed", lambda: False)
    assert not hy.is_ready({})
    assert hy.is_ready({"hymt_endpoint": "http://127.0.0.1:11434"})
    monkeypatch.setattr(hy, "is_model_installed", lambda: True)
    assert hy.is_ready({})
    monkeypatch.setattr(hy, "engine_installed", lambda: False)
    assert not hy.is_ready({})


def test_http_engine_posts_a_chat_request_and_reads_the_reply():
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got["path"] = self.path
            got["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            reply = json.dumps({"choices": [{"message": {"content": " Bonjour "},
                                             "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *a):
            pass
    srv = _serve(H)
    try:
        eng = hy.HttpEngine(f"http://127.0.0.1:{srv.server_port}/", "my-model")
        r = eng.complete("Translate the following text into French.\n\nHello")
    finally:
        srv.shutdown()
    assert got["path"] == "/v1/chat/completions"
    assert got["body"]["model"] == "my-model"
    assert got["body"]["messages"][0]["content"].endswith("Hello")
    assert got["body"]["top_k"] == 20 and got["body"]["repeat_penalty"] == 1.05
    assert got["body"]["top_p"] == 0.6 and got["body"]["temperature"] == 0.7
    assert r.text == " Bonjour " and r.truncated is False


def test_http_engine_flags_truncated_replies():
    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            reply = json.dumps({"choices": [{"message": {"content": "cut"},
                                             "finish_reason": "length"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *a):
            pass
    srv = _serve(H)
    try:
        r = hy.HttpEngine(f"http://127.0.0.1:{srv.server_port}").complete("x")
    finally:
        srv.shutdown()
    assert r.truncated is True


@pytest.mark.parametrize("bad", ["ftp://host/x", "file:///tmp/x", "localhost:11434", ""])
def test_http_engine_rejects_non_http_endpoints(bad):
    with pytest.raises(RuntimeError, match="http"):
        hy.HttpEngine(bad)


def test_translate_through_make_engine_uses_the_endpoint(monkeypatch):
    seen = {}

    class Stub:
        def __init__(self, endpoint, model=""):
            seen["endpoint"], seen["model"] = endpoint, model

        def complete(self, prompt, max_tokens=2048):
            return hy.Completion("ok")
    monkeypatch.setattr(hy, "HttpEngine", Stub)
    out = hy.translate("hello", "en", "fr", cfg={"hymt_endpoint": "http://h:1", "hymt_endpoint_model": "m"})
    assert out == "ok" and seen == {"endpoint": "http://h:1", "model": "m"}


def test_install_engine_refuses_inside_the_packaged_exe(monkeypatch):
    import sys
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    with pytest.raises(RuntimeError, match="packaged build"):
        hy.install_engine()


def test_engine_pip_args_are_wheel_only():
    assert "--only-binary=llama-cpp-python" in hy.ENGINE_PIP_ARGS
    assert any(a.startswith("llama-cpp-python") for a in hy.ENGINE_PIP_ARGS)


def test_packaged_exe_error_says_what_to_do_on_its_first_line(monkeypatch):
    # The Settings status label shows only line 1 of an error, so line 1 must carry the advice.
    import sys
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    with pytest.raises(RuntimeError) as err:
        hy.install_engine()
    first = str(err.value).splitlines()[0]
    assert "hymt_endpoint" in first and len(first) <= 70


def _pip_result(returncode, stdout="", stderr=""):
    import subprocess
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


def test_install_engine_refreshes_import_caches_after_pip_succeeds(monkeypatch):
    import importlib
    import subprocess
    import sys
    monkeypatch.delattr(sys, "frozen", raising=False)
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _pip_result(0))
    monkeypatch.setattr(importlib, "invalidate_caches", lambda: calls.append(1))
    hy.install_engine()
    assert calls == [1]


def test_install_engine_reports_the_pip_error_tail(monkeypatch):
    import importlib
    import subprocess
    import sys
    monkeypatch.delattr(sys, "frozen", raising=False)
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _pip_result(1, stderr="boom: no wheel"))
    monkeypatch.setattr(importlib, "invalidate_caches", lambda: calls.append(1))
    with pytest.raises(RuntimeError, match="boom: no wheel"):
        hy.install_engine()
    assert calls == []
