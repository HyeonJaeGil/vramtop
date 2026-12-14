import pytest
from test_parser import samples

from vramtop.layout import MIN_WIDTH, PAD_Y, Bar, HostState, Text, layout, tooltip
from vramtop.parser import Sample


def char_w(font_px):
    return font_px * 0.6


def host(sample, **kw):
    return HostState("gpu-box", "me@gpu-box", 2, "connected", sample, 1.0, **kw)


def gpu4():
    return samples("gpu4.txt", "gpu4_next.txt")[1]


def many_cores(n):
    s = gpu4()
    s.cores = [float(i % 98) for i in range(n)]
    return s


def texts(lay):
    return [i.text for i in lay.items if isinstance(i, Text)]


def row(lay, first):
    """Texts on the line that starts with `first` at the left edge."""
    left = min(i.x for i in lay.items if isinstance(i, Text))
    y = next(i.y for i in lay.items if isinstance(i, Text) and i.text == first and i.x == left)
    return [i.text for i in lay.items if isinstance(i, Text) and i.y == y]


def core_labels(lay):
    return [i for i in lay.items if isinstance(i, Text) and i.style == "dim" and i.text.isdigit()]


def test_wide_shows_every_column():
    lay = layout(host(gpu4()), 920, 600, char_w)
    assert (lay.font_px, lay.line_h) == (14, 20)
    t = texts(lay)
    assert row(lay, "gpu-box") == [
        "gpu-box", "me@gpu-box", "up 12d 4h", "16 cores", "load 5.21 4.87 4.10", "every 2s",
    ]  # fmt: skip
    assert row(lay, "GPU")[:6] == ["GPU", "NAME", "TEMP", "PWR", "MEM", "UTIL"]
    assert row(lay, "0")[:4] == ["0", "RTX A6000", "71°C", "265W"]
    assert "40210 / 49140 MiB" in t and "    4 / 49140 MiB" in t
    assert "38.9G/62.7G" in t and "7.4%" in t
    assert "GPU processes · 4" in t and "order: GPU, then PID · rows do not jump" in t
    assert row(lay, "GPU processes · 4") and "TIME" in t and "COMMAND" in t
    assert "39800 MiB" in t and "2-04:11:52" in t
    assert not any("more processes" in x for x in t)


def test_medium_hides_name_and_time_and_shortens_memory():
    lay = layout(host(gpu4()), 480, 600, char_w)
    assert (lay.font_px, lay.line_h) == (13, 18)
    t = texts(lay)
    assert row(lay, "gpu-box") == ["gpu-box", "load 5.21 4.87 4.10", "2s"]
    assert "NAME" not in t and "TIME" not in t and "RTX A6000" not in t
    assert "PWR" in t and "PID" in t
    assert "39.3/48.0G" in t and "3.3/48.0G" in t and "38.9G" in t
    assert not any(x.startswith("GPU processes") for x in t)


def test_narrow_also_hides_power_and_pid():
    lay = layout(host(gpu4()), 360, 600, char_w)
    t = texts(lay)
    assert "PWR" not in t and "PID" not in t and "265W" not in t and "48213" not in t
    assert "TEMP" in t and "USER" in t and "COMMAND" in t
    assert layout(host(gpu4()), 100, 600, char_w).items == lay.items  # never narrower than 360
    assert MIN_WIDTH == 360


@pytest.mark.parametrize("width", [360, 440, 480, 719, 720, 920, 1600])
@pytest.mark.parametrize("cores", [16, 64])
def test_everything_but_processes_fits_at_the_minimum_height(width, cores):
    s = many_cores(cores)
    for expanded in (False, True):
        v = host(s, expanded=expanded)
        tall = layout(v, width, 2000, char_w)
        lay = layout(v, width, tall.min_height, char_w)
        assert lay.min_height == tall.min_height
        t = texts(lay)
        assert "+4 more processes" in t  # the one process line the minimum height keeps
        assert all(f"{g.temp}°C" in t for g in s.gpus)  # every GPU row is still there
        assert "MEM" in t and "CPU" in t
        bottom = max(i.y + (lay.line_h if isinstance(i, Text) else i.h) for i in lay.items)
        assert bottom <= lay.min_height - PAD_Y + 0.001
        for i in lay.items:
            assert 0 <= i.x <= width
            if isinstance(i, Bar):
                assert i.w > 0 and i.x + i.w <= width


def test_process_rows_give_way_to_a_more_line():
    v = host(gpu4())
    base = layout(v, 480, 0, char_w).min_height  # room for exactly one line of processes
    assert "+4 more processes" in texts(layout(v, 480, base, char_w))
    two = texts(layout(v, 480, base + 2 * 18, char_w))  # header + 1 row + more line
    assert "48213" in two and "50921" not in two and "+3 more processes" in two
    full = texts(layout(v, 480, base + 4 * 18, char_w))  # header + all four rows
    assert "51802" in full and not any("more processes" in x for x in full)


def test_long_command_is_ellipsized():
    cmd = next(
        x for x in texts(layout(host(gpu4()), 480, 600, char_w)) if x.startswith("python -m torch")
    )
    assert cmd.endswith("…")


def test_cores_fill_columns_top_to_bottom():
    lay = layout(host(gpu4()), 920, 600, char_w)
    labels = {i.text: i for i in core_labels(lay)}
    assert labels["0"].x == labels["3"].x < labels["4"].x == labels["7"].x
    assert labels["0"].y == labels["4"].y == labels["12"].y < labels["1"].y


def test_64_cores_fold_to_cores_shown():
    s = many_cores(64)
    lay = layout(host(s), 920, 600, char_w)
    assert [b.label for b in lay.buttons] == ["Show all 64 cores"]
    assert [i.text for i in core_labels(lay)] == [str(i) for i in range(16)]
    assert "48 hidden · highest 63%" in texts(lay)
    # The total still covers every core: it comes from the sample, not the visible meters.
    assert "7.4%" in texts(lay)


