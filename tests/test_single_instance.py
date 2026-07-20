"""
Single-Instance Guard Tests
=============================

Unit tests for ensure_single_instance()/release_instance_lock(): POSIX
flock-based locking, holder-info storage, and the replace-prompt flow.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from usage_monitor_for_claude import single_instance


def _reset() -> None:
    single_instance._lock_fd = None
    single_instance._lock_path = None


class TestEnsureSingleInstance(unittest.TestCase):
    """Tests for ensure_single_instance() and release_instance_lock()."""

    def setUp(self):
        _reset()
        self._tmp = TemporaryDirectory()
        self._env_patch = patch.dict('os.environ', {'XDG_RUNTIME_DIR': self._tmp.name})
        self._env_patch.start()

    def tearDown(self):
        single_instance.release_instance_lock()
        self._env_patch.stop()
        self._tmp.cleanup()
        _reset()

    def test_first_instance_acquires_lock(self):
        """A single call with no prior holder acquires the lock."""
        self.assertTrue(single_instance.ensure_single_instance())
        self.assertIsNotNone(single_instance._lock_fd)

    def test_lock_file_contains_pid_and_version(self):
        """The lock file's content records our own PID and app version."""
        single_instance.ensure_single_instance()
        pid, version = single_instance._read_holder_info(single_instance._lock_path)
        self.assertEqual(pid, os.getpid())

        from usage_monitor_for_claude import __version__
        self.assertEqual(version, __version__)

    def test_second_instance_prompts_and_replaces_on_yes(self):
        """A held lock prompts the user; answering yes terminates the holder and re-acquires."""
        single_instance.ensure_single_instance()
        held_fd = single_instance._lock_fd
        single_instance._lock_fd = None  # detach our reference, simulating "another process" holds it

        def fake_terminate(pid: int) -> None:
            os.close(held_fd)  # simulates the other process actually exiting and releasing its flock

        with patch.object(single_instance, '_show_replace_dialog', return_value=True), \
             patch.object(single_instance, '_terminate_pid', side_effect=fake_terminate) as mock_terminate:
            result = single_instance.ensure_single_instance()

        self.assertTrue(result)
        mock_terminate.assert_called_once()
        self.assertIsNotNone(single_instance._lock_fd)

    def test_second_instance_declines_replace(self):
        """Answering no to the replace prompt leaves the lock held by the other instance."""
        single_instance.ensure_single_instance()
        held_fd = single_instance._lock_fd
        single_instance._lock_fd = None

        with patch.object(single_instance, '_show_replace_dialog', return_value=False):
            result = single_instance.ensure_single_instance()

        self.assertFalse(result)
        os.close(held_fd)

    def test_release_allows_reacquire(self):
        """Releasing the lock lets a subsequent call acquire it again."""
        single_instance.ensure_single_instance()
        single_instance.release_instance_lock()
        self.assertIsNone(single_instance._lock_fd)
        self.assertTrue(single_instance.ensure_single_instance())

    def test_lock_dir_created_if_missing(self):
        """The lock directory is created if it doesn't already exist."""
        nested = Path(self._tmp.name) / 'nested' / 'dir'
        with patch.dict('os.environ', {'XDG_RUNTIME_DIR': str(nested)}):
            self.assertTrue(single_instance.ensure_single_instance())
        self.assertTrue(nested.is_dir())


class TestReadHolderInfo(unittest.TestCase):
    """Tests for _read_holder_info()."""

    def test_missing_file_returns_none(self):
        pid, version = single_instance._read_holder_info(Path('/nonexistent/lockfile'))
        self.assertIsNone(pid)
        self.assertIsNone(version)

    def test_malformed_content_returns_none(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'lock'
            path.write_text('not-a-pid\n')
            pid, _version = single_instance._read_holder_info(path)
            self.assertIsNone(pid)

    def test_well_formed_content_parsed(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'lock'
            path.write_text('12345\n0.1.0\n')
            pid, version = single_instance._read_holder_info(path)
            self.assertEqual(pid, 12345)
            self.assertEqual(version, '0.1.0')


class TestDialogTitle(unittest.TestCase):
    """Tests for the replace-prompt dialog's title distinctness."""

    def test_distinct_from_main_window_title(self):
        """The dialog's title differs from the main window's (both share the
        same WM_CLASS), so window switchers/pagers can tell them apart."""
        from usage_monitor_for_claude.main_window import WINDOW_TITLE
        self.assertNotEqual(single_instance.DIALOG_TITLE, WINDOW_TITLE)


if __name__ == '__main__':
    unittest.main()
