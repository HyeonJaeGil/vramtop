"""Sample + size -> what to draw where. No GTK imports.

Everything about column hiding, the "+N more processes" line, core folding and the minimum
size lives here, so those rules can be tested without a display.
"""

from __future__ import annotations

import html
import textwrap
from dataclasses import dataclass, field

from .parser import Sample

MIN_WIDTH = 360
PAD_Y = 8


@dataclass
class HostState:
    """Everything the host screen and the tab tooltip show for one host."""

    name: str
    target: str  # "this computer" on the Local tab
    interval: int
    state: str = "connecting"  # connecting | connected | disconnected
    sample: Sample | None = None
    age: float | None = None  # seconds since the last sample
    error: str = ""
    error_kind: str = ""
    attempt: int = 0
    retry_in: int | None = None  # seconds until the next automatic retry
    cores_shown: int = 16
    expanded: bool = False
    local: bool = False


@dataclass
class Text:
    x: float  # left edge, or right edge when `right` is set
    y: float  # top of the line
    text: str
    style: str = ""  # "", dim, bold, warn, error
    right: bool = False


@dataclass
class Bar:
    x: float
    y: float
    w: float
    h: float
    frac: float
    accent: bool = False  # memory bars only


@dataclass
class Rect:  # table header background
    x: float
    y: float
    w: float
    h: float


@dataclass
class Button:  # a real GTK button the view places at (x, y)
    x: float
    y: float
    action: str  # cores | reconnect | edit
    label: str


@dataclass
class Layout:
    font_px: int
    line_h: int
    items: list = field(default_factory=list)
    buttons: list[Button] = field(default_factory=list)
    min_height: int = 0
    stale: bool = False  # the sample is old: draw the values dimmed


def fmt_uptime(seconds: float) -> str:
    minutes = int(seconds) // 60
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}d {hours}h"
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def fmt_gib(kib: float) -> str:
    gib = kib / 1048576
    return f"{gib:.1f}G" if gib < 99.95 else f"{gib:.0f}G"


def fmt_ago(seconds: float) -> str:
    if seconds < 60:
        return f"{int(seconds)}s ago"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    return f"{int(seconds // 3600)} h ago"


