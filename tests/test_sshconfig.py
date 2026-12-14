from pathlib import Path

from vramtop.sshconfig import default_files, host_aliases

FIXTURES = Path(__file__).parent / "fixtures"


def test_aliases_with_include_and_without_patterns():
    aliases = host_aliases([FIXTURES / "ssh_config"])
    names = [name for name, _ in aliases]
    # The Include comes first in the file, so its hosts are found first.
    assert names == ["lab-a100", "gpu-box", "storage", "quoted", "second alias", "lowercase"]
    assert dict(aliases)["lab-a100"].endswith("config.d/lab.conf")
    assert dict(aliases)["storage"].endswith("fixtures/ssh_config")


def test_default_files_cover_the_usual_directories(tmp_path):
    for name in (".ssh/config", ".ssh/config.d/lab.conf", ".ssh/conf.d/work", ".ssh/conf.d/old~"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(f"Host {Path(name).name.replace('.', '-')}\n")
    files = default_files(tmp_path)
    assert [str(f.relative_to(tmp_path)) for f in files[:3]] == [
        ".ssh/config",
        ".ssh/config.d/lab.conf",
        ".ssh/conf.d/work",
    ]
    assert Path("/etc/ssh/ssh_config") in files
    assert not any(f.name == "old~" for f in files)
    assert [name for name, _ in host_aliases(files[:3])] == ["config", "lab-conf", "work"]


def test_missing_file_is_not_an_error():
    assert host_aliases([FIXTURES / "does-not-exist"]) == []


def test_empty_file_list_does_not_fall_back_to_defaults():
    assert host_aliases([]) == []


def test_symlink_include_cycle_does_not_recurse(tmp_path):
    first = tmp_path / "a.conf"
    second = tmp_path / "b.conf"
    first.write_text("Include b.conf\nHost alpha\n", encoding="utf-8")
    second.symlink_to(first)
    assert [name for name, _ in host_aliases([first])] == ["alpha"]
