"""
Application Tests
===================

Unit tests for the application module: threshold alerts, update orchestration,
adaptive polling interval, and reset notifications.

Notifications go through the module-level ``notify()`` function (see
notifications.py) rather than a tray icon's ``.notify()`` method now that
the tray is deferred - see MIGRATION_PLAN.md "app.py".
"""
from __future__ import annotations

import time
import unittest
from unittest.mock import MagicMock, patch

from usage_monitor_for_claude.app import POLL_FAST, XclaudeUsageApp, _align_to_reset
from usage_monitor_for_claude.cache import UpdateResult
from usage_monitor_for_claude.claude_cli import RefreshResult


def _make_app(thresholds: list[float] | None = None) -> XclaudeUsageApp:
    """Create an XclaudeUsageApp with configurable alert thresholds.

    Constructing the app does not call ``do_startup()``/register actions -
    those only run when the app is registered with GLib (``.run()``), so
    plain business-logic methods can be exercised directly.
    """
    if thresholds is None:
        thresholds = [80, 95]
    app = XclaudeUsageApp()
    app._thresholds_patch = patch('usage_monitor_for_claude.app.get_alert_thresholds', return_value=thresholds)
    app._thresholds_patch.start()
    return app


def _cleanup(app: XclaudeUsageApp) -> None:
    app._thresholds_patch.stop()


# ---------------------------------------------------------------------------
# _align_to_reset
# ---------------------------------------------------------------------------

class TestAlignToReset(unittest.TestCase):
    """Tests for _align_to_reset()."""

    def test_no_upcoming_reset_unchanged(self):
        self.assertEqual(_align_to_reset(180, None), (180, False))

    def test_reset_far_away_unchanged(self):
        interval, aligned = _align_to_reset(180, 10000)
        self.assertFalse(aligned)
        self.assertEqual(interval, 180)

    def test_reset_imminent_uses_poll_fast(self):
        interval, aligned = _align_to_reset(180, 5)
        self.assertTrue(aligned)
        self.assertEqual(interval, POLL_FAST)


# ---------------------------------------------------------------------------
# _check_threshold_alerts
# ---------------------------------------------------------------------------

class TestCheckThresholdAlerts(unittest.TestCase):
    """Tests for _check_threshold_alerts() notification logic."""

    def setUp(self):
        self.app = _make_app()
        self._cmd_patch = patch('usage_monitor_for_claude.app.run_event_command')
        self._notify_patch = patch('usage_monitor_for_claude.app.notify')
        self._cmd_patch.start()
        self.mock_notify = self._notify_patch.start()

    def tearDown(self):
        self._notify_patch.stop()
        self._cmd_patch.stop()
        _cleanup(self.app)

    def test_notification_on_first_crossing(self):
        """Notification fires when usage crosses a threshold for the first time."""
        self.app._check_threshold_alerts({'five_hour': {'utilization': 82}})

        self.mock_notify.assert_called_once()
        args = self.mock_notify.call_args[0]
        self.assertIn('82%', args[0])

    def test_no_duplicate_notification(self):
        """No notification if threshold was already notified."""
        self.app._check_threshold_alerts({'five_hour': {'utilization': 82}})
        self.mock_notify.reset_mock()

        self.app._check_threshold_alerts({'five_hour': {'utilization': 85}})

        self.mock_notify.assert_not_called()

    def test_higher_threshold_triggers_new_notification(self):
        """Crossing a higher threshold triggers a new notification."""
        self.app._check_threshold_alerts({'five_hour': {'utilization': 82}})
        self.mock_notify.reset_mock()

        self.app._check_threshold_alerts({'five_hour': {'utilization': 97}})

        self.mock_notify.assert_called_once()
        self.assertIn('97%', self.mock_notify.call_args[0][0])

    def test_jump_past_multiple_thresholds_single_notification(self):
        """Jumping from below all thresholds to above multiple shows only one notification."""
        self.app._check_threshold_alerts({'five_hour': {'utilization': 97}})

        self.mock_notify.assert_called_once()
        self.assertEqual(self.app._notified_thresholds.get('five_hour'), 95)

    def test_re_notification_after_usage_drops(self):
        """After usage drops below a threshold, it can re-trigger."""
        self.app._check_threshold_alerts({'five_hour': {'utilization': 82}})
        self.mock_notify.reset_mock()

        self.app._check_threshold_alerts({'five_hour': {'utilization': 30}})
        self.mock_notify.assert_not_called()

        self.app._check_threshold_alerts({'five_hour': {'utilization': 81}})
        self.mock_notify.assert_called_once()

    def test_no_notification_when_thresholds_empty(self):
        _cleanup(self.app)
        self.app = _make_app(thresholds=[])

        self.app._check_threshold_alerts({'five_hour': {'utilization': 99}})

        self.mock_notify.assert_not_called()

    def test_each_variant_tracked_independently(self):
        self.app._check_threshold_alerts({
            'five_hour': {'utilization': 82},
            'seven_day': {'utilization': 50},
        })

        self.mock_notify.assert_called_once()
        self.assertEqual(self.app._notified_thresholds.get('five_hour'), 80)
        self.assertEqual(self.app._notified_thresholds.get('seven_day', 0), 0)

    def test_variant_with_no_utilization_skipped(self):
        self.app._check_threshold_alerts({'five_hour': {'utilization': None}})
        self.mock_notify.assert_not_called()

    def test_extra_usage_excluded_from_regular_alerts(self):
        _cleanup(self.app)
        self.app = _make_app(thresholds=[50])

        with patch.object(self.app, '_check_extra_usage_alerts'):
            self.app._check_threshold_alerts({
                'extra_usage': {'is_enabled': True, 'monthly_limit': 1000, 'used_credits': 800, 'utilization': 80},
            })

        self.mock_notify.assert_not_called()

    def test_null_entry_skipped(self):
        self.app._check_threshold_alerts({'five_hour': None, 'seven_day': {'utilization': 82}})
        self.mock_notify.assert_called_once()


