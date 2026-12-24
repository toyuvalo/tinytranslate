"""PyInstaller --onefile frozen vs non-frozen config and registry path tests."""
import json
import sys
from pathlib import Path

import pytest

import config


# ── config.py frozen vs non-frozen ───────────────────────────────────────────

def test_config_frozen_uses_localappdata_not_meipass(monkeypatch, tmp_path):
    meipass = tmp_path / "_MEI99999"
    meipass.mkdir()
    local_app = tmp_path / "LocalAppData"
    exe_dir = tmp_path / "InstallDir"
    exe_dir.mkdir()

    monkeypatch.delenv("TINYTRANSLATE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "TinyTranslate.exe"))
    monkeypatch.setattr(config, "_DIR", str(meipass))

    expected_path = local_app / "TinyTranslate" / "config.json"
    assert Path(config.get_config_path()) == expected_path
    assert "_MEI" not in config.get_config_path()

    cfg = config.load_config()
    cfg["target_lang"] = "es"
    config.save_config(cfg)

    assert expected_path.is_file()
    assert not (meipass / "config.json").exists()
    assert json.loads(expected_path.read_text(encoding="utf-8"))["target_lang"] == "es"
    # Atomic write must not leave temp files behind.
    assert [p.name for p in expected_path.parent.iterdir()] == ["config.json"]


def test_config_env_override_wins_in_both_modes(monkeypatch, tmp_path):
    override = tmp_path / "custom_cfg"
    monkeypatch.setenv("TINYTRANSLATE_CONFIG_DIR", str(override))

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_MEI1"), raising=False)
    assert Path(config.get_config_path()) == override / "config.json"

    monkeypatch.delattr(sys, "frozen", raising=False)
    assert Path(config.get_config_path()) == override / "config.json"

    config.save_config({"source_lang": "en", "target_lang": "de"})
    assert config.load_config()["target_lang"] == "de"


def test_config_non_frozen_uses_repo_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("TINYTRANSLATE_CONFIG_DIR", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(config, "_DIR", str(tmp_path))

    assert Path(config.get_config_path()) == tmp_path / "config.json"


def test_config_frozen_migrates_legacy_exe_dir_and_ignores_meipass(monkeypatch, tmp_path):
    meipass = tmp_path / "_MEI54321"
    meipass.mkdir()
    (meipass / "config.json").write_text('{"target_lang": "ja"}', encoding="utf-8")

    local_app = tmp_path / "LocalAppData"
    exe_dir = tmp_path / "PortableApp"
    exe_dir.mkdir()
    (exe_dir / "config.json").write_text('{"target_lang": "he"}', encoding="utf-8")

    monkeypatch.delenv("TINYTRANSLATE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "TinyTranslate.exe"))
    monkeypatch.setattr(config, "_DIR", str(meipass))

    cfg = config.load_config()
    assert cfg["target_lang"] == "he"
    assert (local_app / "TinyTranslate" / "config.json").is_file()


# ── core/registry.py frozen vs non-frozen ────────────────────────────────────

class _FakeKey:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _install_fake_winreg(monkeypatch, reg_module):
    written = {}

    def fake_create_key(hive, path):
        return _FakeKey(path)

    def fake_set_value_ex(key, name, reserved, vtype, value):
        written[(key.path, name)] = value

    monkeypatch.setattr(reg_module, "_del_tree", lambda hive, path: None)
    monkeypatch.setattr(reg_module.winreg, "CreateKey", fake_create_key)
    monkeypatch.setattr(reg_module.winreg, "SetValueEx", fake_set_value_ex)
    return written


def test_registry_frozen_registers_quoted_sys_executable(monkeypatch, tmp_path):
    pytest.importorskip("winreg")
    import core.registry as reg

    meipass = tmp_path / "_MEI77777"
    app_dir = tmp_path / "Program Files" / "TinyTranslate"
    app_dir.mkdir(parents=True)
    main_exe = app_dir / "TinyTranslate.exe"
    main_exe.write_bytes(b"")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(main_exe))
    monkeypatch.setattr(reg, "_installed_targets", lambda src: [("fr", "French")])

    written = _install_fake_winreg(monkeypatch, reg)
    count = reg.register("en")
    assert count == 1

    base = r"Software\Classes\SystemFileAssociations\.txt\shell\TinyTranslate"
    lang_cmd = written[(base + r"\shell\lang_fr\command", "")]
    more_cmd = written[(base + r"\shell\zz_more\command", "")]
    icon_val = written[(base, "Icon")]

    assert lang_cmd == f'"{main_exe}" "%1" "fr"'
    assert more_cmd == f'"{main_exe}"'
    assert icon_val == f"{main_exe},0"
    for val in (lang_cmd, more_cmd, icon_val):
        assert ".venv" not in val
        assert "pythonw.exe" not in val
        assert "_MEI" not in val
        assert "tinytranslate.py" not in val


def test_registry_frozen_from_settings_exe_resolves_sibling_main_and_icon(monkeypatch, tmp_path):
    pytest.importorskip("winreg")
    import core.registry as reg

    app_dir = tmp_path / "My Apps" / "TinyTranslate"
    (app_dir / "assets").mkdir(parents=True)
    main_exe = app_dir / "TinyTranslate.exe"
    settings_exe = app_dir / "TinyTranslateSettings.exe"
    icon_file = app_dir / "assets" / "icon.ico"
    main_exe.write_bytes(b"")
    settings_exe.write_bytes(b"")
    icon_file.write_bytes(b"")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_MEI88888"), raising=False)
    monkeypatch.setattr(sys, "executable", str(settings_exe))
    monkeypatch.setattr(reg, "_installed_targets", lambda src: [("es", "Spanish")])

    written = _install_fake_winreg(monkeypatch, reg)
    reg.register("en")

    base = r"Software\Classes\SystemFileAssociations\.pdf\shell\TinyTranslate"
    assert written[(base + r"\shell\lang_es\command", "")] == f'"{main_exe}" "%1" "es"'
    assert written[(base + r"\shell\zz_more\command", "")] == f'"{settings_exe}"'
    assert written[(base, "Icon")] == str(icon_file)


def test_registry_non_frozen_uses_venv_pythonw_and_scripts(monkeypatch):
    pytest.importorskip("winreg")
    import core.registry as reg

    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(reg, "_installed_targets", lambda src: [("fr", "French")])

    written = _install_fake_winreg(monkeypatch, reg)
    reg.register("en")

    root = Path(reg.__file__).resolve().parent.parent
    pythonw = root / ".venv" / "Scripts" / "pythonw.exe"
    main_py = root / "tinytranslate.py"
    settings_py = root / "settings.py"
    icon_ico = root / "assets" / "icon.ico"

    base = r"Software\Classes\SystemFileAssociations\.docx\shell\TinyTranslate"
    assert written[(base + r"\shell\lang_fr\command", "")] == f'"{pythonw}" "{main_py}" "%1" "fr"'
    assert written[(base + r"\shell\zz_more\command", "")] == f'"{pythonw}" "{settings_py}"'
    assert written[(base, "Icon")] == str(icon_ico)


def test_write_log_uses_persistent_config_dir_when_frozen(monkeypatch, tmp_path):
    pytest.importorskip("tkinter")
    import tinytranslate

    meipass = tmp_path / "_MEI44444"
    meipass.mkdir()
    local_app = tmp_path / "LocalAppData"
    monkeypatch.delenv("TINYTRANSLATE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)

    tinytranslate._write_log("sample.txt", RuntimeError("boom"))
    log_file = local_app / "TinyTranslate" / "error.log"
    assert log_file.is_file()
    assert "sample.txt" in log_file.read_text(encoding="utf-8")
    assert not (meipass / "error.log").exists()
