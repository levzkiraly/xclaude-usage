"""
Main Window
============

Native GTK3 window showing account info and usage bars - no embedded
browser, no HTML/CSS/JS, no JS<->Python bridge (see MIGRATION_PLAN.md
"popup.py -> main_window.py").

A decorated, resizable, ordinary top-level window - taskbar/pager/
alt-tab visible, full content.
"""
from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Pango', '1.0')
from gi.repository import Gio, Gtk, Pango

from .bars import UsageBarWidget
from .claude_cli import CHANGELOG_URL, find_installations
from .formatting import divider_positions, elapsed_pct, expand_popup_fields, field_period, format_credits, popup_label, time_until
from .i18n import T
from .settings import POPUP_FIELDS

__all__ = ['MainWindow']

if TYPE_CHECKING:
    from .cache import CacheSnapshot

WINDOW_TITLE = 'Xclaude Usage'
_DEFAULT_WIDTH = 340
_DEFAULT_HEIGHT = 400
_STATUS_MAX_WIDTH_CHARS = 40


def _usage_entries(usage: dict[str, Any]) -> list[tuple[str, dict[str, Any] | None, int | None]]:
    """Return ``(label, data, period)`` tuples from the given usage data."""
    fields = expand_popup_fields(POPUP_FIELDS, usage)
    return [(popup_label(key), usage.get(key), field_period(key)) for key in fields]


def _heading(text: str) -> Gtk.Label:
    label = Gtk.Label(label=text)
    label.set_xalign(0)
    label.get_style_context().add_class('heading')
    return label


def _dim_label(text: str) -> Gtk.Label:
    label = Gtk.Label(label=text)
    label.set_xalign(0)
    label.get_style_context().add_class('dim-label')
    return label