# ---------------------------------------------------------------------------
# Time-aware alerts
# ---------------------------------------------------------------------------

class TestTimeAwareAlerts(unittest.TestCase):
    """Tests for time-aware threshold alert suppression."""

    def setUp(self):
        self.app = _make_app()
        self._cmd_patch = patch('usage_monitor_for_claude.app.run_event_command')
        self._notify_patch = patch('usage_monitor_for_claude.app.notify')
        self._time_aware_patch = patch('usage_monitor_for_claude.app.ALERT_TIME_AWARE', True)
        self._below_patch = patch('usage_monitor_for_claude.app.ALERT_TIME_AWARE_BELOW', 100)
        self._cmd_patch.start()
        self.mock_notify = self._notify_patch.start()
        self._time_aware_patch.start()
        self._below_patch.start()

    def tearDown(self):
        self._below_patch.stop()
        self._time_aware_patch.stop()
        self._notify_patch.stop()
        self._cmd_patch.stop()
        _cleanup(self.app)

    def test_alert_suppressed_when_usage_behind_time(self):
        with patch('usage_monitor_for_claude.app.elapsed_pct', return_value=90.0):
            self.app._check_threshold_alerts({'five_hour': {'utilization': 82, 'resets_at': '2025-01-15T14:30:00+00:00'}})
        self.mock_notify.assert_not_called()

    def test_alert_shown_when_usage_ahead_of_time(self):
        with patch('usage_monitor_for_claude.app.elapsed_pct', return_value=50.0):
            self.app._check_threshold_alerts({'five_hour': {'utilization': 82, 'resets_at': '2025-01-15T14:30:00+00:00'}})
        self.mock_notify.assert_called_once()

    def test_fallback_when_elapsed_pct_none(self):
        with patch('usage_monitor_for_claude.app.elapsed_pct', return_value=None):
            self.app._check_threshold_alerts({'five_hour': {'utilization': 82}})
        self.mock_notify.assert_called_once()

    def test_disabled_when_false(self):
        self._time_aware_patch.stop()
        with patch('usage_monitor_for_claude.app.ALERT_TIME_AWARE', False):
            with patch('usage_monitor_for_claude.app.elapsed_pct', return_value=90.0):
                self.app._check_threshold_alerts({'five_hour': {'utilization': 82, 'resets_at': '2025-01-15T14:30:00+00:00'}})
        self._time_aware_patch.start()
        self.mock_notify.assert_called_once()


# ---------------------------------------------------------------------------
# Extra usage alerts
# ---------------------------------------------------------------------------

