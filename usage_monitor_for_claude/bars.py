"""
Usage Bar Widget
=================

A ``Gtk.DrawingArea`` + Cairo widget rendering one quota bar: a filled
proportion, static divider ticks, and an animated reset-time marker
tick.  Reuses the fill/marker math the (deferred) tray-icon bitmap
drawing already needed, rendered natively instead of through an
embedded HTML/CSS layer - see MIGRATION_PLAN.md "bars.py".
"""
from __future__ import annotations

import cairo  # noqa: F401  # required so PyGObject's Cairo foreign-struct converter is registered
                            # and so PyInstaller bundles pycairo's native module - without this
                            # explicit import, a frozen build fails at draw time with
                            # "TypeError: Couldn't find foreign struct converter for 'cairo.Context'"
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk

from .settings import BAR_BG, BAR_DIVIDER, BAR_FG, BAR_FG_WARN, BAR_MARKER

__all__ = ['UsageBarWidget']

_BAR_HEIGHT = 10
_MARKER_WIDTH = 2
_DIVIDER_WIDTH = 1


def _parse_color(value: str) -> tuple[float, float, float, float]:
    """Parse a CSS-style hex color (``#rgb``, ``#rgba``, ``#rrggbb``, ``#rrggbbaa``) into 0-1 floats."""
    text = value.lstrip('#')
    if len(text) in (3, 4):
        text = ''.join(ch * 2 for ch in text)
    if len(text) == 6:
        text += 'ff'
    r = int(text[0:2], 16) / 255
    g = int(text[2:4], 16) / 255
    b = int(text[4:6], 16) / 255
    a = int(text[6:8], 16) / 255
    return r, g, b, a


_BG = _parse_color(BAR_BG)
_FG = _parse_color(BAR_FG)
_FG_WARN = _parse_color(BAR_FG_WARN)
_DIVIDER = _parse_color(BAR_DIVIDER)
_MARKER = _parse_color(BAR_MARKER)


class UsageBarWidget(Gtk.DrawingArea):
    """A single quota usage bar: fill, dividers, and a reset-time marker."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(-1, _BAR_HEIGHT)
        self.set_hexpand(True)
        self._fill_pct = 0.0
        self._dividers: list[float] = []
        self._marker_rel: float | None = None
        self._warn = False
        self.connect('draw', self._on_draw)

    def set_data(self, fill_pct: float, dividers: list[float], marker_rel: float | None, warn: bool) -> None:
        """Update the bar's state and request a redraw.

        Parameters
        ----------
        fill_pct : float
            Fill fraction in the range 0.0-1.0.
        dividers : list[float]
            Divider tick positions, each in the range 0.0-1.0.
        marker_rel : float or None
            Reset-time marker position in the range 0.0-1.0, or None to hide it.
        warn : bool
            Use the warning fill color instead of the normal one.
        """
        self._fill_pct = max(0.0, min(1.0, fill_pct))
        self._dividers = dividers
        self._marker_rel = None if marker_rel is None else max(0.0, min(1.0, marker_rel))
        self._warn = warn
        self.queue_draw()

    def _on_draw(self, _widget: Gtk.DrawingArea, cr) -> bool:
        width = self.get_allocated_width()
        height = self.get_allocated_height()

        cr.set_source_rgba(*_BG)
        cr.rectangle(0, 0, width, height)
        cr.fill()

        fill_width = width * self._fill_pct
        if fill_width > 0:
            cr.set_source_rgba(*(_FG_WARN if self._warn else _FG))
            cr.rectangle(0, 0, fill_width, height)
            cr.fill()

        cr.set_source_rgba(*_DIVIDER)
        for rel in self._dividers:
            x = width * rel
            cr.rectangle(x - _DIVIDER_WIDTH / 2, 0, _DIVIDER_WIDTH, height)
            cr.fill()

        if self._marker_rel is not None:
            cr.set_source_rgba(*_MARKER)
            x = width * self._marker_rel
            cr.rectangle(max(0.0, x - _MARKER_WIDTH / 2), 0, _MARKER_WIDTH, height)
            cr.fill()

        return False
