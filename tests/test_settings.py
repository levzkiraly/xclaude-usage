"""
Settings Tests
================

Unit tests for settings file loading and settings constant overrides.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

import usage_monitor_for_claude.settings as settings_mod


def _load(app_dir: Path, home_dir: Path) -> dict:
    """Call _load_settings with controlled app_dir and home_dir."""
    fake_file = str(app_dir / 'usage_monitor_for_claude' / 'settings.py')
    with patch.object(settings_mod, '__file__', fake_file), \
         patch.object(Path, 'home', return_value=home_dir), \
         patch.object(settings_mod, '_show_error_dialog', MagicMock()):
        return settings_mod._load_settings()


class TestLoadSettings(unittest.TestCase):
    """Tests for _load_settings() file discovery and parsing."""

    def test_no_file_returns_empty_dict(self):
        """Missing settings file in both locations returns empty dict."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            result = _load(Path(app_tmp), Path(home_tmp))
        self.assertEqual(result, {})

    def test_app_dir_file_loaded(self):
        """Settings file next to the app is found and loaded."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            settings = {'poll_interval': 300}
            (Path(app_tmp) / settings_mod.SETTINGS_FILENAME).write_text(json.dumps(settings), encoding='utf-8')
            result = _load(Path(app_tmp), Path(home_tmp))
        self.assertEqual(result, settings)

    def test_home_dir_fallback(self):
        """Falls back to ~/.claude/ when no file next to app."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            claude_dir = Path(home_tmp) / '.claude'
            claude_dir.mkdir()
            settings = {'bg': '#000000'}
            (claude_dir / settings_mod.SETTINGS_FILENAME).write_text(json.dumps(settings), encoding='utf-8')
            result = _load(Path(app_tmp), Path(home_tmp))
        self.assertEqual(result, settings)

    def test_custom_config_dir_fallback(self):
        """Falls back to CLAUDE_CONFIG_DIR when no file next to app."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as config_tmp:
            config_dir = Path(config_tmp)
            settings = {'bg': '#111111'}
            (config_dir / settings_mod.SETTINGS_FILENAME).write_text(json.dumps(settings), encoding='utf-8')
            fake_file = str(Path(app_tmp) / 'usage_monitor_for_claude' / 'settings.py')
            with patch.object(settings_mod, '__file__', fake_file), \
                 patch.dict('os.environ', {'CLAUDE_CONFIG_DIR': config_tmp}), \
                 patch.object(settings_mod, '_show_error_dialog', MagicMock()):
                result = settings_mod._load_settings()
        self.assertEqual(result, settings)

    def test_app_dir_takes_priority(self):
        """File next to app wins over ~/.claude/ file."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            app_settings = {'poll_interval': 60}
            home_settings = {'poll_interval': 300}
            (Path(app_tmp) / settings_mod.SETTINGS_FILENAME).write_text(json.dumps(app_settings), encoding='utf-8')
            claude_dir = Path(home_tmp) / '.claude'
            claude_dir.mkdir()
            (claude_dir / settings_mod.SETTINGS_FILENAME).write_text(json.dumps(home_settings), encoding='utf-8')
            result = _load(Path(app_tmp), Path(home_tmp))
        self.assertEqual(result['poll_interval'], 60)

    def test_empty_json_object(self):
        """An empty JSON object is valid and returns empty dict."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            (Path(app_tmp) / settings_mod.SETTINGS_FILENAME).write_text('{}', encoding='utf-8')
            result = _load(Path(app_tmp), Path(home_tmp))
        self.assertEqual(result, {})

    def test_empty_file_returns_empty_dict(self):
        """A completely empty file is treated as no settings."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            (Path(app_tmp) / settings_mod.SETTINGS_FILENAME).write_text('', encoding='utf-8')
            result = _load(Path(app_tmp), Path(home_tmp))
        self.assertEqual(result, {})

    def test_invalid_json_returns_empty_dict(self):
        """Malformed JSON shows error and returns empty dict."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            (Path(app_tmp) / settings_mod.SETTINGS_FILENAME).write_text('{broken', encoding='utf-8')
            result = _load(Path(app_tmp), Path(home_tmp))
        self.assertEqual(result, {})

    def test_invalid_json_shows_error_dialog(self):
        """Malformed JSON triggers the GTK error dialog."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            (Path(app_tmp) / settings_mod.SETTINGS_FILENAME).write_text('{broken', encoding='utf-8')
            fake_file = str(Path(app_tmp) / 'usage_monitor_for_claude' / 'settings.py')
            mock_dialog = MagicMock()
            with patch.object(settings_mod, '__file__', fake_file), \
                 patch.object(Path, 'home', return_value=Path(home_tmp)), \
                 patch.object(settings_mod, '_show_error_dialog', mock_dialog):
                settings_mod._load_settings()
            mock_dialog.assert_called_once()

    def test_json_array_returns_empty_dict(self):
        """JSON root that is not an object shows error and returns empty dict."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            (Path(app_tmp) / settings_mod.SETTINGS_FILENAME).write_text('[1, 2, 3]', encoding='utf-8')
            result = _load(Path(app_tmp), Path(home_tmp))
        self.assertEqual(result, {})

    def test_unreadable_file_returns_empty_dict(self):
        """File that cannot be read returns empty dict."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            fake_file = str(Path(app_tmp) / 'usage_monitor_for_claude' / 'settings.py')
            with patch.object(settings_mod, '__file__', fake_file), \
                 patch.object(Path, 'home', return_value=Path(home_tmp)), \
                 patch.object(settings_mod, '_show_error_dialog', MagicMock()), \
                 patch.object(Path, 'is_file', return_value=True), \
                 patch.object(Path, 'read_text', side_effect=PermissionError('access denied')):
                result = settings_mod._load_settings()
        self.assertEqual(result, {})

    def test_frozen_uses_executable_dir(self):
        """When frozen, looks next to sys.executable."""
        with TemporaryDirectory() as exe_tmp, TemporaryDirectory() as home_tmp:
            settings = {'poll_error': 10}
            (Path(exe_tmp) / settings_mod.SETTINGS_FILENAME).write_text(json.dumps(settings), encoding='utf-8')
            with patch.object(settings_mod.sys, 'frozen', True, create=True), \
                 patch.object(settings_mod.sys, 'executable', str(Path(exe_tmp) / 'xclaude-usage')), \
                 patch.object(Path, 'home', return_value=Path(home_tmp)), \
                 patch.object(settings_mod, '_show_error_dialog', MagicMock()):
                result = settings_mod._load_settings()
        self.assertEqual(result, settings)

    def test_invalid_value_type_dropped_during_load(self):
        """Invalid value types are dropped during loading, error dialog shown."""
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            settings = {'poll_interval': 'not_a_number', 'poll_fast': 30}
            (Path(app_tmp) / settings_mod.SETTINGS_FILENAME).write_text(json.dumps(settings), encoding='utf-8')
            fake_file = str(Path(app_tmp) / 'usage_monitor_for_claude' / 'settings.py')
            mock_dialog = MagicMock()
            with patch.object(settings_mod, '__file__', fake_file), \
                 patch.object(Path, 'home', return_value=Path(home_tmp)), \
                 patch.object(settings_mod, '_show_error_dialog', mock_dialog):
                result = settings_mod._load_settings()
            self.assertNotIn('poll_interval', result)
            self.assertEqual(result['poll_fast'], 30)
            mock_dialog.assert_called_once()