class TestExtraUsageAlerts(unittest.TestCase):
    """Tests for _check_extra_usage_alerts() notification logic."""

    def setUp(self):
        self.app = _make_app()
        self._cmd_patch = patch('usage_monitor_for_claude.app.run_event_command')
        self._notify_patch = patch('usage_monitor_for_claude.app.notify')
        self._cmd_patch.start()
        self.mock_notify = self._notify_patch.start()

    def tearDown(self):
        self._notify_patch.stop()
        self._cmd_patch.stop()
        _cleanup(self.app)

    def _extra_data(self, used: float = 0.0, limit: float = 1000, enabled: bool = True) -> dict:
        return {'extra_usage': {'is_enabled': enabled, 'monthly_limit': limit, 'used_credits': used, 'utilization': None}}

    def test_notification_at_threshold(self):
        self.app._check_extra_usage_alerts(self._extra_data(used=820, limit=1000))
        self.mock_notify.assert_called_once()
        self.assertIn('82%', self.mock_notify.call_args[0][0])

    def test_no_notification_below_threshold(self):
        self.app._check_extra_usage_alerts(self._extra_data(used=100, limit=1000))
        self.mock_notify.assert_not_called()

    def test_disabled_extra_usage_skipped(self):
        self.app._check_extra_usage_alerts(self._extra_data(used=950, limit=1000, enabled=False))
        self.mock_notify.assert_not_called()

    def test_zero_limit_skipped(self):
        self.app._check_extra_usage_alerts(self._extra_data(used=0, limit=0))
        self.mock_notify.assert_not_called()

    def test_called_from_check_threshold_alerts(self):
        data = self._extra_data(used=820, limit=1000)
        self.app._check_threshold_alerts(data)
        self.mock_notify.assert_called_once()


# ---------------------------------------------------------------------------
# update() orchestration
# ---------------------------------------------------------------------------

