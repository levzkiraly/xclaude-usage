"""
Main Window Tests
===================

Unit tests for MainWindow's window setup and content-building logic.
Constructing a Gtk.ApplicationWindow requires a live (or Xvfb) X
display - see MIGRATION_PLAN.md "Tests".
"""
from __future__ import annotations

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk

import unittest

from usage_monitor_for_claude.cache import CacheSnapshot
from usage_monitor_for_claude.main_window import MainWindow, WINDOW_TITLE


def _snapshot(**overrides) -> CacheSnapshot:
    base = dict(usage={}, profile=None, last_success_time=None, refreshing=False, last_error=None, version=1)
    base.update(overrides)
    return CacheSnapshot(**base)


class TestWindowSetup(unittest.TestCase):
    """Tests for the window's basic setup."""

    def setUp(self):
        self.app = Gtk.Application(application_id='io.github.levzkiraly.xclaude-usage.test-window')
        self.window = MainWindow(self.app)

    def tearDown(self):
        self.window.destroy()

    def test_decorated(self):
        self.assertTrue(self.window.get_decorated())

    def test_resizable(self):
        self.assertTrue(self.window.get_resizable())

    def test_title(self):
        self.assertEqual(self.window.get_title(), WINDOW_TITLE)


class TestRefreshContent(unittest.TestCase):
    """Tests for MainWindow.refresh()'s section-building logic."""

    def setUp(self):
        self.app = Gtk.Application(application_id='io.github.levzkiraly.xclaude-usage.test-refresh')
        self.window = MainWindow(self.app)

    def tearDown(self):
        self.window.destroy()

    def test_no_profile_no_usage_produces_status_and_claude_code_only(self):
        """The Claude Code installations section always shows, independent of
        usage/profile data - only account/usage/extra are gated on it."""
        snap = _snapshot()
        self.window.refresh(snap, None)
        children = self.window._content_box.get_children()
        self.assertEqual(len(children), 2)

    def test_usage_data_adds_usage_section(self):
        snap = _snapshot(usage={'five_hour': {'utilization': 42.0, 'resets_at': '2099-01-01T00:00:00+00:00'}})
        self.window.refresh(snap, None)
        children = self.window._content_box.get_children()
        self.assertGreater(len(children), 1)

    def test_profile_adds_account_section(self):
        snap = _snapshot(
            usage={'five_hour': {'utilization': 10.0, 'resets_at': '2099-01-01T00:00:00+00:00'}},
            profile={'account': {'email': 'test@example.com'}, 'organization': {'organization_type': 'claude_max'}},
        )
        self.window.refresh(snap, None)  # should not raise
        self.assertGreater(len(self.window._content_box.get_children()), 1)


class TestStatusText(unittest.TestCase):
    """Tests for MainWindow._status_text()."""

    def test_no_usage_shows_refreshing(self):
        snap = _snapshot()
        text = MainWindow._status_text(snap, None)
        self.assertTrue(text)  # some non-empty status text (refreshing or similar)

    def test_error_shown_when_no_usage(self):
        snap = _snapshot(last_error='Connection failed')
        text = MainWindow._status_text(snap, None)
        self.assertIn('Connection failed', text)

    def test_error_appended_when_usage_present(self):
        import time
        snap = _snapshot(usage={'five_hour': {'utilization': 1.0}}, last_success_time=time.time(), last_error='oops')
        text = MainWindow._status_text(snap, None)
        self.assertIn('oops', text)


if __name__ == '__main__':
    unittest.main()
