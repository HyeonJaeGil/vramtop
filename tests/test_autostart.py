from vramtop import APP_ID, autostart


def test_switch_creates_and_removes_the_entry(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    entry = tmp_path / "autostart" / f"{APP_ID}.desktop"
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    assert "Exec=vramtop\nTryExec=vramtop\n" in entry.read_text()
    autostart.set_enabled(False)
    autostart.set_enabled(False)  # removing twice is fine
    assert not entry.exists()