class MainWindow(Gtk.ApplicationWindow):
    """The application's main window."""

    def __init__(self, application: Gtk.Application) -> None:
        super().__init__(application=application, title=WINDOW_TITLE)
        self.set_default_size(_DEFAULT_WIDTH, _DEFAULT_HEIGHT)
        self.set_resizable(True)

        # The status line carries error messages of arbitrary length.  Without
        # ellipsizing, their width becomes the window's minimum width - the
        # window then grows to fit an error and cannot be narrowed again while
        # it shows.  max-width-chars additionally caps the natural width.
        self._status_label = _dim_label('')
        self._status_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._status_label.set_max_width_chars(_STATUS_MAX_WIDTH_CHARS)

        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        root_box.set_border_width(8)
        self.add(root_box)
        self._root_box = root_box

        self._menu_button = Gtk.MenuButton()
        self._menu_button.set_menu_model(self._build_menu())
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        title_label = _heading(T['popup_title'])
        header.pack_start(title_label, True, True, 0)
        header.pack_end(self._menu_button, False, False, 0)
        root_box.pack_start(header, False, False, 0)

        self._content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root_box.pack_start(self._content_box, True, True, 0)

        self.show_all()

    def _build_menu(self) -> Gio.Menu:
        """Build the app-actions menu, surfaced via the header's menu button.

        References ``app.*`` actions registered by ``XclaudeUsageApp`` -
        this replaces ``pystray.Menu`` now that the tray icon is
        deferred (see MIGRATION_PLAN.md "app.py").
        """
        menu = Gio.Menu()
        menu.append(T['autostart'], 'app.toggle-autostart')

        # Each test entry is disabled unless its event command is configured in
        # the settings file.  A GMenu item carries no tooltip, so the always-
        # enabled help entry in its own section is what explains the greying out.
        test_items = Gio.Menu()
        test_items.append(T['test_reset_5h'], 'app.test-reset-5h')
        test_items.append(T['test_reset_7d'], 'app.test-reset-7d')
        test_items.append(T['test_threshold_5h'], 'app.test-threshold-5h')
        test_items.append(T['test_threshold_7d'], 'app.test-threshold-7d')
        test_items.append(T['test_startup'], 'app.test-startup')

        test_help = Gio.Menu()
        test_help.append(T['test_commands_help'], 'app.open-event-commands-docs')

        test_menu = Gio.Menu()
        test_menu.append_section(None, test_items)
        test_menu.append_section(None, test_help)
        menu.append_submenu(T['test_commands'], test_menu)

        menu.append(T['restart'], 'app.restart')
        menu.append(T['menu_project'], 'app.open-project')
        menu.append(T['quit'], 'app.quit')
        return menu

    # -- Content ------------------------------------------------------------

    def refresh(self, snap: CacheSnapshot, next_poll_time: float | None) -> None:
        """Rebuild the content area from the current cache snapshot."""
        for child in self._content_box.get_children():
            self._content_box.remove(child)

        if snap.profile:
            self._content_box.pack_start(self._build_account_section(snap.profile), False, False, 0)

        if snap.usage:
            usage_section = self._build_usage_section(snap.usage)
            if usage_section is not None:
                self._content_box.pack_start(usage_section, False, False, 0)

            extra_section = self._build_extra_usage_section(snap.usage)
            if extra_section is not None:
                self._content_box.pack_start(extra_section, False, False, 0)

        self._content_box.pack_start(self._build_claude_code_section(), False, False, 0)

        self.tick_status(snap, next_poll_time)
        self._content_box.pack_start(self._status_label, False, False, 0)

        self._content_box.show_all()

    def tick_status(self, snap: CacheSnapshot, next_poll_time: float | None) -> None:
        """Update only the status line's text - called every second so the
        "updated N ago" / "next update in N" text keeps counting between
        actual data refreshes."""
        status_text = self._status_text(snap, next_poll_time)
        self._status_label.set_text(status_text)
        self._status_label.set_tooltip_text(status_text or None)

    def _build_account_section(self, profile: dict[str, Any]) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.pack_start(_heading(T['account']), False, False, 0)

        account = profile.get('account', {})
        org = profile.get('organization', {})
        email = account.get('email', '')
        plan = org.get('organization_type', '').replace('_', ' ').title()

        grid = Gtk.Grid(column_spacing=8, row_spacing=2)
        grid.attach(_dim_label(T['email']), 0, 0, 1, 1)
        grid.attach(Gtk.Label(label=email, xalign=0), 1, 0, 1, 1)
        grid.attach(_dim_label(T['plan']), 0, 1, 1, 1)
        grid.attach(Gtk.Label(label=plan, xalign=0), 1, 1, 1, 1)
        box.pack_start(grid, False, False, 0)
        return box

    def _build_usage_section(self, usage: dict[str, Any]) -> Gtk.Widget | None:
        rows = []
        for label, entry, period in _usage_entries(usage):
            if not entry or entry.get('utilization') is None:
                continue

            pct = entry.get('utilization', 0) or 0
            resets_at = entry.get('resets_at', '')
            time_pct = elapsed_pct(resets_at, period) if period else None
            warn = pct >= 100 or (time_pct is not None and pct > time_pct)
            marker_rel = max(0.0, min(1.0, time_pct / 100)) if time_pct is not None else None
            dividers = divider_positions(resets_at, period) if period else []
            rows.append((label, pct, warn, dividers, marker_rel, resets_at))

        if not rows:
            return None

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.pack_start(_heading(T['usage']), False, False, 0)

        for label, pct, warn, dividers, marker_rel, resets_at in rows:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)

            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            top.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
            top.pack_end(Gtk.Label(label=f'{pct:.0f}%'), False, False, 0)
            row.pack_start(top, False, False, 0)

            bar = UsageBarWidget()
            bar.set_data(pct / 100, dividers, marker_rel, warn)
            row.pack_start(bar, False, False, 0)

            reset_text = time_until(resets_at) if resets_at else ''
            if reset_text:
                row.pack_start(_dim_label(reset_text), False, False, 0)

            box.pack_start(row, False, False, 0)

        return box

    def _build_extra_usage_section(self, usage: dict[str, Any]) -> Gtk.Widget | None:
        extra_data = usage.get('extra_usage')
        if not extra_data or not extra_data.get('is_enabled'):
            return None

        limit = extra_data.get('monthly_limit', 0) or 0
        if limit <= 0:
            return None

        used = extra_data.get('used_credits', 0) or 0
        pct = used / limit * 100
        currency = extra_data.get('currency')
        decimal_places = extra_data.get('decimal_places')

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.pack_start(_heading(T['extra_usage']), False, False, 0)

        bar = UsageBarWidget()
        bar.set_data(pct / 100, [], None, False)
        box.pack_start(bar, False, False, 0)

        spent_text = T['extra_usage_spent'].format(
            used=format_credits(used, currency, decimal_places),
            limit=format_credits(limit, currency, decimal_places),
        )
        box.pack_start(_dim_label(spent_text), False, False, 0)
        return box

    def _build_claude_code_section(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.pack_start(_heading(T['claude_code']), False, False, 0)

        for installation in find_installations():
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            row.pack_start(Gtk.Label(label=installation.name, xalign=0), True, True, 0)
            row.pack_end(_dim_label(installation.version), False, False, 0)
            box.pack_start(row, False, False, 0)

        link = Gtk.LinkButton.new_with_label(CHANGELOG_URL, T['changelog'])
        link.set_halign(Gtk.Align.START)
        box.pack_start(link, False, False, 0)
        return box

    @staticmethod
    def _status_text(snap: CacheSnapshot, next_poll_time: float | None) -> str:
        if not snap.usage:
            if snap.last_error:
                return snap.last_error[:120]
            return T['status_refreshing']

        parts = []
        if snap.last_success_time is not None:
            elapsed = max(0.0, time.time() - snap.last_success_time)
            if elapsed < 60:
                parts.append(T['status_updated_s'].format(s=int(elapsed)))
            else:
                minutes = int(elapsed // 60)
                parts.append(T['status_updated'].format(duration=T['duration_m'].format(m=minutes)))

        if snap.refreshing:
            parts.append(T['status_refreshing'])
        elif next_poll_time is not None:
            remaining = max(0.0, next_poll_time - time.time())
            minutes, seconds = divmod(int(remaining), 60)
            if minutes >= 60:
                duration = T['duration_hm'].format(h=minutes // 60, m=minutes % 60)
            elif minutes:
                duration = T['duration_m'].format(m=minutes)
            else:
                duration = T['duration_s'].format(s=seconds)
            parts.append(T['status_next_update'].format(duration=duration))

        if snap.last_error:
            parts.append(snap.last_error[:120])

        return ' - '.join(parts) if parts else ''
