"""
Verbose Diagnostics Tests
===========================

Unit tests for the diagnostics helper functions.
"""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from usage_monitor_for_claude import verbose


class TestRedactHome(unittest.TestCase):
    """Tests for _redact_home()."""

    def test_replaces_home_prefix(self):
        with patch.object(Path, 'home', return_value=Path('/home/testuser')):
            self.assertEqual(verbose._redact_home('/home/testuser/.claude/x'), '~/.claude/x')

    def test_leaves_unrelated_path_unchanged(self):
        with patch.object(Path, 'home', return_value=Path('/home/testuser')):
            self.assertEqual(verbose._redact_home('/opt/xclaude-usage'), '/opt/xclaude-usage')


class TestPackageVersion(unittest.TestCase):
    """Tests for _package_version()."""

    def test_not_found_package(self):
        self.assertEqual(verbose._package_version('definitely-not-a-real-package-xyz'), 'not found')


class TestCredentialsStatus(unittest.TestCase):
    """Tests for _credentials_status()."""

    def test_reports_not_found_when_missing(self):
        with patch.dict('os.environ', {'CLAUDE_CONFIG_DIR': '/nonexistent/dir'}):
            self.assertIn('NOT FOUND', verbose._credentials_status())


class TestSetupConsole(unittest.TestCase):
    """setup_console() is a documented no-op on Linux."""

    def test_does_not_raise(self):
        verbose.setup_console()  # should be a no-op, never raises


if __name__ == '__main__':
    unittest.main()
