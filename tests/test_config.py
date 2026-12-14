import json

import pytest

from vramtop import config
from vramtop.config import Config, Host


@pytest.fixture(autouse=True)
def xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def test_missing_file_is_created_with_defaults():
    cfg, recovered = config.load_config()
    assert (cfg, recovered) == (Config(), False)
    data = json.loads(config.config_path().read_text())
    assert data["version"] == 1
    assert data["interval_seconds"] == 1
    assert data["cores_shown"] == 16
    assert data["shortcuts"]["next_tab"] == ["<Control>Right", "<Control>Page_Down"]
    assert data["hosts"] == []


def test_round_trip_keeps_hosts_and_omits_unset_fields():
    cfg = Config(interval_seconds=5)
    cfg.hosts = [Host("gpu-box", "gpu-box"), Host("lab", "me@10.0.0.12", 2222, "~/.ssh/id_ed25519")]
    config.save_config(cfg)
    assert config.load_config() == (cfg, False)
    assert json.loads(config.config_path().read_text())["hosts"][0] == {
        "name": "gpu-box",
        "target": "gpu-box",
    }
    assert not config.config_path().with_name("config.json.tmp").exists()


def test_out_of_range_values_are_clamped():
    config.config_path().parent.mkdir(parents=True)
    config.config_path().write_text('{"interval_seconds": 99, "cores_shown": 1}')
    cfg, _ = config.load_config()
    assert (cfg.interval_seconds, cfg.cores_shown) == (10, 4)


@pytest.mark.parametrize("text", ["{ not json", "[1, 2]", '{"hosts": [{"name": "no target"}]}'])
def test_unreadable_file_is_kept_as_bak(text):
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text(text)
    cfg, recovered = config.load_config()
    assert (cfg, recovered) == (Config(), True)
    assert path.with_name("config.json.bak").read_text() == text
    assert json.loads(path.read_text())["hosts"] == []


def test_state_round_trip_and_garbage():
    assert config.load_state() == {}
    config.save_state({"width": 800, "expanded": ["gpu-box"]})
    assert config.load_state() == {"width": 800, "expanded": ["gpu-box"]}
    config.state_path().write_text("garbage")
    assert config.load_state() == {}