class TestSettingsOverrides(unittest.TestCase):
    """Tests that settings values properly override default constants."""

    def test_unknown_keys_ignored(self):
        """Unknown keys in settings are silently ignored, overrides still applied."""
        settings = {'unknown_key': 'value', 'poll_interval': 90}
        self._assert_overrides(settings, [('poll_interval', 90)], absent=['poll_fast'])

    def test_polling_overrides(self):
        """Polling constants are overridden by settings."""
        settings = {'poll_interval': 300, 'poll_fast': 30, 'poll_fast_extra': 5, 'poll_error': 10}
        self._assert_overrides(settings, [
            ('poll_interval', 300), ('poll_fast', 30), ('poll_fast_extra', 5), ('poll_error', 10),
        ])

    def test_window_color_overrides(self):
        """Window color constants are overridden by settings."""
        settings = {'bg': '#000000', 'fg': '#ffffff', 'bar_fg': '#00ff00'}
        self._assert_overrides(settings, [('bg', '#000000'), ('fg', '#ffffff'), ('bar_fg', '#00ff00')])

    def test_partial_override_keeps_defaults(self):
        """Overriding one key does not affect other keys."""
        settings = {'poll_interval': 300}
        self._assert_overrides(settings, [('poll_interval', 300)], absent=['poll_fast', 'bg', 'alert_thresholds_extra_usage'])

    def test_threshold_overrides(self):
        """Alert threshold lists are overridden by settings."""
        settings = {'alert_thresholds_extra_usage': [70, 90], 'alert_thresholds_five_hour': [80]}
        self._assert_overrides(settings, [
            ('alert_thresholds_extra_usage', [70, 90]),
            ('alert_thresholds_five_hour', [80]),
        ], absent=['alert_thresholds_seven_day'])

    def _assert_overrides(self, settings: dict, expected: list[tuple[str, object]], absent: list[str] | None = None) -> None:
        with TemporaryDirectory() as app_tmp, TemporaryDirectory() as home_tmp:
            (Path(app_tmp) / settings_mod.SETTINGS_FILENAME).write_text(json.dumps(settings), encoding='utf-8')
            loaded = _load(Path(app_tmp), Path(home_tmp))

        for key, value in expected:
            self.assertIn(key, loaded, f'{key} should be in loaded settings')
            self.assertEqual(loaded[key], value, f'{key} should be {value!r}, got {loaded[key]!r}')

        for key in (absent or []):
            self.assertNotIn(key, loaded, f'{key} should not be in loaded settings')


