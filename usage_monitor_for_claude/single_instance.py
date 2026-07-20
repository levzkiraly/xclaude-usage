"""
Single-Instance Guard
======================

Prevents multiple instances from running simultaneously using a POSIX
advisory file lock (``fcntl.flock``) under ``$XDG_RUNTIME_DIR``.  The
holder's PID and version are stored in the lock file's contents so a
new instance can identify and offer to replace it.

Composes with ``Gio.ApplicationFlags.NON_UNIQUE`` on the
``Gtk.Application`` (see MIGRATION_PLAN.md "Single-instance vs.
GApplication uniqueness") - this check must run and complete *before*
``Gtk.Application.run()`` is called, since GApplication's own D-Bus
uniqueness negotiation is deliberately disabled and would otherwise
silently hand off to a running instance without ever giving this
module a chance to show the replace prompt.
"""
from __future__ import annotations

import errno
import os
import signal
import time
from pathlib import Path

from . import __version__
from .i18n import T

__all__ = ['ensure_single_instance', 'release_instance_lock']

_LOCK_FILENAME = 'xclaude-usage.lock'
_TERMINATE_TIMEOUT = 5.0
_TERMINATE_POLL_INTERVAL = 0.1

# Distinct from the main window's title (both share the same WM_CLASS),
# so window switchers/pagers can tell the two apart.
DIALOG_TITLE = 'Xclaude Usage - Single Instance'

_lock_fd: int | None = None
_lock_path: Path | None = None


def _lock_dir() -> Path:
    """Return the directory to hold the lock file, per the XDG Base Directory spec."""
    runtime_dir = os.environ.get('XDG_RUNTIME_DIR')
    if runtime_dir:
        return Path(runtime_dir)
    return Path.home() / '.local' / 'state' / 'usage-monitor-for-claude'


def _read_holder_info(path: Path) -> tuple[int | None, str | None]:
    """Read the PID and version of the lock-holding instance from the lock file.

    Returns
    -------
    tuple[int | None, str | None]
        ``(pid, version)`` of the holder, or ``(None, None)`` if the
        file is missing or malformed.
    """
    try:
        text = path.read_text(encoding='utf-8').strip()
    except OSError:
        return None, None

    parts = text.split('\n', 1)
    if not parts or not parts[0].isdigit():
        return None, None

    pid = int(parts[0])
    version = parts[1].strip() if len(parts) > 1 else None
    return pid, version or None


def _terminate_pid(pid: int) -> None:
    """Terminate a process by PID and wait until it is fully dead.

    Uses ``SIGTERM`` followed by polling ``/proc/<pid>``, so the
    process has released the flock before this function returns.
    """
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except PermissionError:
        return

    deadline = time.time() + _TERMINATE_TIMEOUT
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(_TERMINATE_POLL_INTERVAL)


def _show_replace_dialog(running_version: str | None) -> bool:
    """Show a Yes/No dialog asking whether to replace the running instance.

    Returns
    -------
    bool
        True if the user chose to replace it.
    """
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import Gtk

    message = T['already_running'].format(running_version=running_version or '?')

    dialog = Gtk.MessageDialog(
        transient_for=None, flags=0, message_type=Gtk.MessageType.QUESTION,
        buttons=Gtk.ButtonsType.YES_NO, text=DIALOG_TITLE,
    )
    dialog.format_secondary_text(message)
    response = dialog.run()
    dialog.destroy()
    return response == Gtk.ResponseType.YES


def _try_acquire(path: Path) -> int | None:
    """Attempt to acquire the exclusive lock, returning the open fd or None."""
    import fcntl

    fd = os.open(str(path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        if exc.errno in (errno.EACCES, errno.EAGAIN):
            return None
        raise
    return fd


def _write_holder_info(fd: int) -> None:
    """Write our PID and version into the (already-locked) lock file."""
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, f'{os.getpid()}\n{__version__}\n'.encode('utf-8'))


def ensure_single_instance() -> bool:
    """Ensure only one instance of the application is running.

    If another instance holds the lock, shows a dialog asking the user
    whether to replace it.  Must be called before constructing the
    ``Gtk.Application`` (see module docstring).

    Returns
    -------
    bool
        True if this instance may proceed, False if it should exit.
    """
    global _lock_fd, _lock_path

    lock_dir = _lock_dir()
    lock_dir.mkdir(parents=True, exist_ok=True)
    path = lock_dir / _LOCK_FILENAME

    fd = _try_acquire(path)
    if fd is not None:
        _write_holder_info(fd)
        _lock_fd = fd
        _lock_path = path
        return True

    holder_pid, running_version = _read_holder_info(path)

    if not _show_replace_dialog(running_version):
        return False

    if holder_pid:
        _terminate_pid(holder_pid)

    fd = _try_acquire(path)
    if fd is None:
        # The previous holder didn't release in time - refuse to proceed
        # rather than silently running as a second, unlocked instance.
        return False

    _write_holder_info(fd)
    _lock_fd = fd
    _lock_path = path
    return True


def release_instance_lock() -> None:
    """Release the lock so a new instance can start."""
    global _lock_fd, _lock_path

    if _lock_fd is not None:
        os.close(_lock_fd)
        _lock_fd = None
    _lock_path = None
