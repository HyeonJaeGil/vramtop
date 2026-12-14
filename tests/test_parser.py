from pathlib import Path

from vramtop.parser import StreamParser

FIXTURES = Path(__file__).parent / "fixtures"


def samples(*names):
    """Feed fixture files to one parser; return the Sample each one completes."""
    parser = StreamParser()
    out = []
    for name in names:
        for line in (FIXTURES / name).read_text().splitlines():
            sample = parser.feed(line)
            if sample:
                out.append(sample)
    return out


def test_cpu_usage_comes_from_counter_deltas():
    first, second = samples("gpu4.txt", "gpu4_next.txt")
    assert first.cpu is None  # one sample has nothing to diff against
    assert len(first.cores) == 16
    assert round(second.cpu, 1) == 7.4
    assert [round(c) for c in second.cores[:4]] == [62, 41, 35, 28]
    assert round(second.cores[8]) == 100


def test_host_values():
    (s,) = samples("gpu4.txt")
    assert s.load == (5.21, 4.87, 4.10)
    assert s.uptime == 1051234.56
    assert (s.mem_total_kb, s.mem_available_kb) == (65745715, 24956108)


def test_several_gpus():
    (s,) = samples("gpu4.txt")
    assert [g.index for g in s.gpus] == [0, 1, 2, 3]
    g = s.gpus[0]
    assert (g.name, g.util, g.mem_used, g.mem_total, g.temp, g.power) == (
        "NVIDIA RTX A6000", 87, 40210, 49140, 71, 265.3,
    )  # fmt: skip


def test_processes_sorted_by_gpu_then_pid():
    (s,) = samples("gpu4.txt")
    assert [(p.gpu, p.pid) for p in s.procs] == [(0, 48213), (0, 50921), (1, 51177), (2, 51802)]
    assert (s.procs[0].user, s.procs[0].mem, s.procs[0].etime) == ("alice", 39800, "2-04:11:52")


def test_command_line_with_commas_stays_whole():
    (s,) = samples("gpu4.txt")
    assert s.procs[3].command == (
        "python -m torch.distributed.run finetune.py --epochs 30 --gpus 0,1,2"
    )


def test_one_gpu_with_na_values():
    (s,) = samples("gpu1_na.txt")  # also starts with a banner line outside the block
    (g,) = s.gpus
    assert (g.util, g.power) == (None, None)
    assert (g.mem_used, g.mem_total, g.temp) == (1024, 4096, 51)
    assert [(p.pid, p.mem, p.user, p.command) for p in s.procs] == [
        (999, 300, "", ""),  # ps could not see this pid
        (4242, None, "dana", "python serve.py"),
    ]


def test_no_gpu():
    (s,) = samples("nogpu.txt")
    assert s.gpus is None  # no nvidia-smi on the host
    assert s.procs == []
    assert len(s.cores) == 4


def test_garbage_inside_a_block_is_skipped():
    parser = StreamParser()
    lines = ["@@BEGIN", "@@STAT", "cpu  1 0 1 8 0 0 0 0", "cpu0 x y", "@@GPU", "oops", "@@END"]
    (s,) = [s for s in map(parser.feed, lines) if s]
    assert s.raw_cpu == [(2, 10)]
    assert s.gpus == []


def test_non_finite_values_and_crlf_are_handled():
    parser = StreamParser()
    lines = [
        "@@BEGIN\r",
        "@@GPU\r",
        "0, GPU-1, NVIDIA RTX, nan, 100, 1000, inf, nan\r",
        "@@END\r",
    ]
    (s,) = [s for s in map(parser.feed, lines) if s]
    assert len(s.gpus) == 1
    assert (s.gpus[0].util, s.gpus[0].temp, s.gpus[0].power) == (None, None, None)


def test_oversized_block_is_dropped():
    parser = StreamParser()
    parser.feed("@@BEGIN")
    for _ in range(10_005):
        assert parser.feed("noise") is None
    assert parser.feed("@@END") is None