class TestSettingsValidation(unittest.TestCase):
    """Tests that invalid setting values are rejected with an error dialog."""

    def test_valid_settings_no_error_dialog(self):
        """Valid settings pass through without an error dialog."""
        data = {'poll_interval': 300, 'bg': '#000'}
        result, mock = self._run_validate(data)
        self.assertEqual(result, data)
        mock.assert_not_called()

    def test_string_for_numeric_key(self):
        """String value for numeric key is dropped."""
        result, mock = self._run_validate({'poll_interval': 'abc'})
        self.assertNotIn('poll_interval', result)
        mock.assert_called_once()

    def test_bool_for_numeric_key(self):
        """Boolean for numeric key is dropped (bool is subclass of int)."""
        result, _ = self._run_validate({'poll_fast': True})
        self.assertNotIn('poll_fast', result)

    def test_negative_numeric_value(self):
        """Negative numeric value is dropped."""
        result, _ = self._run_validate({'poll_error': -5})
        self.assertNotIn('poll_error', result)

    def test_zero_numeric_value(self):
        """Zero numeric value is dropped (must be > 0)."""
        result, _ = self._run_validate({'poll_interval': 0})
        self.assertNotIn('poll_interval', result)

    def test_non_string_color(self):
        """Non-string value for color key is dropped."""
        result, _ = self._run_validate({'bg': 42})
        self.assertNotIn('bg', result)

    def test_multiple_errors_single_dialog(self):
        """Multiple invalid values produce exactly one error dialog."""
        result, mock = self._run_validate({'poll_interval': 'x', 'bg': 42, 'poll_fast': -1})
        mock.assert_called_once()
        self.assertEqual(result, {})

    # time_format validation

    def test_time_format_24h_valid(self):
        result, mock = self._run_validate({'time_format': '24h'})
        self.assertEqual(result['time_format'], '24h')
        mock.assert_not_called()

    def test_time_format_unknown_value_dropped(self):
        result, mock = self._run_validate({'time_format': 'military'})
        self.assertNotIn('time_format', result)
        mock.assert_called_once()

    # idle_pause (non-negative numeric)

    def test_idle_pause_zero_valid(self):
        result, mock = self._run_validate({'idle_pause': 0})
        self.assertEqual(result['idle_pause'], 0)
        mock.assert_not_called()

    def test_idle_pause_negative_dropped(self):
        result, mock = self._run_validate({'idle_pause': -1})
        self.assertNotIn('idle_pause', result)
        mock.assert_called_once()

    # Threshold arrays

    def test_valid_threshold_array(self):
        result, mock = self._run_validate({'alert_thresholds_five_hour': [80, 95]})
        self.assertEqual(result['alert_thresholds_five_hour'], [80, 95])
        mock.assert_not_called()

    def test_threshold_array_sorted_and_deduped(self):
        result, _ = self._run_validate({'alert_thresholds_five_hour': [95, 80, 50, 80]})
        self.assertEqual(result['alert_thresholds_five_hour'], [50, 80, 95])

    def test_threshold_not_array_dropped(self):
        result, mock = self._run_validate({'alert_thresholds_five_hour': 80})
        self.assertNotIn('alert_thresholds_five_hour', result)
        mock.assert_called_once()

    def test_threshold_over_100_dropped(self):
        result, _ = self._run_validate({'alert_thresholds_five_hour': [80, 101]})
        self.assertNotIn('alert_thresholds_five_hour', result)

    # Command validation (string or array of strings)

    def test_on_reset_command_string_normalized_to_list(self):
        result, mock = self._run_validate({'on_reset_command': 'echo hello'})
        self.assertEqual(result['on_reset_command'], ['echo hello'])
        mock.assert_not_called()

    def test_on_reset_command_list_valid(self):
        result, mock = self._run_validate({'on_reset_command': ['cmd1', 'cmd2']})
        self.assertEqual(result['on_reset_command'], ['cmd1', 'cmd2'])
        mock.assert_not_called()

    def test_on_reset_command_non_string_dropped(self):
        result, mock = self._run_validate({'on_reset_command': 42})
        self.assertNotIn('on_reset_command', result)
        mock.assert_called_once()

    def _run_validate(self, data: dict) -> tuple[dict, MagicMock]:
        """Run _validate with the error dialog mocked and return (result, mock)."""
        mock_dialog = MagicMock()
        with patch.object(settings_mod, '_show_error_dialog', mock_dialog):
            result = settings_mod._validate(dict(data), Path('/fake/settings.json'))
        return result, mock_dialog


