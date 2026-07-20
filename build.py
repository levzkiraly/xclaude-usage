"""
Build Script
=============

Builds a standalone Linux binary for Xclaude Usage using PyInstaller.

Usage:
    python build.py

Produces:
    dist/xclaude-usage
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
DIST = ROOT / 'dist'
SPEC = ROOT / 'usage_monitor_for_claude.spec'


def build() -> None:
    """Run PyInstaller to produce the standalone binary."""
    print('Starting PyInstaller build ...')
    cmd = [sys.executable, '-m', 'PyInstaller', '--clean', '--noconfirm', str(SPEC)]
    subprocess.check_call(cmd, cwd=str(ROOT))

    binary = DIST / 'xclaude-usage'
    if binary.exists():
        size_mb = binary.stat().st_size / (1024 * 1024)
        print(f'\nBuild successful!  {binary}  ({size_mb:.1f} MB)')
    else:
        print('\nBuild failed - binary not found.')
        sys.exit(1)


if __name__ == '__main__':
    build()
