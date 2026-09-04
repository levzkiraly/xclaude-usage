"""
Application Relaunch
=====================

Starts a fresh instance of the application, used by the menu's
"Restart" action once the current instance has quit and released the
single-instance lock.

A frozen (PyInstaller one-file) process inherits the bootloader's
private ``_PYI_*`` environment, which points at the temporary directory
the bundle was extracted into.  That directory is removed as soon as
this process exits, so a child that inherited those variables reuses a
vanishing directory and dies inside the bootloader before any
application code runs - the application quits instead of restarting.
``relaunch_environment()`` strips that private state, letting the new
instance extract its own copy of the bundle.
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Mapping

__all__ = ['relaunch', 'relaunch_command', 'relaunch_environment']

_PACKAGE_NAME = 'usage_monitor_for_claude'

# Private bootloader state, valid only for the process it was set for.
_BOOTLOADER_ENV_PREFIX = '_PYI_'
_BOOTLOADER_HOME_DIR = '_PYI_APPLICATION_HOME_DIR'

# The bootloader points the loader path at the extracted bundle, keeping
# the session's own value - when there was one - in a companion variable.
_LIBRARY_PATH = 'LD_LIBRARY_PATH'
_LIBRARY_PATH_ORIG = 'LD_LIBRARY_PATH_ORIG'


def relaunch() -> None:
    """Start a fresh instance of the application and return immediately."""
    subprocess.Popen(relaunch_command(), env=relaunch_environment())


def relaunch_command(arguments: list[str] | None = None) -> list[str]:
    """Build the command line that starts a new instance.

    Parameters
    ----------
    arguments
        Application arguments to pass on; defaults to those of the
        running instance.

    Returns
    -------
    list[str]
        The frozen bundle invoked directly, or the package re-run
        through the current interpreter when running from source.
    """
    passed_on = list(sys.argv[1:] if arguments is None else arguments)

    if getattr(sys, 'frozen', False):
        return [sys.executable, *passed_on]

    return [sys.executable, '-m', _PACKAGE_NAME, *passed_on]


def relaunch_environment(environment: Mapping[str, str] | None = None) -> dict[str, str]:
    """Build the environment for a new instance, without inherited bootloader state.

    Parameters
    ----------
    environment
        Environment to derive from; defaults to the current one.

    Returns
    -------
    dict[str, str]
        A copy with the bootloader's private variables removed and the
        loader path restored to the value the session started with.
        Returned unchanged when no bootloader state is present.
    """
    source = os.environ if environment is None else environment

    if _BOOTLOADER_HOME_DIR not in source:
        return dict(source)

    result = {name: value for name, value in source.items() if not name.startswith(_BOOTLOADER_ENV_PREFIX)}
    original_library_path = result.pop(_LIBRARY_PATH_ORIG, None)

    if original_library_path is None:
        result.pop(_LIBRARY_PATH, None)
    else:
        result[_LIBRARY_PATH] = original_library_path

    return result