def clip(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    return text[: width - 1] + "…" if width > 0 else ""


def _or_dash(value, fmt: str = "{}") -> str:
    """nvidia-smi's [N/A] reaches us as None and is shown as a dash."""
    return "–" if value is None else fmt.format(value)


class _Page:
    """Cursor and metrics for one layout pass."""

    def __init__(self, width: float, char_w):
        self.width = width
        self.wide = width >= 720
        self.roomy = width >= 440
        font_px, self.lh = (14, 20) if self.wide else (13, 18)
        self.thin = 0 if self.wide else 2  # bars are 2 px thinner with the 13 px font
        self.cw = char_w(font_px)
        pad = 12 if self.wide else 8
        self.x0, self.x1 = pad, width - pad
        self.cols = int((self.x1 - self.x0) / self.cw)
        self.y = PAD_Y
        self.out = Layout(font_px, self.lh)

    def col(self, n: float) -> float:
        return self.x0 + n * self.cw

    def text(self, x, text, style="", right=False, y=None):
        self.out.items.append(Text(x, self.y if y is None else y, text, style, right))

    def bar(self, x, w, h, frac, accent=False, y=None):
        y = self.y if y is None else y
        h -= self.thin
        frac = min(max(frac, 0.0), 1.0)
        self.out.items.append(Bar(x, y + (self.lh - h) / 2, max(w, 0.0), h, frac, accent))

    def line(self):
        self.y += self.lh

    def gap(self):  # the blank lines of the wide layout
        if self.wide:
            self.y += self.lh

    def host_line(self, parts, right, right_style="dim"):
        room = self.cols - len(right) - 2
        col = 0
        for text, style in parts:
            text = clip(text, room - col)
            if not text:
                break
            self.text(self.col(col), text, style)
            col += len(text) + 2
        self.text(self.x1, right, right_style, right=True)
        self.line()


def layout(v: HostState, width: float, height: float, char_w, button_h: int = 26) -> Layout:
    """Lay out the host screen. `char_w(font_px)` is the monospace character width in px."""
    p = _Page(max(width, MIN_WIDTH), char_w)
    if v.state == "connected" and v.sample:
        _host_screen(p, v, height, button_h)
    else:
        _problem_screen(p, v, button_h)
    p.out.min_height = int(p.out.min_height + 0.999)
    return p.out


def _host_screen(p: _Page, v: HostState, height: float, button_h: int) -> None:
    s, out = v.sample, p.out
    n = len(s.cores)
    out.stale = v.age is not None and v.age > 3 * v.interval

    load = "load {:.2f} {:.2f} {:.2f}".format(*s.load)
    if p.wide:
        parts = [(v.name, "bold"), (v.target, "dim"), (f"up {fmt_uptime(s.uptime)}", "dim"),
                 (f"{n} cores", ""), (load, "")]  # fmt: skip
        right = f"every {v.interval}s"
    else:
        parts, right = [(v.name, "bold"), (load, "")], f"{v.interval}s"
    p.host_line(parts, f"data {max(0, int(v.age))}s old" if out.stale else right)
    p.gap()

    # CPU and MEM bars have the same length; the value column fits "38.9G/62.7G".
    bar_x = p.col(4)
    bar_w = p.x1 - 12 * p.cw - bar_x
    p.text(p.x0, "CPU")
    p.bar(bar_x, bar_w, 10, (s.cpu or 0) / 100)
    p.text(p.x1, _or_dash(s.cpu, "{:.1f}%"), right=True)
    p.line()

    # Core meters, column-major like htop.
    folds = n > v.cores_shown
    shown = v.cores_shown if folds and not v.expanded else n
    indent = 3 * p.cw if p.wide else 0
    gap = (2 if p.roomy else 1) * p.cw
    pitch8 = (p.x1 - p.x0 - indent + gap) / 8
    ncols = 8 if shown > 16 and pitch8 >= 96 else 4
    pitch = pitch8 * 8 / ncols
    rows = -(-shown // ncols)
    digits = max(2, len(str(n - 1)))
    for i in range(shown):
        x = p.x0 + indent + (i // rows) * pitch
        y = p.y + (i % rows) * p.lh
        p.text(x + digits * p.cw, str(i), "dim", right=True, y=y)
        p.bar(x + (digits + 1) * p.cw, pitch - gap - (digits + 6) * p.cw, 8, s.cores[i] / 100, y=y)
        p.text(x + pitch - gap, f"{s.cores[i]:.0f}%", right=True, y=y)
    p.y += rows * p.lh
    if folds:
        label = "Show fewer cores" if v.expanded else f"Show all {n} cores"
        out.buttons.append(Button(p.x0 + indent, p.y, "cores", label))
        if not v.expanded:
            top = f"highest {max(s.cores[shown:]):.0f}%"
            note = f"{n - shown} hidden · {top}"
            room = p.cols - int(indent / p.cw) - len(label) - 5  # 5: the button's own padding
            p.text(p.x1, note if len(note) <= room else top, "dim", right=True,
                   y=p.y + (button_h - p.lh) / 2)  # fmt: skip
        p.y += button_h

    used = max(0, s.mem_total_kb - s.mem_available_kb)
    p.text(p.x0, "MEM")
    p.bar(bar_x, bar_w, 14, used / s.mem_total_kb if s.mem_total_kb else 0, accent=True)
    p.text(p.x1, f"{fmt_gib(used)}/{fmt_gib(s.mem_total_kb)}", "bold", right=True)
    p.line()

    p.gap()
    if not s.gpus:
        p.text(p.x0, "No NVIDIA GPU", "dim")
        p.line()
        out.min_height = p.y + PAD_Y
        return

    # GPU table: one row per GPU. Number columns have a fixed width; the two bars share
    # whatever is left, so rows never shift when values change.
    g = 2 if p.roomy else 1  # column gap, in characters
    idx_w = max(3, len(str(s.gpus[-1].index)))
    names = [x.name.removeprefix("NVIDIA ") for x in s.gpus]
    name_w = min(max(4, *map(len, names)), 18)
    mib_w = max(5, *(len(str(x.mem_total or 0)) for x in s.gpus))
    if p.wide:
        mem = [f"{_or_dash(x.mem_used):>{mib_w}} / {_or_dash(x.mem_total):>{mib_w}} MiB"
               for x in s.gpus]  # fmt: skip
    else:
        mem = [f"{_gib(x.mem_used)}/{_gib(x.mem_total)}G" for x in s.gpus]
    mem_w = max(map(len, mem))

    col = idx_w + g
    name_col = col
    if p.wide:
        col += name_w + g
    temp_end = col + 5
    col = temp_end + g
    pwr_end = col + 4
    if p.roomy:
        col = pwr_end + g
    mem_x = p.col(col)
    flex = max(p.x1 - mem_x - (2 + mem_w + 3 + 5) * p.cw, 0.0)
    mem_bar = flex * 5 / 8
    mem_end = mem_x + mem_bar + (2 + mem_w) * p.cw
    util_x = mem_end + 3 * p.cw
    util_bar = flex - mem_bar

    out.items.append(Rect(0, p.y, p.width, p.lh))
    p.text(p.x0, "GPU")
    if p.wide:
        p.text(p.col(name_col), "NAME")
    p.text(p.col(temp_end), "TEMP", right=True)
    if p.roomy:
        p.text(p.col(pwr_end), "PWR", right=True)
    p.text(mem_x, "MEM")
    p.text(util_x, "UTIL")
    p.line()
    for x, name, mem_text in zip(s.gpus, names, mem, strict=True):
        p.text(p.x0, str(x.index))
        if p.wide:
            p.text(p.col(name_col), clip(name, name_w), "dim")
        hot = x.temp is not None and x.temp >= 80
        p.text(p.col(temp_end), _or_dash(x.temp, "{}°C"), "warn" if hot else "", right=True)
        if p.roomy:
            p.text(p.col(pwr_end), _or_dash(x.power, "{:.0f}W"), right=True)
        known = x.mem_used is not None and x.mem_total
        p.bar(mem_x, mem_bar, 12, x.mem_used / x.mem_total if known else 0, accent=True)
        p.text(mem_end, mem_text, "bold", right=True)
        p.bar(util_x, util_bar, 8, (x.util or 0) / 100)
        p.text(p.x1, _or_dash(x.util, "{}%"), right=True)
        p.line()

    # Process table: the only part that gives way when the window gets short.
    out.min_height = p.y + p.lh + PAD_Y  # everything above, plus one "+N more processes" line
    avail = int((height - PAD_Y - p.y) // p.lh)
    count = len(s.procs)
    if not count:
        if p.wide and avail >= 2:
            p.line()
        p.text(p.x0, "No GPU processes", "dim")
        return
    # Lines spent on the blank line and the title: both go first when space is short.
    for extra in (2, 0) if p.wide else (0,):
        if avail >= extra + 1 + min(count, 2):
            break
    else:
        p.text(p.x0, f"+{count} more processes", "dim")
        return
    if extra:
        p.line()
        p.text(p.x0, f"GPU processes · {count}", "bold")
        p.text(p.x1, "order: GPU, then PID · rows do not jump", "dim", right=True)
        p.line()
    room = avail - extra - 1
    rows = count if count <= room else room - 1

    col = idx_w + g
    pid_end = col + 7
    if p.roomy:
        col = pid_end + g
    user_col = col
    col += 8 + g
    mem_end = col + (mib_w + 4 if p.wide else 6)
    col = mem_end + g
    time_end = col + 11
    if p.wide:
        col = time_end + g
    out.items.append(Rect(0, p.y, p.width, p.lh))
    p.text(p.x0, "GPU")
    if p.roomy:
        p.text(p.col(pid_end), "PID", right=True)
    p.text(p.col(user_col), "USER")
    p.text(p.col(mem_end), "MEM", right=True)
    if p.wide:
        p.text(p.col(time_end), "TIME", right=True)
    p.text(p.col(col), "COMMAND")
    p.line()
    for q in s.procs[:rows]:
        p.text(p.x0, _or_dash(q.gpu))
        if p.roomy:
            p.text(p.col(pid_end), str(q.pid), right=True)
        p.text(p.col(user_col), clip(q.user or "–", 8))
        mem_text = _or_dash(q.mem, "{} MiB") if p.wide else f"{_gib(q.mem)}G"
        p.text(p.col(mem_end), mem_text, right=True)
        if p.wide:
            p.text(p.col(time_end), q.etime or "–", right=True)
        p.text(p.col(col), clip(q.command or "–", p.cols - col))
        p.line()
    if rows < count:
        p.text(p.x0, f"+{count - rows} more processes", "dim")


def _gib(mib: int | None) -> str:
    return "–" if mib is None else f"{mib / 1024:.1f}"


def _advice(v: HostState) -> str:
    if v.error_kind == "auth":
        return f"Not retrying. Reconnect to try again, or check `ssh {v.target}` in a terminal."
    if v.error_kind == "cancelled":
        return "Not retrying. Reconnect to log in again."
    if v.error_kind == "hostkey":
        return f"Not retrying. Run `ssh {v.target}` in a terminal once to verify the host key."
    if v.error_kind == "noproc":
        return "This server is not supported (no /proc)."
    if v.retry_in is not None:
        return f"Retrying in {v.retry_in}s (attempt {v.attempt}). Other tabs keep updating."
    return f"Reconnecting (attempt {v.attempt}). Other tabs keep updating."


def _problem_screen(p: _Page, v: HostState, button_h: int) -> None:
    """Connection trouble, in the same plain text style as the host screen."""
    out = p.out
    parts = [(v.name, "bold")] + ([(v.target, "dim")] if p.wide else [])
    if v.state == "connecting" and not v.attempt:
        p.host_line(parts, "connecting")
        p.line()
        p.text(p.x0, "Connecting…", "dim")
        p.line()
    else:
        last = f" · last data {fmt_ago(v.age)}" if v.age is not None else ""
        p.host_line(parts, "disconnected" + last, "error")
        p.line()
        wrap_cols = max(1, p.cols)
        for line in textwrap.wrap(v.error, wrap_cols) + textwrap.wrap(_advice(v), wrap_cols):
            p.text(p.x0, line)
            p.line()
        p.line()
        actions = [("reconnect", "Reconnect now  Ctrl+R")]
        if not v.local:
            actions.append(("edit", "Edit server  Ctrl+E"))
        x = p.x0
        for action, label in actions:
            out.buttons.append(Button(x, p.y, action, label))
            if p.roomy:
                x += (len(label) + 4) * p.cw
            else:  # too narrow for two buttons side by side
                p.y += button_h + 4
        if p.roomy:
            p.y += button_h
    out.min_height = p.y + PAD_Y


def _meter(frac: float) -> str:
    filled = round(min(max(frac, 0.0), 1.0) * 10)
    return "█" * filled + "░" * (10 - filled)


def tooltip(v: HostState) -> str:
    """Pango markup for the tab tooltip: the host's latest sample at a glance."""
    s = v.sample
    if v.state != "connected" or not s:
        last = f" · last data {fmt_ago(v.age)}" if v.age is not None else ""
        lines = [f"{v.name}  {v.state}{last}"] + ([v.error] if v.error else [])
    else:
        width = 42
        head = f"connected · {len(s.cores)} cores"
        cpu = f"CPU   {_or_dash(s.cpu, '{:.1f}%')}"
        load = "load {:.2f} {:.2f} {:.2f}".format(*s.load)
        used = max(0, s.mem_total_kb - s.mem_available_kb)
        frac = used / s.mem_total_kb if s.mem_total_kb else 0
        lines = [
            f"{v.name}  {head:>{max(width - len(v.name) - 2, len(head))}}",
            f"{cpu}  {load:>{max(0, width - len(cpu) - 2)}}",
            f"MEM   {_meter(frac)}   {fmt_gib(used)}/{fmt_gib(s.mem_total_kb)}",
        ]
        # Bars are for memory only; utilisation is just a number.
        for x in s.gpus or []:
            known = x.mem_used is not None and x.mem_total
            mem = f"{_gib(x.mem_used)}/{_gib(x.mem_total)}G"
            lines.append(
                f"GPU {x.index} {_meter(x.mem_used / x.mem_total if known else 0)}"
                f"   {mem:>10}  {_or_dash(x.util, '{}%'):>4}"
            )
    return "<tt>" + html.escape("\n".join(lines)) + "</tt>"
