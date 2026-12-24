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
    assert data["opacity_percent"] == 100
    assert data["shortcuts"]["next_tab"] == ["<Control>Right", "<Control>Page_Down"]
    assert data["hosts"] == []
    assert data["check_updates"] is True


def test_round_trip_keeps_hosts_and_omits_unset_fields():
    cfg = Config(interval_seconds=5, check_updates=False)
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


def test_opacity_round_trip_and_clamping():
    cfg = Config(opacity_percent=65)
    config.save_config(cfg)
    assert config.load_config() == (cfg, False)
    for stored, loaded in ((0, 30), (250, 100)):
        config.config_path().write_text(json.dumps({"opacity_percent": stored}))
        assert config.load_config()[0].opacity_percent == loaded


@pytest.mark.parametrize(
    "text",
    [
        "{ not json",
        "[1, 2]",
        '{"hosts": [{"name": "no target"}]}',
        '{"hosts": [{"target": "-oProxyCommand=bad"}]}',
        '{"hosts": [{"target": "has space"}]}',
        '{"hosts": [{"target": "gpu-box", "port": 70000}]}',
        '{"hosts": [{"target": "gpu-box", "port": true}]}',
        '{"interval_seconds": true}',
        '{"check_updates": "no"}',
    ],
)
def test_unreadable_file_is_kept_as_bak(text):
    path = config.config_path()
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    cfg, recovered = config.load_config()
    assert (cfg, recovered) == (Config(), True)
    assert path.with_name("config.json.bak").read_text(encoding="utf-8") == text
    assert json.loads(path.read_text(encoding="utf-8"))["hosts"] == []


def test_load_config_without_create_does_not_touch_disk():
    cfg, recovered = config.load_config(create=False)
    assert (cfg, recovered) == (Config(), False)
    assert not config.config_path().exists()

    config.config_path().parent.mkdir(parents=True)
    config.config_path().write_text("{ broken", encoding="utf-8")
    cfg, recovered = config.load_config(create=False)
    assert (cfg, recovered) == (Config(), True)
    assert not config.config_path().with_name("config.json.bak").exists()
    assert config.config_path().read_text(encoding="utf-8") == "{ broken"


def test_utf8_host_name_round_trip():
    cfg = Config(hosts=[Host("연구실 GPU & Dev", "lab-gpu")])
    config.save_config(cfg)
    assert config.load_config() == (cfg, False)


def test_state_round_trip_and_garbage():
    assert config.load_state() == {}
    config.save_state({"width": 800, "expanded": ["gpu-box"]})
    assert config.load_state() == {"width": 800, "expanded": ["gpu-box"]}
    config.state_path().write_text("garbage", encoding="utf-8")
    assert config.load_state() == {}
