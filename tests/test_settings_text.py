"""Settings helpers that run without a window."""
import pytest

tk = pytest.importorskip("tkinter")
import settings  # noqa: E402  (needs tkinter importable, opens no window)


def test_error_text_keeps_only_the_first_line():
    assert settings._error_text(RuntimeError("Line one.\nLine two.")) == "Line one."


def test_error_text_is_short_enough_for_the_status_label():
    assert len(settings._error_text(RuntimeError("x" * 500))) == 70


def test_error_text_names_the_error_when_the_message_is_empty():
    assert settings._error_text(TimeoutError()) == "TimeoutError"
