"""
Idle Detection
===============

Detects user inactivity and workstation lock state on X11.

Idle time uses the XScreenSaver X extension via ``python-xlib``
(``root.screensaver_query_info().idle``), confirmed against the X.Org
``scrnsaverproto`` spec and python-xlib's own source - see
MIGRATION_PLAN.md "Verified sources consulted".

Lock state has no ratified freedesktop.org specification.  A small
cascade of known D-Bus interfaces is probed, in order of how
DE-independent they are, and cached once one answers.  If none answer
(e.g. a bare window-manager session with no screensaver service
running), lock state is reported as unknown and idle time alone drives
away-detection - this is a genuine, documented limit, not a bug.
"""
from __future__ import annotations

import os
from typing import Callable

__all__ = ['get_idle_seconds', 'is_workstation_locked']

_DBUS_TIMEOUT_MS = 2000

_display = None
_display_unavailable = False


def _get_display():
    """Return a cached X11 display connection, or None if unavailable.

    ``python-xlib`` is imported lazily here rather than at module level,
    so this module (and the rest of the app) stays importable even on a
    system where the ``python3-xlib`` package is missing - idle time
    then simply reports 0.0, consistent with "returns 0.0 on failure".
    """
    global _display, _display_unavailable
    if _display_unavailable:
        return None
    if _display is None:
        try:
            from Xlib import display as _xlib_display
            _display = _xlib_display.Display()
        except Exception:
            _display_unavailable = True
            return None
    return _display


def get_idle_seconds() -> float:
    """Return seconds since the last keyboard or mouse input.

    Returns
    -------
    float
        Idle duration in seconds.  Returns 0.0 if the XScreenSaver
        extension or the X connection is unavailable.
    """
    disp = _get_display()
    if disp is None:
        return 0.0

    try:
        root = disp.screen().root
        if not hasattr(root, 'screensaver_query_info'):
            return 0.0
        return root.screensaver_query_info().idle / 1000.0
    except Exception:
        return 0.0


def _login1_locked() -> bool | None:
    """Query ``org.freedesktop.login1``'s ``Session.LockedHint`` for this process's session.

    The most DE-independent signal available, but only populated if the
    active locker calls ``loginctl lock-session``/``SetLockedHint`` -
    not guaranteed under a bare window manager with no session-aware
    locker.
    """
    try:
        from gi.repository import Gio, GLib
    except Exception:
        return None

    try:
        manager = Gio.DBusProxy.new_for_bus_sync(
            Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None,
            'org.freedesktop.login1', '/org/freedesktop/login1',
            'org.freedesktop.login1.Manager', None,
        )
        result = manager.call_sync(
            'GetSessionByPID', GLib.Variant('(u)', (os.getpid(),)),
            Gio.DBusCallFlags.NONE, _DBUS_TIMEOUT_MS, None,
        )
        session_path = result.unpack()[0]

        session = Gio.DBusProxy.new_for_bus_sync(
            Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None,
            'org.freedesktop.login1', session_path,
            'org.freedesktop.login1.Session', None,
        )
        locked = session.get_cached_property('LockedHint')
        return bool(locked.unpack()) if locked is not None else None
    except Exception:
        return None


def _screensaver_active(bus_name: str, object_path: str, interface: str) -> bool | None:
    """Query a ``GetActive``-style screensaver D-Bus interface on the session bus.

    Returns ``None`` (not ``False``) both when the service is absent
    and when it answers with an explicit "not supported" error - modern
    GNOME registers ``org.freedesktop.ScreenSaver`` but only implements
    ``Inhibit``/``UnInhibit``, replying to ``GetActive`` with
    ``org.freedesktop.DBus.Error.NotSupported`` rather than failing to
    resolve the name.  Treating that as "not locked" would be a guess
    dressed up as a fact.
    """
    try:
        from gi.repository import Gio
    except Exception:
        return None

    try:
        proxy = Gio.DBusProxy.new_for_bus_sync(
            Gio.BusType.SESSION, Gio.DBusProxyFlags.NONE, None,
            bus_name, object_path, interface, None,
        )
        result = proxy.call_sync('GetActive', None, Gio.DBusCallFlags.NONE, _DBUS_TIMEOUT_MS, None)
        return bool(result.unpack()[0])
    except Exception:
        return None


_PROBES: list[tuple[str, Callable[[], bool | None]]] = [
    # Lambdas (not direct function references) so tests can patch each probe
    # function by name on the module and have the lookup below see it.
    ('login1', lambda: _login1_locked()),
    ('gnome', lambda: _screensaver_active('org.gnome.ScreenSaver', '/org/gnome/ScreenSaver', 'org.gnome.ScreenSaver')),
    ('freedesktop', lambda: _screensaver_active('org.freedesktop.ScreenSaver', '/org/freedesktop/ScreenSaver', 'org.freedesktop.ScreenSaver')),
    ('xfce', lambda: _screensaver_active('org.xfce.ScreenSaver', '/org/xfce/ScreenSaver', 'org.xfce.ScreenSaver')),
]

_cached_probe_name: str | None = None


def is_workstation_locked() -> bool:
    """Return True if the screen appears to be locked.

    Probes the D-Bus cascade documented above, caching whichever
    interface answers first so later calls skip straight to it.  If
    none answer, this desktop simply has no queryable lock signal -
    reported as *not* locked so idle-time (``get_idle_seconds``) alone
    drives away-detection instead.
    """
    global _cached_probe_name

    if _cached_probe_name is not None:
        for name, probe in _PROBES:
            if name == _cached_probe_name:
                result = probe()
                if result is not None:
                    return result
                break  # cached probe stopped answering - fall through and re-detect

    for name, probe in _PROBES:
        result = probe()
        if result is not None:
            _cached_probe_name = name
            return result

    return False
