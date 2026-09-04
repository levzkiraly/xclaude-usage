# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- The app menu's autostart item is now labelled "Start at login" instead of "Start with Windows" - the leftover Windows wording did not describe what the item does on Linux
- The app menu's "Test event commands" submenu now ends with a "What are event commands?" entry that opens the documentation - previously its items were greyed out with nothing to explain that they need event commands configured first

### Fixed

- The window no longer grows wider and refuses to be resized back after a long error message appears in the status line - the status text is now shortened with an ellipsis and shown in full as a tooltip
- The status line's "Updated N ago" and "Next update in N" counters no longer stay stuck at zero - they now count up and down every second as expected
- The app menu's "Restart" item now actually restarts the app instead of only closing it

### Removed

- The app menu's "Show Claude Usage" item - it only re-focused the window it was opened from, a leftover from the Windows tray menu

## [0.1.0] - 2026-07-16

### Added

- Initial X11/Linux release, ported from [Usage Monitor for Claude](https://github.com/jens-duttke/usage-monitor-for-claude) v1.18.0 (Windows) - see `MIGRATION_PLAN.md` for the full architectural reasoning behind the port
- Native GTK3 UI throughout (no embedded browser, no HTML/CSS/JS) - account info, dynamically detected usage bars, extra usage, and a status line, all rendered with the desktop's actual GTK theme
- Idle detection via the XScreenSaver X extension; screen-lock detection via a D-Bus probe cascade (`org.freedesktop.login1`, `org.gnome.ScreenSaver`, `org.freedesktop.ScreenSaver`, `org.xfce.ScreenSaver`), falling back to idle-time alone when no interface answers
- POSIX file-lock-based single-instance enforcement with a replace-running-instance prompt
- `.desktop`-file-based autostart, per the freedesktop.org Autostart Specification
- Desktop notifications via `org.freedesktop.Notifications` (libnotify)
- App-menu action surface (show, autostart toggle, test event commands, restart, project link, quit) replacing the Windows version's tray context menu
- All Windows-only features carried over in spirit: adaptive polling, smart threshold alerts (time-aware mode), reset notifications, automatic token refresh, event commands, 13-language i18n, and full settings-file customization

### Deferred

- Tray-icon support is deferred out of scope for this release - see `MIGRATION_PLAN.md`'s "Deferred: tray icon" section for why, and the plan for `AyatanaAppIndicator3`-based tray support in a future release
