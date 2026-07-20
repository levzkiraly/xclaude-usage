"""
Usage Bar Widget Tests
=======================

Unit tests for _parse_color() and UsageBarWidget.set_data().

Constructing a Gtk.DrawingArea requires a live (or Xvfb) X display -
see MIGRATION_PLAN.md "Tests" for the ``xvfb-run`` CI note.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from usage_monitor_for_claude.bars import UsageBarWidget, _parse_color


class TestParseColor(unittest.TestCase):
    """Tests for _parse_color()'s CSS-style hex color parsing."""

    def test_six_digit_hex_defaults_opaque(self):
        self.assertEqual(_parse_color('#1e1e1e'), (0x1e / 255, 0x1e / 255, 0x1e / 255, 1.0))

    def test_eight_digit_hex_with_alpha(self):
        r, g, b, a = _parse_color('#ff000080')
        self.assertAlmostEqual(r, 1.0)
        self.assertAlmostEqual(g, 0.0)
        self.assertAlmostEqual(b, 0.0)
        self.assertAlmostEqual(a, 0x80 / 255)

    def test_three_digit_shorthand(self):
        """#rgb expands each digit (e.g. 'f' -> 'ff')."""
        self.assertEqual(_parse_color('#fff'), (1.0, 1.0, 1.0, 1.0))

    def test_four_digit_shorthand_with_alpha(self):
        """#rgba (e.g. '#000c') expands each digit, including alpha."""
        r, g, b, a = _parse_color('#000c')
        self.assertAlmostEqual(r, 0.0)
        self.assertAlmostEqual(g, 0.0)
        self.assertAlmostEqual(b, 0.0)
        self.assertAlmostEqual(a, 0xcc / 255)


class TestUsageBarWidgetSetData(unittest.TestCase):
    """Tests for UsageBarWidget.set_data()."""

    def test_fill_pct_clamped_to_unit_range(self):
        bar = UsageBarWidget()
        with patch.object(bar, 'queue_draw'):
            bar.set_data(1.5, [], None, False)
            self.assertEqual(bar._fill_pct, 1.0)
            bar.set_data(-0.5, [], None, False)
            self.assertEqual(bar._fill_pct, 0.0)

    def test_marker_rel_clamped(self):
        bar = UsageBarWidget()
        with patch.object(bar, 'queue_draw'):
            bar.set_data(0.5, [], 1.2, False)
            self.assertEqual(bar._marker_rel, 1.0)

    def test_marker_rel_none_stays_none(self):
        bar = UsageBarWidget()
        with patch.object(bar, 'queue_draw'):
            bar.set_data(0.5, [], None, False)
            self.assertIsNone(bar._marker_rel)

    def test_dividers_and_warn_stored(self):
        bar = UsageBarWidget()
        with patch.object(bar, 'queue_draw'):
            bar.set_data(0.5, [0.2, 0.4, 0.6, 0.8], 0.3, True)
            self.assertEqual(bar._dividers, [0.2, 0.4, 0.6, 0.8])
            self.assertTrue(bar._warn)

    def test_set_data_triggers_redraw(self):
        bar = UsageBarWidget()
        with patch.object(bar, 'queue_draw') as mock_redraw:
            bar.set_data(0.5, [], None, False)
            mock_redraw.assert_called_once()


if __name__ == '__main__':
    unittest.main()
