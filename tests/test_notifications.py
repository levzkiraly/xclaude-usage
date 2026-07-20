"""
Notifications Tests
=====================

Unit tests for the thin libnotify wrapper.
"""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from usage_monitor_for_claude import notifications


class TestNotify(unittest.TestCase):
    """Tests for notify()."""

    def setUp(self):
        notifications._initialized = False

    def tearDown(self):
        notifications._initialized = False

    def test_notify_calls_notify_new_and_show(self):
        """A notification is constructed and shown via gi.repository.Notify."""
        mock_notification = MagicMock()
        with patch.object(notifications.Notify, 'init', return_value=True), \
             patch.object(notifications.Notify.Notification, 'new', return_value=mock_notification) as mock_new:
            notifications.notify('body text', 'Title')

        mock_new.assert_called_once_with('Title', 'body text')
        mock_notification.show.assert_called_once()

    def test_init_only_called_once(self):
        """Notify.init() is only called on the first notify() call."""
        with patch.object(notifications.Notify, 'init', return_value=True) as mock_init, \
             patch.object(notifications.Notify.Notification, 'new', return_value=MagicMock()):
            notifications.notify('a', 'A')
            notifications.notify('b', 'B')

        mock_init.assert_called_once()

    def test_init_failure_skips_notification(self):
        """If Notify.init() fails, notify() does nothing rather than raising."""
        with patch.object(notifications.Notify, 'init', return_value=False), \
             patch.object(notifications.Notify.Notification, 'new') as mock_new:
            notifications.notify('a', 'A')

        mock_new.assert_not_called()

    def test_exception_from_show_is_swallowed(self):
        """An exception raised by the D-Bus call is caught, not propagated."""
        mock_notification = MagicMock()
        mock_notification.show.side_effect = RuntimeError('no notification daemon running')
        with patch.object(notifications.Notify, 'init', return_value=True), \
             patch.object(notifications.Notify.Notification, 'new', return_value=mock_notification):
            notifications.notify('a', 'A')  # should not raise


if __name__ == '__main__':
    unittest.main()
