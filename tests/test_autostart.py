"""
Autostart Tests
=================

Unit tests for the .desktop-file-based autostart management, per the
freedesktop.org Desktop Application Autostart Specification.
"""
from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from usage_monitor_for_claude import autostart


class TestAutostart(unittest.TestCase):
    """Tests for is_autostart_enabled()/set_autostart()/sync_autostart_path()."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self._env_patch = patch.dict('os.environ', {'XDG_CONFIG_HOME': self._tmp.name})
        self._env_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        self._tmp.cleanup()

    def _autostart_file(self) -> Path:
        return Path(self._tmp.name) / 'autostart' / autostart.AUTOSTART_DESKTOP_FILENAME

    def test_disabled_by_default(self):
        """No .desktop file means autostart is not enabled."""
        self.assertFalse(autostart.is_autostart_enabled())

    def test_enable_creates_desktop_file(self):
        """set_autostart(True) creates a well-formed .desktop file."""
        autostart.set_autostart(True)
        path = self._autostart_file()
        self.assertTrue(path.is_file())
        content = path.read_text(encoding='utf-8')
        self.assertIn('[Desktop Entry]', content)
        self.assertIn('Type=Application', content)
        self.assertIn('X-GNOME-Autostart-enabled=true', content)

    def test_enable_then_is_enabled_true(self):
        """After enabling, is_autostart_enabled() reports True."""
        autostart.set_autostart(True)
        self.assertTrue(autostart.is_autostart_enabled())

    def test_disable_removes_file(self):
        """set_autostart(False) removes the .desktop file."""
        autostart.set_autostart(True)
        autostart.set_autostart(False)
        self.assertFalse(self._autostart_file().is_file())
        self.assertFalse(autostart.is_autostart_enabled())

    def test_disable_when_not_enabled_is_a_noop(self):
        """Disabling when no file exists does not raise."""
        autostart.set_autostart(False)  # should not raise
        self.assertFalse(autostart.is_autostart_enabled())

    def test_explicit_disabled_marker_treated_as_disabled(self):
        """A file present but marked X-GNOME-Autostart-enabled=false reports disabled."""
        path = self._autostart_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('[Desktop Entry]\nType=Application\nExec=xclaude-usage\nX-GNOME-Autostart-enabled=false\n')
        self.assertFalse(autostart.is_autostart_enabled())

    def test_sync_rewrites_stale_exec_path(self):
        """sync_autostart_path() rewrites the Exec= line if it no longer matches."""
        path = self._autostart_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('[Desktop Entry]\nType=Application\nExec=/old/stale/path\nX-GNOME-Autostart-enabled=true\n')

        autostart.sync_autostart_path()

        content = path.read_text(encoding='utf-8')
        self.assertNotIn('/old/stale/path', content)

    def test_sync_noop_when_file_missing(self):
        """sync_autostart_path() does nothing when no autostart file exists."""
        autostart.sync_autostart_path()  # should not raise
        self.assertFalse(self._autostart_file().is_file())

    def test_sync_noop_when_path_already_current(self):
        """sync_autostart_path() does not rewrite a file whose Exec= is already correct."""
        autostart.set_autostart(True)
        path = self._autostart_file()
        original_mtime = path.stat().st_mtime_ns

        autostart.sync_autostart_path()

        self.assertEqual(path.stat().st_mtime_ns, original_mtime)


class TestExecCommand(unittest.TestCase):
    """Tests for _exec_command()'s frozen-vs-source distinction."""

    def test_frozen_uses_executable_path(self):
        with patch.object(autostart.sys, 'frozen', True, create=True), \
             patch.object(autostart.sys, 'executable', '/opt/xclaude-usage/xclaude-usage'):
            self.assertEqual(autostart._exec_command(), '/opt/xclaude-usage/xclaude-usage')

    def test_source_uses_module_invocation(self):
        with patch.object(autostart.sys, 'frozen', False, create=True), \
             patch.object(autostart.sys, 'executable', '/usr/bin/python3'):
            self.assertEqual(autostart._exec_command(), '/usr/bin/python3 -m usage_monitor_for_claude')


if __name__ == '__main__':
    unittest.main()
