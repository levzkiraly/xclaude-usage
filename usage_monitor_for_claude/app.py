"""
Application
=============

``Gtk.Application`` orchestrating adaptive polling, alerts, and the
app-actions menu.  Replaces ``pystray.Icon.run()`` as the app's main
loop and ``pystray.Menu`` as its action surface now that the tray icon
is deferred - see MIGRATION_PLAN.md "app.py" for why this is a
substantial rewrite, not a straight port.
"""
from __future__ import annotations

import math
import sys
import time
import traceback
import webbrowser
from datetime import datetime, timedelta, timezone
from typing import Any

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, Gio, GLib, Gtk

from .api import api_headers
from .autostart import is_autostart_enabled, set_autostart, sync_autostart_path
from .cache import UsageCache
from .claude_cli import EVENT_COMMANDS_DOCS_URL, PROJECT_URL
from .command import run_event_command
from .formatting import elapsed_pct, field_period, format_credits, parse_field_name, popup_label
from .i18n import T
from .idle import get_idle_seconds, is_workstation_locked
from .main_window import MainWindow
from .notifications import notify
from .settings import (
    ALERT_TIME_AWARE, ALERT_TIME_AWARE_BELOW, IDLE_PAUSE,
    ON_RESET_COMMAND, ON_STARTUP_COMMAND, ON_THRESHOLD_COMMAND,
    POLL_ERROR, POLL_FAST, POLL_FAST_EXTRA, POLL_INTERVAL, get_alert_thresholds,
)

__all__ = ['XclaudeUsageApp', 'crash_log']

APPLICATION_ID = 'io.github.levzkiraly.xclaude-usage'

# Seconds after a reset at which to place the confirming poll.  A small buffer
# absorbs minor timing differences (clocks, caches, server-side propagation).
RESET_BUFFER = 5

# How often the idle-aware poll scheduler re-evaluates state.  Independent of
# the poll interval itself - this is the granularity of the state machine,
# not the API call frequency.
TICK_SECONDS = 1


def _future_iso(**kwargs: float) -> str:
    """Return an ISO 8601 timestamp offset from now by the given timedelta kwargs."""
    return (datetime.now(timezone.utc) + timedelta(**kwargs)).isoformat()


def _align_to_reset(interval: int, next_reset: float | None) -> tuple[int, bool]:
    """Shift the next poll so the confirming poll lands just after the reset.

    Every returned interval stays at or above ``POLL_FAST`` (the cache
    cooldown), so the reset is caught without polling faster.  The poll before
    the reset is pulled forward to ``POLL_FAST`` seconds before it; from there
    the confirming poll lands ``RESET_BUFFER`` seconds after the reset.  When
    the current poll is already too close to pull the previous one forward
    without breaking the cooldown, the confirming poll is committed directly.

    Parameters
    ----------
    interval : int
        The normal cadence interval before reset alignment.
    next_reset : float or None
        Seconds until the nearest upcoming reset, or None.

    Returns
    -------
    tuple[int, bool]
        The (possibly adjusted) interval and whether alignment engaged.
    """
    if next_reset is None or next_reset <= 0:
        return interval, False

    danger = POLL_FAST - RESET_BUFFER          # last window where a poll can no longer be exact
    post = int(next_reset) + RESET_BUFFER      # offset that lands the poll just after the reset

    if next_reset <= danger:
        return POLL_FAST, True

    if post <= interval * 1.5:
        return post, True

    if next_reset < interval + danger:
        pre = int(next_reset) - danger
        return (pre if pre >= POLL_FAST else post), True

    return interval, False


