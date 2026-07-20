# Privacy Policy

**Xclaude Usage** is a local desktop application that monitors your Claude API usage.

## Data Collection

This application does **not** collect, store, or transmit any personal data.

## Network Communication

The application communicates exclusively with `api.anthropic.com` to retrieve your current API usage
data. No other network connections are made.

## Credentials

The application reads your existing Claude OAuth token from the local Claude CLI configuration file
(`~/.claude/.credentials.json`). This token is:

- Used solely in HTTP Authorization headers to authenticate with the Anthropic API
- Never logged, stored elsewhere, copied, or transmitted to any third party

## Local Storage

Usage data is kept in memory only and discarded when the application closes. The application writes
to disk only in these two cases, neither of which contains usage data or credentials:

- **Single-instance lock file** (`$XDG_RUNTIME_DIR/xclaude-usage.lock`, or
  `~/.local/state/usage-monitor-for-claude/` as a fallback): contains only this process's PID and
  version string, used to detect and offer to replace an already-running instance.
- **Autostart entry** (`~/.config/autostart/xclaude-usage.desktop`): written only if you enable
  "Start automatically" from the app menu; contains only the launch command, per the
  freedesktop.org Autostart Specification.

An optional settings file (`usage-monitor-settings.json`) is read-only - the application never
creates or modifies it.

## Third-Party Services

The application does not integrate with any analytics, tracking, advertising, or telemetry services.
Desktop notifications are shown via your system's local notification daemon
(`org.freedesktop.Notifications` over D-Bus) and never leave your machine.

## Contact

For questions about this privacy policy, please open an issue at
https://github.com/levzkiraly/xclaude-usage/issues
