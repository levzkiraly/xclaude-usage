"""
Verbose Diagnostics
====================

Collects and prints system and runtime diagnostics when the app is
launched with ``--verbose``.  Helps users diagnose startup failures
without needing a Python installation.
"""
from __future__ import annotations

import importlib.metadata
import locale
import os
import platform
import sys
from pathlib import Path

__all__ = ['setup_console', 'print_startup_diagnostics', 'print_runtime_diagnostics']


def setup_console() -> None:
    """No-op on Linux - a terminal-launched binary already has stdout/stderr.

    Kept for interface parity with the Windows original, whose frozen
    (``console=False``) builds had nowhere for stdout/stderr to go
    without ``AttachConsole``/``AllocConsole``.  PyInstaller's Linux
    one-file mode has no windowless-console concept to work around.
    """


def _section(title: str) -> None:
    """Print a section header."""
    print(f'\n  {title}')
    print(f'  {"-" * len(title)}')


def _row(label: str, value: str, indent: int = 4) -> None:
    """Print a key-value row with aligned columns."""
    print(f'{" " * indent}{label + ":":<22s} {value}')


def _package_version(name: str) -> str:
    """Get installed package version, or 'not found'."""
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return 'not found'


def _redact_home(path_str: str) -> str:
    """Replace the user's home directory with ``~`` to avoid exposing the username."""
    home = str(Path.home())
    if path_str.startswith(home):
        return '~' + path_str[len(home):]
    return path_str


def _credentials_status() -> str:
    """Check if the credentials file exists (never reads its content)."""
    config_dir = Path(os.environ.get('CLAUDE_CONFIG_DIR', '')) if os.environ.get('CLAUDE_CONFIG_DIR') else Path.home() / '.claude'
    cred_path = config_dir / '.credentials.json'
    display_path = _redact_home(str(cred_path))

    if cred_path.exists():
        return f'found ({display_path})'

    return f'NOT FOUND ({display_path})'


def _display_info() -> tuple[str, str, str]:
    """Get monitor count, primary scale factor, and work area via GDK."""
    try:
        import gi
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk
    except Exception:
        return 'unavailable', 'unavailable', 'unavailable'

    try:
        display = Gdk.Display.get_default()
        if display is None:
            return 'no display', 'no display', 'no display'
        monitor_count = str(display.get_n_monitors())
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor is None:
            return monitor_count, 'unavailable', 'unavailable'
        geometry = monitor.get_geometry()
        primary = f'{geometry.width} x {geometry.height} (scale {monitor.get_scale_factor()}x)'
        workarea = monitor.get_workarea()
        work_area = f'{workarea.width} x {workarea.height} (x={workarea.x}, y={workarea.y})'
        return monitor_count, primary, work_area
    except Exception:
        return 'unavailable', 'unavailable', 'unavailable'


def print_startup_diagnostics() -> None:
    """Print system and environment diagnostics before the GTK main loop starts."""
    from . import __version__

    print(f'\n  Xclaude Usage v{__version__} - Verbose Mode')
    print(f'  {"=" * 48}')

    _section('System')
    os_release = platform.freedesktop_os_release() if hasattr(platform, 'freedesktop_os_release') else {}
    _row('OS', os_release.get('PRETTY_NAME', platform.platform()))
    _row('Architecture', platform.machine())
    _row('Root', 'Yes' if os.geteuid() == 0 else 'No')
    _row('Session type', os.environ.get('XDG_SESSION_TYPE', 'unknown'))
    _row('Desktop', os.environ.get('XDG_CURRENT_DESKTOP', 'unknown'))

    _section('Python')
    _row('Version', sys.version.split()[0])
    _row('Executable', _redact_home(sys.executable))
    frozen = getattr(sys, 'frozen', False)
    _row('Frozen (PyInstaller)', str(frozen))
    if frozen:
        _row('Bundle dir', _redact_home(getattr(sys, '_MEIPASS', 'unknown')))

    _section('Locale')
    sys_locale = locale.getlocale()
    _row('System locale', f'{sys_locale[0]}, {sys_locale[1]}' if sys_locale[0] else 'not set')
    _row('Filesystem encoding', sys.getfilesystemencoding())
    _row('CLAUDE_CONFIG_DIR', _redact_home(os.environ.get('CLAUDE_CONFIG_DIR', '')) or '(not set)')

    _section('Display')
    monitor_count, primary, work_area = _display_info()
    _row('Monitors', monitor_count)
    _row('Primary monitor', primary)
    _row('Work area', work_area)

    _section('Runtimes')
    try:
        import gi
        gi.require_version('Gtk', '3.0')
        from gi.repository import Gtk
        gtk_version = f'{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}'
    except Exception:
        gtk_version = 'unavailable'
    _row('GTK', gtk_version)

    _section('Dependencies')
    for pkg in ('PyGObject', 'python-xlib', 'requests'):
        _row(pkg, _package_version(pkg))

    _section('Credentials')
    _row('File', _credentials_status())

    print()


def print_runtime_diagnostics() -> None:
    """Print diagnostics only available once the GTK application has started."""
    from .idle import is_workstation_locked

    _section('Runtime (post-startup)')

    # Triggers the D-Bus lock-detection cascade (see idle.py) so the
    # interface that answered - or "none" - can be reported.
    is_workstation_locked()
    from . import idle as _idle_module
    probe_name = getattr(_idle_module, '_cached_probe_name', None)
    _row('Lock-detection source', probe_name or 'none (idle-time only)')

    print()
