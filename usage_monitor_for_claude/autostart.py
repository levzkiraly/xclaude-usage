"""
Autostart
==========

Manages autostart via a ``.desktop`` file in ``~/.config/autostart/``,
per the freedesktop.org Desktop Application Autostart Specification
and the XDG Base Directory Specification.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

__all__ = ['AUTOSTART_DESKTOP_FILENAME', 'is_autostart_enabled', 'set_autostart', 'sync_autostart_path']

AUTOSTART_DESKTOP_FILENAME = 'xclaude-usage.desktop'


def _autostart_dir() -> Path:
    """Return the user's autostart directory, per the XDG Base Directory spec."""
    config_home = os.environ.get('XDG_CONFIG_HOME')
    base = Path(config_home) if config_home else Path.home() / '.config'
    return base / 'autostart'


def _autostart_path() -> Path:
    return _autostart_dir() / AUTOSTART_DESKTOP_FILENAME


def _exec_command() -> str:
    """Return the command to launch this application.

    Uses the frozen binary path when packaged; otherwise re-invokes the
    current Python interpreter as a module, so autostart also works
    when running from source during development.
    """
    if getattr(sys, 'frozen', False):
        return sys.executable
    return f'{sys.executable} -m usage_monitor_for_claude'


def _desktop_entry_content(exec_command: str) -> str:
    return (
        '[Desktop Entry]\n'
        'Type=Application\n'
        'Name=Xclaude Usage\n'
        'Comment=Monitor Claude usage quotas\n'
        f'Exec={exec_command}\n'
        'Terminal=false\n'
        'X-GNOME-Autostart-enabled=true\n'
    )


def _parse_exec_line(text: str) -> str | None:
    for line in text.splitlines():
        if line.startswith('Exec='):
            return line[len('Exec='):]
    return None


def is_autostart_enabled() -> bool:
    """Check whether the app is registered to start automatically.

    Returns
    -------
    bool
        ``True`` if an autostart ``.desktop`` file exists and is not
        explicitly disabled via ``X-GNOME-Autostart-enabled=false``.
    """
    path = _autostart_path()
    if not path.is_file():
        return False

    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return False

    return 'X-GNOME-Autostart-enabled=false' not in text


def set_autostart(enable: bool) -> None:
    """Create or remove the autostart ``.desktop`` file.

    Parameters
    ----------
    enable : bool
        ``True`` to register autostart, ``False`` to remove it.
    """
    path = _autostart_path()

    if enable:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_desktop_entry_content(_exec_command()), encoding='utf-8')
    else:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def sync_autostart_path() -> None:
    """Update the autostart file's ``Exec=`` line if the binary has moved.

    Compares the stored command with the current launch command and
    silently rewrites the file when they differ.
    """
    path = _autostart_path()
    if not path.is_file():
        return

    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return

    stored_exec = _parse_exec_line(text)
    expected_exec = _exec_command()
    if stored_exec != expected_exec:
        set_autostart(True)