class TestUpdateOrchestration(unittest.TestCase):
    """Tests for update() delegating to cache and processing results."""

    def setUp(self):
        self.app = _make_app()
        self.app.window = None  # no real MainWindow constructed in these tests
        self._cmd_patch = patch('usage_monitor_for_claude.app.run_event_command')
        self._notify_patch = patch('usage_monitor_for_claude.app.notify')
        self._cmd_patch.start()
        self.mock_notify = self._notify_patch.start()

    def tearDown(self):
        self._notify_patch.stop()
        self._cmd_patch.stop()
        _cleanup(self.app)

    def test_skipped_update_does_nothing(self):
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=None)

        self.app.update()

        self.assertEqual(self.app._last_response, {})

    def test_success_updates_last_response(self):
        data = {'five_hour': {'utilization': 42.0}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.assertEqual(self.app._last_response, data)

    def test_error_updates_last_response(self):
        data = {'error': 'server down'}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.assertEqual(self.app._last_response, data)

    def test_token_refresh_notification(self):
        data = {'five_hour': {'utilization': 10.0}}
        refresh = RefreshResult(success=True, updated=True, old_version='2.1.38', new_version='2.1.69', error='')
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data, token_refresh=refresh)

        self.app.update()

        self.mock_notify.assert_called_once()
        args = self.mock_notify.call_args[0]
        self.assertIn('2.1.38', args[0])
        self.assertIn('2.1.69', args[0])

    def test_no_notification_when_no_cli_update(self):
        data = {'five_hour': {'utilization': 10.0}}
        refresh = RefreshResult(success=True, updated=False, old_version='2.1.69', new_version='2.1.69', error='')
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data, token_refresh=refresh)

        self.app.update()

        self.mock_notify.assert_not_called()

    def test_error_returns_before_threshold_checks(self):
        data = {'error': 'fail'}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        with patch.object(self.app, '_check_threshold_alerts') as mock_check:
            self.app.update()
            mock_check.assert_not_called()

    def test_update_tracks_previous_values(self):
        data = {'five_hour': {'utilization': 42.0}, 'seven_day': {'utilization': 15.0}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.assertEqual(self.app._prev_utilization.get('five_hour'), 42.0)
        self.assertEqual(self.app._prev_utilization.get('seven_day'), 15.0)

    def test_error_does_not_update_previous_values(self):
        self.app._prev_utilization = {'five_hour': 50.0, 'seven_day': 20.0}
        data = {'error': 'fail'}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.assertEqual(self.app._prev_utilization.get('five_hour'), 50.0)


# ---------------------------------------------------------------------------
# Reset notifications
# ---------------------------------------------------------------------------

class TestResetNotifications(unittest.TestCase):
    """Tests for quota reset notifications in update()."""

    def setUp(self):
        self.app = _make_app()
        self.app.window = None
        self._cmd_patch = patch('usage_monitor_for_claude.app.run_event_command')
        self._notify_patch = patch('usage_monitor_for_claude.app.notify')
        self._cmd_patch.start()
        self.mock_notify = self._notify_patch.start()

    def tearDown(self):
        self._notify_patch.stop()
        self._cmd_patch.stop()
        _cleanup(self.app)

    def test_5h_reset_notification(self):
        """Notification fires when 5h usage drops from >95% with 7d not blocking."""
        self.app._prev_utilization = {'five_hour': 97.0, 'seven_day': 50.0}
        data = {'five_hour': {'utilization': 10.0}, 'seven_day': {'utilization': 50.0}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.mock_notify.assert_called_once()

    def test_5h_reset_suppressed_when_7d_blocking(self):
        """No 5h reset notification when 7d is at 99%+."""
        self.app._prev_utilization = {'five_hour': 97.0, 'seven_day': 50.0}
        data = {'five_hour': {'utilization': 10.0}, 'seven_day': {'utilization': 99.5}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        with patch.object(self.app, '_check_threshold_alerts'):
            self.app.update()

        self.mock_notify.assert_not_called()

    def test_no_reset_notification_on_first_update(self):
        """No reset notification on first update (no previous values)."""
        data = {'five_hour': {'utilization': 10.0}, 'seven_day': {'utilization': 10.0}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.mock_notify.assert_not_called()

    def test_update_excludes_extra_usage_from_quota_tracking(self):
        data = {
            'five_hour': {'utilization': 42.0},
            'extra_usage': {'is_enabled': True, 'monthly_limit': 1000, 'used_credits': 500, 'utilization': 50.0},
        }
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.assertIn('five_hour', self.app._prev_utilization)
        self.assertNotIn('extra_usage', self.app._prev_utilization)

    @patch('usage_monitor_for_claude.app.is_workstation_locked', return_value=True)
    def test_5h_reset_notification_deferred_while_idle(self, _locked):
        """Reset notification is deferred (not shown) while user is away."""
        self.app._prev_utilization = {'five_hour': 97.0, 'seven_day': 50.0}
        data = {'five_hour': {'utilization': 10.0}, 'seven_day': {'utilization': 50.0}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.mock_notify.assert_not_called()
        self.assertEqual(len(self.app._deferred_notifications), 1)

    @patch('usage_monitor_for_claude.app.is_workstation_locked', return_value=True)
    def test_deferred_notification_shown_on_flush(self, _locked):
        self.app._prev_utilization = {'five_hour': 97.0, 'seven_day': 50.0}
        data = {'five_hour': {'utilization': 10.0}, 'seven_day': {'utilization': 50.0}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()
        self.mock_notify.assert_not_called()

        self.app._flush_deferred_notifications()

        self.mock_notify.assert_called_once()
        self.assertEqual(len(self.app._deferred_notifications), 0)


# ---------------------------------------------------------------------------
# Fast polling (adaptive)
# ---------------------------------------------------------------------------

class TestFastPolling(unittest.TestCase):
    """Tests for adaptive fast polling when session usage is increasing."""

    def setUp(self):
        self.app = _make_app()
        self.app.window = None
        self._cmd_patch = patch('usage_monitor_for_claude.app.run_event_command')
        self._notify_patch = patch('usage_monitor_for_claude.app.notify')
        self._cmd_patch.start()
        self._notify_patch.start()

    def tearDown(self):
        self._notify_patch.stop()
        self._cmd_patch.stop()
        _cleanup(self.app)

    def test_fast_polling_starts_on_usage_increase(self):
        self.app._prev_utilization = {'five_hour': 40.0, 'seven_day': 10.0}
        data = {'five_hour': {'utilization': 45.0}, 'seven_day': {'utilization': 10.0}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.assertGreater(self.app._fast_polls_remaining, 0)

    def test_fast_polling_decrements(self):
        self.app._prev_utilization = {'five_hour': 40.0, 'seven_day': 10.0}
        self.app._fast_polls_remaining = 2
        data = {'five_hour': {'utilization': 40.0}, 'seven_day': {'utilization': 10.0}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.assertEqual(self.app._fast_polls_remaining, 1)

    def test_fast_polling_not_below_zero(self):
        self.app._prev_utilization = {'five_hour': 40.0, 'seven_day': 10.0}
        self.app._fast_polls_remaining = 0
        data = {'five_hour': {'utilization': 40.0}, 'seven_day': {'utilization': 10.0}}
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data=data)

        self.app.update()

        self.assertEqual(self.app._fast_polls_remaining, 0)


# ---------------------------------------------------------------------------
# _calculate_poll_interval
# ---------------------------------------------------------------------------

class TestCalculatePollInterval(unittest.TestCase):
    """Tests for _calculate_poll_interval() adaptive interval logic."""

    def setUp(self):
        self.app = _make_app()
        self.app.cache = MagicMock()
        self.app.cache.rate_limit_remaining = 0

    def tearDown(self):
        _cleanup(self.app)

    def test_default_interval_when_no_special_state(self):
        from usage_monitor_for_claude.settings import POLL_INTERVAL
        self.app._last_response = {'five_hour': {'utilization': 10.0}}
        self.assertEqual(self.app._calculate_poll_interval(), POLL_INTERVAL)

    def test_error_uses_poll_error_interval(self):
        from usage_monitor_for_claude.settings import POLL_ERROR
        self.app._last_response = {'error': 'boom'}
        self.assertEqual(self.app._calculate_poll_interval(), POLL_ERROR)

    def test_fast_polls_remaining_uses_poll_fast(self):
        self.app._last_response = {'five_hour': {'utilization': 10.0}}
        self.app._fast_polls_remaining = 2
        self.assertEqual(self.app._calculate_poll_interval(), POLL_FAST)

    def test_rate_limited_uses_remaining_backoff(self):
        from usage_monitor_for_claude.settings import POLL_INTERVAL
        self.app._last_response = {'rate_limited': True}
        self.app.cache.rate_limit_remaining = POLL_INTERVAL + 200
        self.assertEqual(self.app._calculate_poll_interval(), POLL_INTERVAL + 200)


# ---------------------------------------------------------------------------
# _is_user_away
# ---------------------------------------------------------------------------

class TestIsUserAway(unittest.TestCase):
    """Tests for _is_user_away()."""

    def setUp(self):
        self.app = _make_app()

    def tearDown(self):
        _cleanup(self.app)

    @patch('usage_monitor_for_claude.app.is_workstation_locked', return_value=True)
    def test_locked_is_away(self, _locked):
        self.assertTrue(self.app._is_user_away())

    @patch('usage_monitor_for_claude.app.is_workstation_locked', return_value=False)
    @patch('usage_monitor_for_claude.app.get_idle_seconds', return_value=1000)
    @patch('usage_monitor_for_claude.app.IDLE_PAUSE', 300)
    def test_idle_past_threshold_is_away(self, _idle, _locked):
        self.assertTrue(self.app._is_user_away())

    @patch('usage_monitor_for_claude.app.is_workstation_locked', return_value=False)
    @patch('usage_monitor_for_claude.app.get_idle_seconds', return_value=10)
    @patch('usage_monitor_for_claude.app.IDLE_PAUSE', 300)
    def test_active_user_not_away(self, _idle, _locked):
        self.assertFalse(self.app._is_user_away())


# ---------------------------------------------------------------------------
# Status-line ticking
# ---------------------------------------------------------------------------

class TestStatusLineTicking(unittest.TestCase):
    """Tests for the window status line staying current between polls."""

    def setUp(self):
        self.app = _make_app()
        self.app.window = MagicMock()
        self.app.cache = MagicMock()
        self.app.cache.update.return_value = UpdateResult(data={'five_hour': {'utilization': 42.0}})

    def tearDown(self):
        _cleanup(self.app)

    def test_poll_now_restates_status_against_new_deadline(self):
        """The window must not be left showing the deadline that just elapsed."""
        self.app._next_poll_time = time.time() - 1

        self.app._poll_now()

        self.app.window.tick_status.assert_called_once()
        _snap, next_poll_time = self.app.window.tick_status.call_args[0]
        self.assertEqual(next_poll_time, self.app._next_poll_time)
        self.assertGreater(next_poll_time, time.time())

    @patch('usage_monitor_for_claude.app.is_workstation_locked', return_value=False)
    @patch('usage_monitor_for_claude.app.get_idle_seconds', return_value=0)
    def test_tick_updates_status_without_polling(self, _idle, _locked):
        self.app._next_poll_time = time.time() + 300

        self.app._tick()

        self.app.window.tick_status.assert_called_once_with(self.app.cache.snapshot, self.app._next_poll_time)
        self.app.cache.update.assert_not_called()

    @patch('usage_monitor_for_claude.app.is_workstation_locked', return_value=True)
    def test_tick_updates_status_while_user_away(self, _locked):
        self.app._next_poll_time = time.time() + 300

        self.app._tick()

        self.app.window.tick_status.assert_called_once()

    @patch('usage_monitor_for_claude.app.is_workstation_locked', return_value=False)
    @patch('usage_monitor_for_claude.app.get_idle_seconds', return_value=0)
    def test_tick_without_window_does_not_raise(self, _idle, _locked):
        self.app.window = None
        self.app._next_poll_time = time.time() + 300

        self.app._tick()


if __name__ == '__main__':
    unittest.main()