def test_64_cores_expanded_use_8_columns_when_cells_are_wide_enough():
    s = many_cores(64)
    wide = layout(host(s, expanded=True), 920, 600, char_w)
    assert [b.label for b in wide.buttons] == ["Show fewer cores"]
    assert len(core_labels(wide)) == 64
    assert len({i.x for i in core_labels(wide)}) == 8
    assert not any("hidden" in x for x in texts(wide))
    narrow = layout(host(s, expanded=True), 480, 600, char_w)
    assert narrow.min_height > layout(host(s), 480, 600, char_w).min_height
    assert len({i.x for i in core_labels(narrow)}) == 4  # cells would be under 96 px


def test_cores_shown_setting():
    lay = layout(host(many_cores(64), cores_shown=32), 920, 600, char_w)
    assert "32 hidden · highest 63%" in texts(lay)
    assert not layout(host(many_cores(64), cores_shown=64), 920, 600, char_w).buttons


def test_no_gpu_host():
    (s,) = samples("nogpu.txt")
    lay = layout(host(s), 920, 600, char_w)
    t = texts(lay)
    assert "No NVIDIA GPU" in t and "–" in t  # CPU has no value before the second sample
    assert "GPU" not in t and not any("processes" in x for x in t)


def test_na_values_become_dashes_and_hot_gpu_is_marked():
    (s,) = samples("gpu1_na.txt")
    lay = layout(host(s), 920, 600, char_w)
    assert row(lay, "0")[:4] == ["0", "GeForce GTX 1050", "51°C", "–"]
    assert row(lay, "0")[-1] == "–"
    s.gpus[0].temp = 80
    hot = [i for i in layout(host(s), 920, 600, char_w).items if getattr(i, "style", "") == "warn"]
    assert [i.text for i in hot] == ["80°C"]


def test_no_processes():
    s = gpu4()
    s.procs = []
    assert "No GPU processes" in texts(layout(host(s), 920, 600, char_w))


def test_only_memory_bars_are_accented():
    lay = layout(host(gpu4()), 920, 600, char_w)
    bars = [i for i in lay.items if isinstance(i, Bar)]
    assert sum(b.accent for b in bars) == 1 + 4  # MEM line + one per GPU
    assert {b.h for b in bars if b.accent} == {14, 12}
    assert {b.h for b in bars if not b.accent} == {10, 8}
    small = [i for i in layout(host(gpu4()), 480, 600, char_w).items if isinstance(i, Bar)]
    assert {b.h for b in small} == {12, 10, 8, 6}


def test_stale_data():
    v = host(gpu4())
    v.age = 7.5  # more than three intervals
    lay = layout(v, 920, 600, char_w)
    assert lay.stale and "data 7s old" in texts(lay)
    assert not layout(host(gpu4()), 920, 600, char_w).stale


def test_connection_problem_screen():
    v = HostState("storage", "admin@10.0.0.31", 2, "disconnected", gpu4(), 250.0,
                  error="ssh: connect to host 10.0.0.31 port 22: Connection timed out",
                  error_kind="network", attempt=3, retry_in=12)  # fmt: skip
    lay = layout(v, 920, 600, char_w)
    t = texts(lay)
    assert t[:3] == ["storage", "admin@10.0.0.31", "disconnected · last data 4 min ago"]
    assert t[3:] == [
        "ssh: connect to host 10.0.0.31 port 22: Connection timed out",
        "Retrying in 12s (attempt 3). Other tabs keep updating.",
    ]
    assert [(b.action, b.label) for b in lay.buttons] == [
        ("reconnect", "Reconnect now  Ctrl+R"),
        ("edit", "Edit server  Ctrl+E"),
    ]
    v.error_kind, v.retry_in = "auth", None
    assert texts(layout(v, 920, 600, char_w))[-1] == (
        "Not retrying. Reconnect to try again, or check `ssh admin@10.0.0.31` in a terminal."
    )
    v.error_kind = "hostkey"
    assert "verify the host key" in texts(layout(v, 920, 600, char_w))[-1]
    v.error_kind = "noproc"
    assert texts(layout(v, 920, 600, char_w))[-1] == "This server is not supported (no /proc)."
    narrow = layout(v, 360, 600, char_w)  # long lines wrap instead of running off the edge
    assert all(len(x) * char_w(13) <= 360 for x in texts(narrow))


def test_tooltip():
    tip = tooltip(host(gpu4()))
    assert tip.startswith("<tt>gpu-box") and "connected · 16 cores" in tip
    assert "CPU   7.4%" in tip and "load 5.21 4.87 4.10" in tip
    assert "MEM   ██████░░░░   38.9G/62.7G" in tip
    assert "GPU 0 ████████░░   39.3/48.0G   87%" in tip
    assert "GPU 3 ░░░░░░░░░░    0.0/48.0G    0%" in tip
    down = HostState("storage", "s", 2, "disconnected", None, 250.0, error="ssh: <timed out>")
    assert tooltip(down) == (
        "<tt>storage  disconnected · last data 4 min ago\nssh: &lt;timed out&gt;</tt>"
    )
    assert "–" in tooltip(host(Sample(mem_total_kb=1, cores=[0.0])))


def test_available_memory_above_total_clamps_to_zero():
    s = Sample(mem_total_kb=1048576, mem_available_kb=2097152, cores=[0.0])
    lay = layout(host(s), 920, 600, char_w)
    assert "0.0G/1.0G" in texts(lay)
    assert "0.0G/1.0G" in tooltip(host(s))
