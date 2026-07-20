"""Entry point for ``python -m usage_monitor_for_claude``."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import traceback

# In a frozen (PyInstaller) build, pyi_rth_gdkpixbuf.py unconditionally points
# GDK_PIXBUF_MODULE_FILE at a bundled loader cache - even when that cache (and
# the loader .so files it references) aren't actually bundled, since GTK3's
# own native visual stack is expected to be provided by the system instead
# (see usage_monitor_for_claude.spec). Clearing it here, before any gi/GTK
# import runs, lets gdk-pixbuf fall back to its own compiled-in system
# default rather than a dangling bundle-relative path. A no-op when running
# from source (the variable is simply unset).
os.environ.pop('GDK_PIXBUF_MODULE_FILE', None)

_verbose = '--verbose' in sys.argv

if _verbose:
    from usage_monitor_for_claude.verbose import print_startup_diagnostics
    print_startup_diagnostics()

from usage_monitor_for_claude.app import XclaudeUsageApp, crash_log
from usage_monitor_for_claude.single_instance import ensure_single_instance, release_instance_lock


def _parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse our own command-line options before the Gtk.Application exists.

    Done up front, before ``XclaudeUsageApp`` is constructed, so these
    options never reach GLib's own command-line option handling.
    """
    parser = argparse.ArgumentParser(prog='xclaude-usage')
    parser.add_argument('--verbose', action='store_true', help='print startup diagnostics')
    known, _unknown = parser.parse_known_args(argv[1:])
    return known


def main() -> int:
    """Parse arguments, enforce single-instance, then run the GTK application."""
    args = _parse_args(sys.argv)

    if not ensure_single_instance():
        return 0

    app = XclaudeUsageApp()

    if args.verbose:
        from usage_monitor_for_claude.verbose import print_runtime_diagnostics
        app.connect('activate', lambda _app: print_runtime_diagnostics())

    try:
        # Only argv[0] is passed through - our own options were already
        # consumed above, so GLib never sees (and never rejects) them.
        exit_code = app.run(sys.argv[:1])
    except Exception:
        crash_log(traceback.format_exc())
        exit_code = 1

    restart_requested = getattr(app, 'restart_requested', False)
    release_instance_lock()

    if restart_requested:
        subprocess.Popen([sys.executable, '-m', 'usage_monitor_for_claude', *sys.argv[1:]])

    return exit_code


if __name__ == '__main__':
    sys.exit(main())
