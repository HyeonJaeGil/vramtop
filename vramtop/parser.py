"""Collector output -> Sample objects. No GTK imports."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

MAX_BLOCK_LINES = 10_000


@dataclass
class Gpu:
    index: int
    uuid: str
    name: str
    util: int | None  # percent
    mem_used: int | None  # MiB
    mem_total: int | None  # MiB
    temp: int | None  # degrees Celsius
    power: float | None  # watts


@dataclass
class GpuProc:
    gpu: int | None  # GPU index; None when the uuid is not in the GPU list
    pid: int
    mem: int | None  # MiB
    user: str
    etime: str
    command: str


@dataclass
class Sample:
    cpu: float | None = None  # percent over all cores; None until a second sample exists
    cores: list[float] = field(default_factory=list)
    load: tuple[float, float, float] = (0.0, 0.0, 0.0)
    uptime: float = 0.0  # seconds
    mem_total_kb: int = 0
    mem_available_kb: int = 0
    gpus: list[Gpu] | None = None  # None: the host has no nvidia-smi
    procs: list[GpuProc] = field(default_factory=list)
    # (busy, total) jiffies for the "cpu" line and then each "cpuN" line.
    raw_cpu: list[tuple[int, int]] = field(default_factory=list, repr=False)


def _num(text: str, cast=int):
    """nvidia-smi prints "[N/A]" (and friends) for values a GPU does not report."""
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return cast(value)


def parse_block(lines: list[str], prev: Sample | None = None) -> Sample:
    """Parse the lines between @@BEGIN and @@END. `prev` supplies the CPU counters to diff."""
    s = Sample()
    section = ""
    gpu_of_uuid: dict[str, int] = {}
    for line in lines:
        if line.startswith("@@"):
            section = line[2:].strip()
            if section == "GPU":
                s.gpus = []
            continue
        try:
            if section == "STAT":
                name, *rest = line.split()
                if name.startswith("cpu"):
                    v = [int(x) for x in rest[:8]]  # guest time is already part of user
                    s.raw_cpu.append((sum(v) - v[3] - v[4], sum(v)))  # idle and iowait are idle
            elif section == "LOADAVG":
                a, b, c = line.split()[:3]
                s.load = (float(a), float(b), float(c))
            elif section == "UPTIME":
                s.uptime = float(line.split()[0])
            elif section == "MEMINFO":
                key, value = line.split()[:2]
                if key == "MemTotal:":
                    s.mem_total_kb = int(value)
                elif key == "MemAvailable:":
                    s.mem_available_kb = int(value)
            elif section == "GPU":
                f = [x.strip() for x in line.split(",")]
                s.gpus.append(
                    Gpu(int(f[0]), f[1], f[2], _num(f[3]), _num(f[4]), _num(f[5]), _num(f[6]),
                        _num(f[7], float))
                )  # fmt: skip
                gpu_of_uuid[f[1]] = int(f[0])
            elif section == "GPUPROC":
                # A command line may contain commas: only the first five fields are split.
                f = [x.strip() for x in line.split(",", 5)]
                s.procs.append(
                    GpuProc(gpu_of_uuid.get(f[0]), int(f[1]), _num(f[2]), f[3], f[4], f[5])
                )
        except (ValueError, IndexError):
            continue  # a stray line (login banner, truncated output) must not drop the sample

    if s.gpus:
        s.gpus.sort(key=lambda g: g.index)
    # Fixed order, GPU then PID, so rows never jump when usage changes.
    s.procs.sort(key=lambda p: (p.gpu is None, p.gpu or 0, p.pid))

    old = prev.raw_cpu if prev and len(prev.raw_cpu) == len(s.raw_cpu) else None
    pct = []
    for i, (busy, total) in enumerate(s.raw_cpu):
        d_total = total - old[i][1] if old else 0
        pct.append(min(max(100 * (busy - old[i][0]) / d_total, 0.0), 100.0) if d_total > 0 else 0.0)
    s.cores = pct[1:]
    s.cpu = pct[0] if old and pct else None
    return s


class StreamParser:
    """Feed collector output line by line; feed() returns a Sample when a block completes."""

    def __init__(self):
        self._block: list[str] | None = None
        self._prev: Sample | None = None

    def feed(self, line: str) -> Sample | None:
        line = line.rstrip("\r\n")
        if line.startswith("@@BEGIN"):
            self._block = []
        elif self._block is not None:
            if line == "@@END":
                self._prev = parse_block(self._block, self._prev)
                self._block = None
                return self._prev
            if len(self._block) >= MAX_BLOCK_LINES:
                self._block = None
                return None
            self._block.append(line)
        return None
