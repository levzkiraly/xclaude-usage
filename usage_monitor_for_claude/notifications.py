"""
Notifications
==============

Thin wrapper around libnotify (``gi.repository.Notify``), replacing
``pystray.Icon.notify()`` now that the tray icon is deferred (see
MIGRATION_PLAN.md "Deferred: tray icon").
"""
from __future__ import annotations

import gi
gi.require_version('Notify', '0.7')
from gi.repository import Notify

__all__ = ['notify']

_APP_NAME = 'Xclaude Usage'
_initialized = False


def _ensure_init() -> bool:
    global _initialized
    if not _initialized:
        _initialized = bool(Notify.init(_APP_NAME))
    return _initialized


def notify(message: str, title: str) -> None:
    """Show a desktop notification via the freedesktop.org Notifications D-Bus interface.

    Parameters
    ----------
    message : str
        Notification body text.
    title : str
        Notification title.
    """
    if not _ensure_init():
        return

    try:
        Notify.Notification.new(title, message).show()
    except Exception:
        pass
