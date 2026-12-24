import pytest

from vramtop import update
from vramtop.update import DOWNLOAD_PREFIX, Update


def release(tag="v1.4.0", url=DOWNLOAD_PREFIX + "v1.4.0/vramtop.deb", body="notes", **extra):
    assets = [
        {"name": "vramtop_1.4.0_all.deb", "browser_download_url": DOWNLOAD_PREFIX + "x.deb"},
        {"name": "vramtop.deb", "browser_download_url": url},
    ]
    return {"tag_name": tag, "body": body, "assets": assets, **extra}


@pytest.mark.parametrize(
    "text, expected",
    [
        ("v1.2.3", (1, 2, 3)),
        ("1.10.0", (1, 10, 0)),
        ("0.0.0+unknown", (0, 0, 0)),
        ("1.2", None),
        ("1.2.3.4", None),
        ("latest", None),
        (None, None),
    ],
)
def test_parse_version(text, expected):
    assert update.parse_version(text) == expected


def test_newer_release_is_offered_with_trimmed_notes():
    found = update.pick(release(body="\n  Faster tabs.\n\n"), "1.3.0")
    assert found == Update("1.4.0", "Faster tabs.", DOWNLOAD_PREFIX + "v1.4.0/vramtop.deb")


def test_versions_compare_as_numbers():
    assert update.pick(release(tag="v1.10.0"), "1.9.0").version == "1.10.0"
    assert update.pick(release(tag="v1.9.0"), "1.10.0") is None


@pytest.mark.parametrize("current", ["1.4.0", "2.0.0", "not a version"])
def test_same_older_or_unknown_version_is_not_offered(current):
    assert update.pick(release(), current) is None


@pytest.mark.parametrize(
    "bad",
    [
        release(tag="v1.4.0-rc1"),
        release(tag="v1.4.0 <b>now</b>"),
        release(tag=None),
        release(url="https://example.com/HyeonJaeGil/vramtop/releases/download/v1.4.0/vramtop.deb"),
        release(url="http://github.com/HyeonJaeGil/vramtop/releases/download/v1.4.0/vramtop.deb"),
        release(url="https://github.com/someone/vramtop/releases/download/v1.4.0/vramtop.deb"),
        release(url=None),
        {"tag_name": "v1.4.0"},
        {"tag_name": "v1.4.0", "assets": "none"},
        {"tag_name": "v1.4.0", "assets": ["vramtop.deb"]},
        {"message": "Not Found"},
        [],
        None,
    ],
)
def test_malformed_or_foreign_release_is_not_offered(bad):
    assert update.pick(bad, "1.3.0") is None


def test_missing_notes_and_long_notes():
    assert update.pick(release(body=None), "1.3.0").notes == ""
    notes = update.pick(release(body="x" * 10000), "1.3.0").notes
    assert len(notes) == update.NOTES_LIMIT + 1 and notes.endswith("…")


def test_check_swallows_network_errors(monkeypatch):
    def offline(*_args, **_kwargs):
        raise OSError("no network")

    monkeypatch.setattr(update.urllib.request, "urlopen", offline)
    assert update.check("1.3.0") is None


def test_install_refuses_a_foreign_link_before_any_download(monkeypatch):
    monkeypatch.setattr(update.urllib.request, "urlopen", lambda *_a, **_k: pytest.fail("fetched"))
    with pytest.raises(ValueError):
        update.install("https://example.com/vramtop.deb")
