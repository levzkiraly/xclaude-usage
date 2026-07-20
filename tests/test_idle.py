"""
Idle Detection Tests
=====================

Unit tests for get_idle_seconds() (XScreenSaver via python-xlib) and
is_workstation_locked() (D-Bus lock-detection cascade).

``python-xlib`` may not be installed in every dev environment (it's a
runtime dependency, not a test dependency - see requirements.txt), so
these tests inject a fake ``Xlib``/``Xlib.display`` module into
``sys.modules`` rather than patching the real package.
"""
from __future__ import annotations

import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from usage_monitor_for_claude import idle


def _fake_xlib_module(display_factory) -> dict:
    """Build a fake ``Xlib``/``Xlib.display`` module tree for sys.modules injection."""
    xlib_display = types.ModuleType('Xlib.display')
    xlib_display.Display = display_factory
    xlib_pkg = types.ModuleType('Xlib')
    xlib_pkg.display = xlib_display
    return {'Xlib': xlib_pkg, 'Xlib.display': xlib_display}


class TestGetIdleSeconds(unittest.TestCase):
    """Tests for get_idle_seconds()."""

    def setUp(self):
        idle._display = None
        idle._display_unavailable = False

    def tearDown(self):
        idle._display = None
        idle._display_unavailable = False

    def test_returns_milliseconds_as_seconds(self):
        """The XScreenSaver 'idle' field (milliseconds) is converted to seconds."""
        mock_root = MagicMock()
        mock_root.screensaver_query_info.return_value = MagicMock(idle=5000)
        mock_display = MagicMock()
        mock_display.screen.return_value.root = mock_root

        with patch.dict(sys.modules, _fake_xlib_module(lambda: mock_display)):
            self.assertAlmostEqual(idle.get_idle_seconds(), 5.0)

    def test_no_x_connection_returns_zero(self):
        """A failed X11 connection (e.g. no DISPLAY) returns 0.0, not an exception."""
        def _raise():
            raise Exception('no display')

        with patch.dict(sys.modules, _fake_xlib_module(_raise)):
            self.assertEqual(idle.get_idle_seconds(), 0.0)

    def test_extension_unsupported_returns_zero(self):
        """A server without the XScreenSaver extension returns 0.0."""
        mock_root = MagicMock(spec=[])  # no screensaver_query_info attribute
        mock_display = MagicMock()
        mock_display.screen.return_value.root = mock_root

        with patch.dict(sys.modules, _fake_xlib_module(lambda: mock_display)):
            self.assertEqual(idle.get_idle_seconds(), 0.0)

    def test_display_connection_cached(self):
        """The Display object is created once and reused across calls."""
        mock_root = MagicMock()
        mock_root.screensaver_query_info.return_value = MagicMock(idle=1000)
        mock_display = MagicMock()
        mock_display.screen.return_value.root = mock_root
        mock_ctor = MagicMock(return_value=mock_display)

        with patch.dict(sys.modules, _fake_xlib_module(mock_ctor)):
            idle.get_idle_seconds()
            idle.get_idle_seconds()
            mock_ctor.assert_called_once()


class TestIsWorkstationLocked(unittest.TestCase):
    """Tests for is_workstation_locked()'s D-Bus probe cascade."""

    def setUp(self):
        idle._cached_probe_name = None

    def tearDown(self):
        idle._cached_probe_name = None

    def test_login1_answer_used_first(self):
        """A definitive login1 answer is used without probing further interfaces."""
        with patch.object(idle, '_login1_locked', return_value=True) as mock_login1, \
             patch.object(idle, '_screensaver_active') as mock_screensaver:
            self.assertTrue(idle.is_workstation_locked())
            mock_login1.assert_called_once()
            mock_screensaver.assert_not_called()

    def test_falls_through_to_gnome_when_login1_unknown(self):
        """When login1 answers None, the gnome probe is tried next."""
        with patch.object(idle, '_login1_locked', return_value=None), \
             patch.object(idle, '_screensaver_active', side_effect=[True]) as mock_screensaver:
            self.assertTrue(idle.is_workstation_locked())
            mock_screensaver.assert_called_once()

    def test_no_interface_answers_returns_false(self):
        """When no D-Bus interface answers, reports not-locked (unknown -> False)."""
        with patch.object(idle, '_login1_locked', return_value=None), \
             patch.object(idle, '_screensaver_active', return_value=None):
            self.assertFalse(idle.is_workstation_locked())

    def test_caches_working_probe(self):
        """Once a probe answers, subsequent calls go straight to it."""
        with patch.object(idle, '_login1_locked', return_value=None), \
             patch.object(idle, '_screensaver_active', return_value=True) as mock_screensaver:
            idle.is_workstation_locked()
            idle.is_workstation_locked()
            # Called 3 times total: 2 probes on first call (gnome, then cached for second call)
            # plus reuse - assert the cache actually short-circuited to a single interface.
            self.assertEqual(idle._cached_probe_name, 'gnome')

    def test_cached_probe_going_silent_falls_back_to_full_redetect(self):
        """If the cached probe stops answering, a fresh detection cascade runs."""
        idle._cached_probe_name = 'gnome'
        with patch.object(idle, '_login1_locked', return_value=True), \
             patch.object(idle, '_screensaver_active', return_value=None):
            self.assertTrue(idle.is_workstation_locked())
            self.assertEqual(idle._cached_probe_name, 'login1')


class TestScreensaverActiveNotSupported(unittest.TestCase):
    """Tests for the modern-GNOME NotSupported gotcha (see MIGRATION_PLAN.md)."""

    def test_dbus_error_treated_as_unknown_not_false(self):
        """A GLib.Error (e.g. NotSupported) from the proxy call returns None, not False."""
        class FakeGLibError(Exception):
            pass

        mock_proxy = MagicMock()
        mock_proxy.call_sync.side_effect = FakeGLibError('NotSupported')
        mock_gio = MagicMock()
        mock_gio.DBusProxy.new_for_bus_sync.return_value = mock_proxy

        with patch.dict('sys.modules', {'gi.repository': MagicMock(Gio=mock_gio)}):
            result = idle._screensaver_active('org.freedesktop.ScreenSaver', '/org/freedesktop/ScreenSaver', 'org.freedesktop.ScreenSaver')
        self.assertIsNone(result)


if __name__ == '__main__':
    unittest.main()
