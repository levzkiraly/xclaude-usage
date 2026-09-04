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
from gi.repository import Gio, Gtk

import unittest

from usage_monitor_for_claude.app import XclaudeUsageApp
from usage_monitor_for_claude.cache import CacheSnapshot
from usage_monitor_for_claude.main_window import _DEFAULT_WIDTH, MainWindow, WINDOW_TITLE


def _menu_action_names(menu: Gio.MenuModel) -> list[str]:
    """Collect every action name reachable from *menu*, descending into
    sections and submenus."""
    names = []
    for index in range(menu.get_n_items()):
        for link in (Gio.MENU_LINK_SECTION, Gio.MENU_LINK_SUBMENU):
            child = menu.get_item_link(index, link)
            if child is not None:
                names.extend(_menu_action_names(child))

        value = menu.get_item_attribute_value(index, Gio.MENU_ATTRIBUTE_ACTION, None)
        if value is not None:
            names.append(value.get_string())
    return names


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


class TestMenu(unittest.TestCase):
    """Tests for the header menu's structure."""

    def setUp(self):
        self.app = Gtk.Application(application_id='io.github.levzkiraly.xclaude-usage.test-menu')
        self.window = MainWindow(self.app)

    def tearDown(self):
        self.window.destroy()

    def _test_submenu(self):
        menu = self.window._menu_button.get_menu_model()
        for index in range(menu.get_n_items()):
            submenu = menu.get_item_link(index, Gio.MENU_LINK_SUBMENU)
            if submenu is not None:
                return submenu
        self.fail('no submenu found in the header menu')

    def test_test_commands_submenu_offers_docs_entry(self):
        """The test entries are disabled whenever their event command is not
        configured, so the submenu must always carry the help entry that
        explains why - see docs/event-commands.md."""
        actions = _menu_action_names(self._test_submenu())
        self.assertIn('app.open-event-commands-docs', actions)

    def test_test_commands_submenu_keeps_all_test_entries(self):
        actions = _menu_action_names(self._test_submenu())
        expected = [
            'app.test-reset-5h', 'app.test-reset-7d',
            'app.test-threshold-5h', 'app.test-threshold-7d', 'app.test-startup',
        ]
        for action in expected:
            self.assertIn(action, actions)


class TestMenuActionsExist(unittest.TestCase):
    """Every ``app.*`` action the menu references must be registered.

    A menu entry pointing at an unregistered action is silently rendered
    disabled forever, with nothing on screen to say why.
    """

    def setUp(self):
        self.app = XclaudeUsageApp()
        self.app._register_actions()
        self.window = MainWindow(self.app)

    def tearDown(self):
        self.window.destroy()

    def test_every_menu_action_is_registered(self):
        menu = self.window._menu_button.get_menu_model()
        for name in _menu_action_names(menu):
            with self.subTest(action=name):
                self.assertTrue(name.startswith('app.'), f'unexpected action prefix: {name}')
                # lookup_action, not has_action - the latter asserts the app is
                # registered with GLib, which only happens inside .run().
                self.assertIsNotNone(self.app.lookup_action(name[len('app.'):]))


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


class TestStatusWidth(unittest.TestCase):
    """The status line must never drive the window's minimum width - an error
    message would otherwise widen the window beyond what the user can shrink
    back (see the ellipsize setup in MainWindow.__init__)."""

    LONG_ERROR = 'HTTPSConnectionPool(host=api.anthropic.com, port=443): Max retries exceeded - failed to establish a new connection'

    def setUp(self):
        self.app = Gtk.Application(application_id='io.github.levzkiraly.xclaude-usage.test-width')
        self.window = MainWindow(self.app)

    def tearDown(self):
        self.window.destroy()

    def test_long_error_does_not_raise_minimum_width(self):
        self.window.refresh(_snapshot(), None)
        baseline = self.window.get_preferred_width().minimum_width

        self.window.refresh(_snapshot(last_error=self.LONG_ERROR), None)
        self.assertLessEqual(self.window.get_preferred_width().minimum_width, baseline)

    def test_long_error_does_not_raise_natural_width_beyond_default(self):
        self.window.refresh(_snapshot(last_error=self.LONG_ERROR), None)
        self.assertLessEqual(self.window.get_preferred_width().natural_width, _DEFAULT_WIDTH)

    def test_full_status_text_available_as_tooltip(self):
        self.window.refresh(_snapshot(last_error=self.LONG_ERROR), None)
        self.assertIn(self.LONG_ERROR, self.window._status_label.get_tooltip_text())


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
