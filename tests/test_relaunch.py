"""
Relaunch Tests
===============

Unit tests for the command line and environment used to start a fresh
instance for the menu's "Restart" action.
"""
from __future__ import annotations

import sys
import unittest
from unittest.mock import patch

from usage_monitor_for_claude import relaunch


class TestRelaunchCommand(unittest.TestCase):
    """Tests for relaunch_command()."""

    def test_from_source_reruns_the_package(self):
        with patch.object(sys, 'frozen', False, create=True):
            self.assertEqual(
                relaunch.relaunch_command([]),
                [sys.executable, '-m', 'usage_monitor_for_claude'],
            )

    def test_frozen_invokes_the_bundle_directly(self):
        with patch.object(sys, 'frozen', True, create=True):
            self.assertEqual(relaunch.relaunch_command([]), [sys.executable])

    def test_arguments_are_passed_on(self):
        with patch.object(sys, 'frozen', True, create=True):
            self.assertEqual(relaunch.relaunch_command(['--verbose']), [sys.executable, '--verbose'])

    def test_defaults_to_the_running_instances_arguments(self):
        with patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'argv', ['xclaude-usage', '--verbose']):
            self.assertEqual(relaunch.relaunch_command(), [sys.executable, '--verbose'])


class TestRelaunchEnvironment(unittest.TestCase):
    """Tests for relaunch_environment()."""

    def test_environment_without_bootloader_state_is_unchanged(self):
        environment = {'HOME': '/home/user', 'LD_LIBRARY_PATH': '/opt/lib'}
        self.assertEqual(relaunch.relaunch_environment(environment), environment)

    def test_bootloader_variables_are_removed(self):
        environment = {
            'HOME': '/home/user',
            '_PYI_APPLICATION_HOME_DIR': '/tmp/_MEI123',
            '_PYI_ARCHIVE_FILE': '/usr/bin/xclaude-usage',
            '_PYI_PARENT_PROCESS_LEVEL': '0',
            '_PYI_LINUX_PROCESS_NAME': 'xclaude-usage',
        }
        self.assertEqual(relaunch.relaunch_environment(environment), {'HOME': '/home/user'})

    def test_bundle_library_path_is_dropped(self):
        environment = {'_PYI_APPLICATION_HOME_DIR': '/tmp/_MEI123', 'LD_LIBRARY_PATH': '/tmp/_MEI123'}
        self.assertEqual(relaunch.relaunch_environment(environment), {})

    def test_original_library_path_is_restored(self):
        environment = {
            '_PYI_APPLICATION_HOME_DIR': '/tmp/_MEI123',
            'LD_LIBRARY_PATH': '/tmp/_MEI123',
            'LD_LIBRARY_PATH_ORIG': '/opt/lib',
        }
        self.assertEqual(relaunch.relaunch_environment(environment), {'LD_LIBRARY_PATH': '/opt/lib'})

    def test_source_environment_is_not_modified(self):
        environment = {'_PYI_APPLICATION_HOME_DIR': '/tmp/_MEI123', 'LD_LIBRARY_PATH': '/tmp/_MEI123'}
        relaunch.relaunch_environment(environment)
        self.assertEqual(environment, {'_PYI_APPLICATION_HOME_DIR': '/tmp/_MEI123', 'LD_LIBRARY_PATH': '/tmp/_MEI123'})

    def test_defaults_to_the_current_environment(self):
        with patch.dict('os.environ', {'_PYI_APPLICATION_HOME_DIR': '/tmp/_MEI123'}, clear=False):
            self.assertNotIn('_PYI_APPLICATION_HOME_DIR', relaunch.relaunch_environment())


class TestRelaunch(unittest.TestCase):
    """Tests for relaunch()."""

    def test_starts_the_new_instance_with_the_cleaned_environment(self):
        with patch.object(relaunch.subprocess, 'Popen') as popen:
            with patch.object(relaunch, 'relaunch_command', return_value=['xclaude-usage']):
                with patch.object(relaunch, 'relaunch_environment', return_value={'HOME': '/home/user'}):
                    relaunch.relaunch()

        popen.assert_called_once_with(['xclaude-usage'], env={'HOME': '/home/user'})


if __name__ == '__main__':
    unittest.main()
