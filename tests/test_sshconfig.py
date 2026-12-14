from pathlib import Path

from vramtop.sshconfig import host_aliases

FIXTURES = Path(__file__).parent / "fixtures"


def test_aliases_with_include_and_without_patterns():
    aliases = host_aliases([FIXTURES / "ssh_config"])
    names = [name for name, _ in aliases]
    # The Include comes first in the file, so its hosts are found first.
    assert names == ["lab-a100", "gpu-box", "storage", "quoted", "second alias", "lowercase"]
    assert dict(aliases)["lab-a100"].endswith("config.d/lab.conf")
    assert dict(aliases)["storage"].endswith("fixtures/ssh_config")


def test_missing_file_is_not_an_error():
    assert host_aliases([FIXTURES / "does-not-exist"]) == []