class XclaudeUsageApp(Gtk.Application):
    """``Gtk.Application`` orchestrating polling, alerts, and the main window."""

    def __init__(self) -> None:
        # NON_UNIQUE: single-instance enforcement is handled explicitly by
        # single_instance.py, called before this app is constructed - see
        # MIGRATION_PLAN.md "Single-instance vs. GApplication uniqueness".
        # GApplication's own D-Bus uniqueness negotiation would otherwise
        # silently hand off a second launch to the primary instance before
        # this process ever gets to run that check.
        super().__init__(application_id=APPLICATION_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)

        self.window: MainWindow | None = None
        self.cache = UsageCache()

        self._last_response: dict[str, Any] = {}
        self._prev_utilization: dict[str, float] = {}
        self._prev_account_uuid: str | None = None
        self._first_update_done = False
        self._notified_thresholds: dict[str, float] = {}
        self._fast_polls_remaining = 0
        self._idle_reset_pending = False
        self._away_since: float | None = None
        self._deferred_notifications: dict[str, tuple[str, str]] = {}
        self._next_poll_time: float | None = None
        self.restart_requested = False

    # -- GApplication lifecycle ------------------------------------------

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)

        # Stable WM_CLASS, set once before any window is realized.
        GLib.set_prgname('xclaude-usage')
        Gdk.set_program_class('Xclaude')

        self._register_actions()

    def do_activate(self) -> None:
        if self.window is None:
            self.window = MainWindow(self)
            self.window.connect('destroy', self._on_window_destroy)
            GLib.idle_add(self._startup_sequence)
        else:
            self.window.present()

    def _on_window_destroy(self, _window: Gtk.Widget) -> None:
        self.window = None
        self.quit()

    def _startup_sequence(self) -> bool:
        """One-shot startup work, run once the main loop is already spinning."""
        if getattr(sys, 'frozen', False):
            sync_autostart_path()

        if not api_headers():
            notify(f"{T['warn_no_token']}\n{T['warn_login']}", T['popup_title'])

        self.cache.ensure_profile()
        self._poll_now()
        GLib.timeout_add_seconds(TICK_SECONDS, self._tick)
        return GLib.SOURCE_REMOVE

    # -- Actions (replaces pystray.Menu, see MIGRATION_PLAN.md) ----------

    def _register_actions(self) -> None:
        def add(name: str, callback, *, enabled: bool = True) -> None:
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            action.set_enabled(enabled)
            self.add_action(action)

        add('restart', self._on_restart)
        add('open-project', self._on_open_project)
        add('open-event-commands-docs', self._on_open_event_commands_docs)
        add('quit', self._on_quit)
        add('test-reset-5h', self._on_test_reset_5h, enabled=bool(ON_RESET_COMMAND))
        add('test-reset-7d', self._on_test_reset_7d, enabled=bool(ON_RESET_COMMAND))
        add('test-threshold-5h', self._on_test_threshold_5h, enabled=bool(ON_THRESHOLD_COMMAND))
        add('test-threshold-7d', self._on_test_threshold_7d, enabled=bool(ON_THRESHOLD_COMMAND))
        add('test-startup', self._on_test_startup, enabled=bool(ON_STARTUP_COMMAND))

        autostart_action = Gio.SimpleAction.new_stateful(
            'toggle-autostart', None, GLib.Variant.new_boolean(is_autostart_enabled()),
        )
        autostart_action.connect('activate', self._on_toggle_autostart)
        self.add_action(autostart_action)

    def _on_toggle_autostart(self, action: Gio.SimpleAction, _param: None) -> None:
        new_state = not action.get_state().get_boolean()
        set_autostart(new_state)
        action.set_state(GLib.Variant.new_boolean(new_state))

    def _on_restart(self, action: Gio.SimpleAction, param: None) -> None:
        self.restart_requested = True
        self._on_quit(action, param)

    def _on_open_project(self, _action: Gio.SimpleAction, _param: None) -> None:
        webbrowser.open(PROJECT_URL)

    def _on_open_event_commands_docs(self, _action: Gio.SimpleAction, _param: None) -> None:
        webbrowser.open(EVENT_COMMANDS_DOCS_URL)

    def _on_quit(self, _action: Gio.SimpleAction, _param: None) -> None:
        self.quit()

    def _on_test_reset_5h(self, _action: Gio.SimpleAction, _param: None) -> None:
        run_event_command(ON_RESET_COMMAND, {
            'USAGE_MONITOR_EVENT': 'reset',
            'USAGE_MONITOR_VARIANT': 'five_hour',
            'USAGE_MONITOR_UTILIZATION': '0',
            'USAGE_MONITOR_PREV_UTILIZATION': '95',
            'USAGE_MONITOR_UTILIZATION_FIVE_HOUR': '0',
            'USAGE_MONITOR_UTILIZATION_SEVEN_DAY': '45',
            'USAGE_MONITOR_RESETS_AT': _future_iso(hours=5),
            'USAGE_MONITOR_TITLE': T['notify_reset_title'],
            'USAGE_MONITOR_MESSAGE': T['notify_reset'],
        })

    def _on_test_reset_7d(self, _action: Gio.SimpleAction, _param: None) -> None:
        run_event_command(ON_RESET_COMMAND, {
            'USAGE_MONITOR_EVENT': 'reset',
            'USAGE_MONITOR_VARIANT': 'seven_day',
            'USAGE_MONITOR_UTILIZATION': '0',
            'USAGE_MONITOR_PREV_UTILIZATION': '99',
            'USAGE_MONITOR_UTILIZATION_FIVE_HOUR': '12',
            'USAGE_MONITOR_UTILIZATION_SEVEN_DAY': '0',
            'USAGE_MONITOR_RESETS_AT': _future_iso(days=7),
            'USAGE_MONITOR_TITLE': T['notify_reset_title'],
            'USAGE_MONITOR_MESSAGE': T['notify_reset'],
        })

    def _on_test_threshold_5h(self, _action: Gio.SimpleAction, _param: None) -> None:
        run_event_command(ON_THRESHOLD_COMMAND, {
            'USAGE_MONITOR_EVENT': 'threshold',
            'USAGE_MONITOR_VARIANT': 'five_hour',
            'USAGE_MONITOR_UTILIZATION': '82',
            'USAGE_MONITOR_THRESHOLD': '80',
            'USAGE_MONITOR_RESETS_AT': _future_iso(hours=3),
            'USAGE_MONITOR_TITLE': T['notify_threshold_title'],
            'USAGE_MONITOR_MESSAGE': T['notify_threshold_generic'].format(label=popup_label('five_hour'), pct='82'),
        })

    def _on_test_threshold_7d(self, _action: Gio.SimpleAction, _param: None) -> None:
        run_event_command(ON_THRESHOLD_COMMAND, {
            'USAGE_MONITOR_EVENT': 'threshold',
            'USAGE_MONITOR_VARIANT': 'seven_day',
            'USAGE_MONITOR_UTILIZATION': '81',
            'USAGE_MONITOR_THRESHOLD': '80',
            'USAGE_MONITOR_RESETS_AT': _future_iso(days=4),
            'USAGE_MONITOR_TITLE': T['notify_threshold_title'],
            'USAGE_MONITOR_MESSAGE': T['notify_threshold_generic'].format(label=popup_label('seven_day'), pct='81'),
        })

    def _on_test_startup(self, _action: Gio.SimpleAction, _param: None) -> None:
        run_event_command(ON_STARTUP_COMMAND, {
            'USAGE_MONITOR_EVENT': 'startup',
            'USAGE_MONITOR_UTILIZATION_FIVE_HOUR': '0',
            'USAGE_MONITOR_RESETS_AT_FIVE_HOUR': '',
            'USAGE_MONITOR_UTILIZATION_SEVEN_DAY': '45',
            'USAGE_MONITOR_RESETS_AT_SEVEN_DAY': _future_iso(days=3),
        })

    # -- Update orchestration --------------------------------------------

    def update(self) -> None:
        """Request a data refresh from the cache and process the result."""
        result = self.cache.update()
        if result.data is None:
            return

        self._last_response = result.data
        self._refresh_window()

        if result.token_refresh and result.token_refresh.updated:
            notify(
                T['notify_update'].format(old=result.token_refresh.old_version, new=result.token_refresh.new_version),
                T['notify_update_title'],
            )

        if 'error' in result.data:
            return

        # Detect account switch: re-fetch profile if the access token changed, then compare UUIDs.
        self.cache.ensure_profile()
        current_profile = self.cache.profile
        current_account_uuid = current_profile.get('account', {}).get('uuid') if isinstance(current_profile, dict) else None
        if self._prev_account_uuid is not None and current_account_uuid is not None and current_account_uuid != self._prev_account_uuid:
            email = current_profile.get('account', {}).get('email', '')
            message = T['notify_account_switched'].format(email=email) if email else T['notify_account_switched_title']
            self._notify_or_defer('account_switched', message, T['notify_account_switched_title'])
            self._prev_utilization = {}
            self._notified_thresholds = {}
            self._prev_account_uuid = current_account_uuid
            return
        self._prev_account_uuid = current_account_uuid

        quota_fields: dict[str, float] = {}
        for key, value in result.data.items():
            if key == 'extra_usage':
                continue
            if isinstance(value, dict) and 'utilization' in value:
                quota_fields[key] = value.get('utilization', 0) or 0

        for key, pct in quota_fields.items():
            prev = self._prev_utilization.get(key)
            if prev is None:
                continue

            parsed = parse_field_name(key)
            if parsed is None:
                continue

            _, unit, _ = parsed
            reset_threshold = 95 if unit == 'hour' else 98
            any_blocking = any(other_pct >= 99 for other_key, other_pct in quota_fields.items() if other_key != key)

            if prev > reset_threshold and pct < prev and not any_blocking:
                self._notify_or_defer('reset', T['notify_reset'], T['notify_reset_title'])

        for key, pct in quota_fields.items():
            prev = self._prev_utilization.get(key)
            if prev is not None and pct < prev:
                self._run_reset_command(key, pct, prev, data=result.data, entry=result.data.get(key, {}))
                self._idle_reset_pending = False

        self._check_threshold_alerts(result.data)

        icon_top_key = 'five_hour'
        icon_top_pct = quota_fields.get(icon_top_key, 0)
        icon_top_prev = self._prev_utilization.get(icon_top_key)
        if icon_top_prev is not None and icon_top_pct > icon_top_prev:
            self._fast_polls_remaining = POLL_FAST_EXTRA + 1
        elif self._fast_polls_remaining > 0:
            self._fast_polls_remaining -= 1

        self._prev_utilization = quota_fields

        if not self._first_update_done:
            self._run_startup_command(result.data)

        self._first_update_done = True

    def _refresh_window(self) -> None:
        if self.window is not None:
            self.window.refresh(self.cache.snapshot, self._next_poll_time)

    def _tick_window_status(self) -> None:
        """Re-render only the window's status line, so its "updated N ago" /
        "next update in N" counters advance between data refreshes."""
        if self.window is not None:
            self.window.tick_status(self.cache.snapshot, self._next_poll_time)

    # -- Notifications ----------------------------------------------------

    def _notify_or_defer(self, category: str, message: str, title: str) -> None:
        """Show a notification immediately, or defer it if the user is away."""
        if self._is_user_away():
            self._deferred_notifications[category] = (message, title)
        else:
            notify(message, title)

    def _flush_deferred_notifications(self) -> None:
        """Show all deferred notifications and clear the queue."""
        for message, title in self._deferred_notifications.values():
            notify(message, title)
        self._deferred_notifications.clear()

    def _check_threshold_alerts(self, data: dict[str, Any]) -> None:
        """Show a notification when usage crosses a configured threshold."""
        for variant_key, entry in data.items():
            if variant_key == 'extra_usage':
                continue
            if not isinstance(entry, dict) or entry.get('utilization') is None:
                continue

            pct = entry['utilization']
            thresholds = get_alert_thresholds(variant_key)
            if not thresholds:
                continue

            exceeded = [t for t in thresholds if pct >= t]
            highest_exceeded = max(exceeded) if exceeded else 0
            last_notified = self._notified_thresholds.get(variant_key, 0)

            if ALERT_TIME_AWARE and highest_exceeded > last_notified and highest_exceeded < ALERT_TIME_AWARE_BELOW:
                period = field_period(variant_key)
                if period:
                    time_pct = elapsed_pct(entry.get('resets_at'), period)
                    if time_pct is not None and pct <= time_pct:
                        self._notified_thresholds[variant_key] = highest_exceeded
                        continue

            if highest_exceeded > last_notified:
                title = T['notify_threshold_title']
                label = popup_label(variant_key)
                message = T['notify_threshold_generic'].format(label=label, pct=f'{pct:.0f}')
                self._notify_or_defer(f'threshold_{variant_key}', message, title)
                self._run_threshold_command(variant_key, pct, highest_exceeded, entry, title, message)
                self._notified_thresholds[variant_key] = highest_exceeded
            elif highest_exceeded < last_notified:
                self._notified_thresholds[variant_key] = highest_exceeded

        self._check_extra_usage_alerts(data)

    def _check_extra_usage_alerts(self, data: dict[str, Any]) -> None:
        """Show a notification when extra usage crosses a configured threshold."""
        extra = data.get('extra_usage')
        if not extra or not extra.get('is_enabled'):
            return

        limit = extra.get('monthly_limit', 0) or 0
        if limit <= 0:
            return

        used = extra.get('used_credits', 0) or 0
        pct = used / limit * 100

        thresholds = get_alert_thresholds('extra_usage')
        if not thresholds:
            return

        exceeded = [t for t in thresholds if pct >= t]
        highest_exceeded = max(exceeded) if exceeded else 0
        last_notified = self._notified_thresholds.get('extra_usage', 0)

        if highest_exceeded > last_notified:
            title = T['notify_threshold_title']
            currency = extra.get('currency')
            decimal_places = extra.get('decimal_places')
            used_text = format_credits(used, currency, decimal_places)
            limit_text = format_credits(limit, currency, decimal_places)
            message = T['notify_threshold_extra_usage'].format(pct=f'{pct:.0f}', used=used_text, limit=limit_text)
            self._notify_or_defer('threshold_extra_usage', message, title)
            self._run_threshold_command(
                'extra_usage', pct, highest_exceeded, extra, title, message,
                extra_used=used_text, extra_limit=limit_text,
            )
            self._notified_thresholds['extra_usage'] = highest_exceeded
        elif highest_exceeded < last_notified:
            self._notified_thresholds['extra_usage'] = highest_exceeded

    # -- Event commands -----------------------------------------------------

    def _run_startup_command(self, data: dict[str, Any]) -> None:
        if not ON_STARTUP_COMMAND:
            return

        env_vars: dict[str, str] = {'USAGE_MONITOR_EVENT': 'startup'}
        for key, entry in data.items():
            if key == 'extra_usage' or not isinstance(entry, dict) or 'utilization' not in entry:
                continue
            env_vars[f'USAGE_MONITOR_UTILIZATION_{key.upper()}'] = str(round(entry.get('utilization', 0) or 0))
            env_vars[f'USAGE_MONITOR_RESETS_AT_{key.upper()}'] = entry.get('resets_at') or ''

        extra = data.get('extra_usage') or {}
        if extra.get('is_enabled'):
            limit = extra.get('monthly_limit', 0) or 0
            used = extra.get('used_credits', 0) or 0
            currency = extra.get('currency')
            decimal_places = extra.get('decimal_places')
            env_vars['USAGE_MONITOR_EXTRA_USED'] = format_credits(used, currency, decimal_places)
            env_vars['USAGE_MONITOR_EXTRA_LIMIT'] = format_credits(limit, currency, decimal_places)

        run_event_command(ON_STARTUP_COMMAND, env_vars)

    def _run_reset_command(self, variant: str, pct: float, prev_pct: float, *, data: dict[str, Any], entry: dict[str, Any]) -> None:
        if not ON_RESET_COMMAND:
            return

        pct_5h = (data.get('five_hour') or {}).get('utilization', 0) or 0
        pct_7d = (data.get('seven_day') or {}).get('utilization', 0) or 0
        run_event_command(ON_RESET_COMMAND, {
            'USAGE_MONITOR_EVENT': 'reset',
            'USAGE_MONITOR_VARIANT': variant,
            'USAGE_MONITOR_UTILIZATION': str(round(pct)),
            'USAGE_MONITOR_PREV_UTILIZATION': str(round(prev_pct)),
            'USAGE_MONITOR_UTILIZATION_FIVE_HOUR': str(round(pct_5h)),
            'USAGE_MONITOR_UTILIZATION_SEVEN_DAY': str(round(pct_7d)),
            'USAGE_MONITOR_RESETS_AT': entry.get('resets_at', ''),
            'USAGE_MONITOR_TITLE': T['notify_reset_title'],
            'USAGE_MONITOR_MESSAGE': T['notify_reset'],
        })

    def _run_threshold_command(
        self, variant: str, pct: float, threshold: float,
        entry: dict[str, Any], title: str, message: str,
        *, extra_used: str = '', extra_limit: str = '',
    ) -> None:
        if not ON_THRESHOLD_COMMAND or not self._first_update_done:
            return

        env_vars = {
            'USAGE_MONITOR_EVENT': 'threshold',
            'USAGE_MONITOR_VARIANT': variant,
            'USAGE_MONITOR_UTILIZATION': str(round(pct)),
            'USAGE_MONITOR_THRESHOLD': str(round(threshold)),
            'USAGE_MONITOR_RESETS_AT': entry.get('resets_at', ''),
            'USAGE_MONITOR_TITLE': title,
            'USAGE_MONITOR_MESSAGE': message,
        }
        if extra_used:
            env_vars['USAGE_MONITOR_EXTRA_USED'] = extra_used
        if extra_limit:
            env_vars['USAGE_MONITOR_EXTRA_LIMIT'] = extra_limit

        run_event_command(ON_THRESHOLD_COMMAND, env_vars)

    # -- Polling ------------------------------------------------------------

    def _seconds_until_next_reset(self) -> float | None:
        """Return seconds until the earliest upcoming quota reset, or None."""
        now = datetime.now(timezone.utc)
        earliest = None
        for entry in self._last_response.values():
            if not isinstance(entry, dict) or not entry.get('resets_at'):
                continue
            try:
                reset_time = datetime.fromisoformat(entry['resets_at'])
                seconds = (reset_time - now).total_seconds()
                if seconds > 0 and (earliest is None or seconds < earliest):
                    earliest = seconds
            except Exception:
                continue

        return earliest

    def _calculate_poll_interval(self) -> int:
        """Determine the next poll interval based on current state."""
        data = self._last_response

        if data.get('rate_limited'):
            remaining = self.cache.rate_limit_remaining
            interval = max(math.ceil(remaining), POLL_INTERVAL) if remaining > 0 else POLL_INTERVAL
        elif 'error' in data:
            interval = POLL_ERROR
        elif self._fast_polls_remaining > 0:
            interval = POLL_FAST
        else:
            interval = POLL_INTERVAL

        next_reset = self._seconds_until_next_reset()
        interval, aligned = _align_to_reset(interval, next_reset)
        if aligned:
            self._fast_polls_remaining = max(self._fast_polls_remaining, 2)

        return interval

    def _is_user_away(self) -> bool:
        """Return True if the user is idle or the workstation is locked."""
        if is_workstation_locked():
            return True
        return IDLE_PAUSE > 0 and get_idle_seconds() >= IDLE_PAUSE

    def _poll_now(self) -> None:
        """Run one poll immediately and schedule the next one."""
        self.update()
        self._next_poll_time = time.time() + self._calculate_poll_interval()

        # update() rebuilt the window while _next_poll_time still held the
        # previous (now elapsed) deadline; restate the status line against the
        # deadline just scheduled.
        self._tick_window_status()

    def _tick(self) -> bool:
        """Re-evaluate polling state once per second.

        A simplified, GLib-timeout-driven re-expression of the original
        thread-based poll loop's idle/lock pause and reset-alignment
        behavior (see MIGRATION_PLAN.md "app.py") - pauses regular
        polling while the user is away, wakes briefly to catch an
        imminent quota reset when ``on_reset_command`` is configured,
        and flushes deferred notifications on return.
        """
        now = time.time()
        self._tick_window_status()

        if self._is_user_away():
            self._away_since = self._away_since or now

            if ON_RESET_COMMAND:
                next_reset = self._seconds_until_next_reset()
                if next_reset is not None:
                    self._idle_reset_pending = True
                    if next_reset <= RESET_BUFFER:
                        self._poll_now()
                elif self._idle_reset_pending and self._next_poll_time is not None and now >= self._next_poll_time:
                    self._poll_now()

            return GLib.SOURCE_CONTINUE

        if self._away_since is not None:
            self._away_since = None
            self._flush_deferred_notifications()

        if self._next_poll_time is None or now >= self._next_poll_time:
            self._poll_now()

        return GLib.SOURCE_CONTINUE


def crash_log(msg: str) -> None:
    """Log a crash to stderr (last-resort path - a GTK dialog needs a live
    main loop, which may itself be what crashed)."""
    print(f'Xclaude Usage - Error\n{msg[:2000]}', file=sys.stderr)