class TestPopupFieldsValidation(unittest.TestCase):
    """Tests for popup_fields setting validation."""

    def _run_validate(self, data: dict) -> tuple[dict, MagicMock]:
        mock_dialog = MagicMock()
        with patch.object(settings_mod, '_show_error_dialog', mock_dialog):
            result = settings_mod._validate(dict(data), Path('/fake/settings.json'))
        return result, mock_dialog

    def test_valid_list_with_wildcard(self):
        result, mock = self._run_validate({'popup_fields': ['five_hour', '*']})
        self.assertEqual(result['popup_fields'], ['five_hour', '*'])
        mock.assert_not_called()

    def test_multiple_wildcards_dropped(self):
        result, mock = self._run_validate({'popup_fields': ['*', 'five_hour', '*']})
        self.assertNotIn('popup_fields', result)
        mock.assert_called_once()

    def test_duplicates_removed(self):
        result, mock = self._run_validate({'popup_fields': ['five_hour', 'seven_day', 'five_hour', '*']})
        self.assertEqual(result['popup_fields'], ['five_hour', 'seven_day', '*'])
        mock.assert_not_called()


class TestGetAlertThresholds(unittest.TestCase):
    """Tests for get_alert_thresholds() lookup logic."""

    def test_five_hour_returns_session_thresholds(self):
        thresholds = {'five_hour': [70, 90], 'seven_day': [80, 95], 'extra_usage': [50]}
        with patch.object(settings_mod, '_ALERT_THRESHOLDS', thresholds), \
             patch.object(settings_mod, '_S', {}):
            self.assertEqual(settings_mod.get_alert_thresholds('five_hour'), [70, 90])

    def test_seven_day_sonnet_falls_back_to_weekly(self):
        thresholds = {'five_hour': [70], 'seven_day': [80, 95], 'extra_usage': [50]}
        with patch.object(settings_mod, '_ALERT_THRESHOLDS', thresholds), \
             patch.object(settings_mod, '_S', {}):
            self.assertEqual(settings_mod.get_alert_thresholds('seven_day_sonnet'), [80, 95])

    def test_exact_settings_override(self):
        thresholds = {'five_hour': [70], 'seven_day': [80, 95], 'extra_usage': [50]}
        settings = {'alert_thresholds_seven_day_opus': [50, 80]}
        with patch.object(settings_mod, '_ALERT_THRESHOLDS', thresholds), \
             patch.object(settings_mod, '_S', settings):
            self.assertEqual(settings_mod.get_alert_thresholds('seven_day_opus'), [50, 80])

    def test_unknown_variant_returns_empty(self):
        with patch.object(settings_mod, '_ALERT_THRESHOLDS', {'five_hour': [80], 'seven_day': [80]}), \
             patch.object(settings_mod, '_S', {}):
            self.assertEqual(settings_mod.get_alert_thresholds('unknown'), [])


class TestDetectSystemTimeFormat(unittest.TestCase):
    """Tests for _detect_system_time_format()'s nl_langinfo(T_FMT)-based detection."""

    def test_24h_format_string(self):
        """A %H-based format string maps to '24h'."""
        with patch.object(settings_mod._locale, 'nl_langinfo', return_value='%H:%M:%S'):
            self.assertEqual(settings_mod._detect_system_time_format(), '24h')

    def test_12h_format_string_with_percent_p(self):
        """A %p (AM/PM)-based format string maps to '12h'."""
        with patch.object(settings_mod._locale, 'nl_langinfo', return_value='%I:%M:%S %p'):
            self.assertEqual(settings_mod._detect_system_time_format(), '12h')

    def test_locale_error_falls_back_to_24h(self):
        """A locale query failure falls back to '24h'."""
        with patch.object(settings_mod._locale, 'setlocale', side_effect=settings_mod._locale.Error):
            self.assertEqual(settings_mod._detect_system_time_format(), '24h')


if __name__ == '__main__':
    unittest.main()
