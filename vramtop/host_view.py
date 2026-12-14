"""The host screen widget: paints a Layout with cairo and Pango, places the real buttons."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Adw, GLib, Gtk, Pango, PangoCairo

from .layout import MIN_WIDTH, Bar, HostState, Layout, Rect, layout


def _rgb(color: str) -> tuple[float, float, float]:
    return tuple(int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))


# name: (dark theme, light theme)
COLORS = {
    "bg": (_rgb("#1e1e1e"), _rgb("#ffffff")),
    "text": (_rgb("#e6e6e6"), _rgb("#1e1e1e")),
    "dim": (_rgb("#a8a8a8"), _rgb("#5e5c64")),
    "empty": (_rgb("#333333"), _rgb("#e6e6e6")),
    "accent": (_rgb("#62a0ea"), _rgb("#1c71d8")),
    "gray": (_rgb("#7c828a"), _rgb("#868d96")),
    "warn": (_rgb("#f8e45c"), _rgb("#a51d2d")),
    "error": (_rgb("#ff7b63"), _rgb("#c01c28")),
    "header": (_rgb("#2b2b2b"), _rgb("#ededed")),
}
TEXT_COLOR = {"": "text", "bold": "text", "dim": "dim", "warn": "warn", "error": "error"}


def font(px: int, bold: bool = False) -> Pango.FontDescription:
    description = Pango.FontDescription.from_string("monospace")
    description.set_absolute_size(px * Pango.SCALE)
    if bold:
        description.set_weight(Pango.Weight.BOLD)
    return description


def paint(cr, lay: Layout, dark: bool, make_layout) -> None:
    """Paint `lay`. `make_layout(text)` returns a Pango layout for the target."""
    color = {name: pair[0 if dark else 1] for name, pair in COLORS.items()}
    fonts = (font(lay.font_px), font(lay.font_px, bold=True))
    for item in lay.items:
        if isinstance(item, Rect):
            cr.set_source_rgb(*color["header"])
            cr.rectangle(item.x, item.y, item.w, item.h)
            cr.fill()
        elif isinstance(item, Bar):
            # Whole pixels: flat, square-edged rectangles with no blurred borders.
            x, y, w = round(item.x), round(item.y), round(item.w)
            cr.set_source_rgb(*color["empty"])
            cr.rectangle(x, y, w, item.h)
            cr.fill()
            cr.set_source_rgba(*color["accent" if item.accent else "gray"], 0.4 if lay.stale else 1)
            cr.rectangle(x, y, round(w * item.frac), item.h)
            cr.fill()
        else:
            text = make_layout(item.text)
            text.set_font_description(fonts[item.style in ("bold", "warn", "error")])
            width, height = text.get_pixel_size()
            # Old data is drawn dim; only the error colour keeps standing out.
            style = "dim" if lay.stale and item.style != "error" else item.style
            cr.set_source_rgb(*color[TEXT_COLOR[style]])
            cr.move_to(round(item.x - width if item.right else item.x),
                       item.y + (lay.line_h - height) // 2)  # fmt: skip
            PangoCairo.show_layout(cr, text)


class HostView(Gtk.Overlay):
    """Draws one host. `on_action(name)` is called for its buttons: cores, reconnect, edit."""

    # The last allocation of any host view. All tabs get the same one, and a hidden tab
    # needs it to keep its minimum size right.
    size = (920.0, 600.0)

    def __init__(self, on_action):
        super().__init__()
        self.state: HostState | None = None
        self._sync_source = 0
        self._char_widths: dict[int, float] = {}
        self.area = Gtk.DrawingArea(hexpand=True, vexpand=True)
        self.area.set_draw_func(self._draw)
        self.area.connect("resize", self._on_resize)
        self.area.connect("notify::scale-factor", lambda *_args: self._char_widths.clear())
        self.connect("destroy", self._on_destroy)
        self.set_child(self.area)
        self.buttons: dict[str, Gtk.Button] = {}
        # Never shown; tells the layout how tall a button is. The real buttons cannot be
        # asked: a hidden widget measures as zero and a placed one includes its margin.
        self._probe = Gtk.Button(label="Ag")
        self._probe.add_css_class("host-button")
        for action in ("cores", "reconnect", "edit"):
            button = Gtk.Button(halign=Gtk.Align.START, valign=Gtk.Align.START, visible=False)
            button.add_css_class("host-button")
            button.connect("clicked", lambda _button, name=action: on_action(name))
            self.add_overlay(button)
            self.buttons[action] = button

    def _on_destroy(self, _widget) -> None:
        if self._sync_source:
            GLib.source_remove(self._sync_source)
            self._sync_source = 0

    def update(self, state: HostState) -> None:
        self.state = state
        self._sync()
        self.area.queue_draw()

    def _char_w(self, font_px: int) -> float:
        cached = self._char_widths.get(font_px)
        if cached is not None:
            return cached
        probe = self.area.create_pango_layout("0" * 20)
        probe.set_font_description(font(font_px))
        width = probe.get_size()[0] / Pango.SCALE / 20
        self._char_widths[font_px] = width
        return width

    def _layout(self, width: float, height: float) -> Layout:
        button_h = max(self._probe.measure(Gtk.Orientation.VERTICAL, -1)[0], 26)
        return layout(self.state, width, height, self._char_w, button_h)

    def _sync(self) -> bool:
        """Make the minimum size and the button positions follow the layout."""
        self._sync_source = 0
        if self.state:
            lay = self._layout(*HostView.size)
            # The window cannot get smaller than this: CPU, MEM and GPU rows always fit.
            self.area.set_size_request(MIN_WIDTH, lay.min_height)
            spots = {b.action: b for b in lay.buttons}
            for action, button in self.buttons.items():
                spot = spots.get(action)
                button.set_visible(spot is not None)
                if spot:
                    button.set_label(spot.label)
                    button.set_margin_start(int(spot.x))
                    button.set_margin_top(int(spot.y))
        return GLib.SOURCE_REMOVE

    def _on_resize(self, _area, width: int, height: int) -> None:
        if width <= 0 or height <= 0:
            return
        HostView.size = (float(width), float(height))
        if not self._sync_source:  # widgets must not change during size allocation
            self._sync_source = GLib.idle_add(self._sync)

    def _draw(self, area, cr, width: int, height: int) -> None:
        dark = Adw.StyleManager.get_default().get_dark()  # follows the system theme
        cr.set_source_rgb(*COLORS["bg"][0 if dark else 1])
        cr.paint()
        if self.state:
            paint(cr, self._layout(width, height), dark, area.create_pango_layout)
