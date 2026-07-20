# Xclaude Usage

**Monitor your Claude rate limits in real time - on Linux/X11.**

A native GTK3 application (no embedded browser, no HTML/CSS/JS) that shows your Claude usage at a
glance. Rate limits are shared across claude.ai, Claude Code, Claude Code Cowork, and IDE extensions
for VS Code and JetBrains - always know how much of your session and weekly limits (Sonnet, Opus,
Fable, Cowork, and any future quota types) you have left.

This is an X11/Linux port of [Usage Monitor for Claude](https://github.com/jens-duttke/usage-monitor-for-claude),
a Windows-only tray application by Jens Duttke. See `MIGRATION_PLAN.md` for the full architectural
reasoning behind the port - it is not a straight translation of the Windows app, but a redesign for
what a Linux-native version of this tool looks like.

## Features

- **Zero configuration** - authenticates through your existing Claude Code login, no API key or manual token entry needed
- **Native GTK3 widgets** throughout - account info, dynamically detected usage bars for all active quota types (Session, Weekly, Sonnet, Opus, Fable, Cowork, and any new quotas Anthropic adds) with [configurable field selection](docs/configuration.md#window-fields), extra usage, reset countdowns, and a status line - rendered with your desktop's actual GTK theme, not a fixed dark palette
- **Claude Code versions** - the window shows which version is installed in each environment (native CLI, VS Code, Cursor, Windsurf), making it easy to spot when your IDE extension is ahead of or behind the CLI
- **Smart alerts** - configurable threshold notifications per quota type (via `org.freedesktop.Notifications`), with time-aware mode that only alerts when usage outpaces elapsed time. Reset notifications when a nearly exhausted quota refills
- **[Event commands](docs/event-commands.md)** - run a custom shell command when a quota resets, a usage threshold is crossed, or the app starts up. Send push notifications to your phone, resume an AI agent, start a fresh 5-hour session automatically, play an alert sound, or trigger any custom workflow
- **Time marker** on each bar showing elapsed time in the current period, so you can instantly see whether your usage is ahead of or behind the clock; bars that outpace the clock turn red
- **Automatic token refresh** - when the OAuth session expires, runs `claude update` in the background to renew the token without user intervention. If a CLI update is installed, shows a notification
- **Adaptive polling** - speeds up during active usage, pauses when the computer is idle or the screen is locked (where lock state is determinable - see `MIGRATION_PLAN.md` for the honest limits of this on a bare window-manager session), aligns to imminent quota resets, and backs off on rate-limit errors
- **13 languages** (English, German, French, Spanish, Portuguese, Italian, Japanese, Korean, Hindi, Indonesian, Chinese Simplified, Chinese Traditional, Ukrainian) - auto-detected from your system locale, with optional manual override via the `language` setting
- **[Customizable](docs/configuration.md)** - optionally override polling intervals, colors, alert thresholds, and more via a JSON settings file

A tray icon is **not** part of this release - it's deferred, since implementing it correctly is fragmented across Linux desktop environments. See `MIGRATION_PLAN.md`'s "Deferred: tray icon" section. All interaction happens through the window's own menu button instead.

---

## Security & Transparency

This tool handles your Claude Code OAuth token, so you should be able to verify it is safe. The codebase is deliberately structured for easy auditing:

- **Single network destination** - communicates exclusively with `api.anthropic.com`, no other hosts
- **Credentials stay local** - the OAuth token is used only in HTTP Authorization headers, never logged, stored elsewhere, or transmitted to third parties
- **Minimal local writes** - the app writes only a single-instance lock file (PID + version, no usage data) and, if you enable it, an autostart `.desktop` entry; see [`PRIVACY.md`](PRIVACY.md)
- **No dynamic code execution** - no `eval()`, `exec()`, `compile()`, or dynamic imports
- **No obfuscation** - no encoded strings, no hidden URLs, no minified logic
- **Modular architecture** - small, focused modules with security-critical code (credentials, API calls) isolated in a single file ([`api.py`](usage_monitor_for_claude/api.py))
- **Minimal runtime dependencies** - [PyGObject](https://pygobject.readthedocs.io/) (GTK3 bindings), [python-xlib](https://github.com/python-xlib/python-xlib) (idle detection), [requests](https://pypi.org/project/requests/) - no embedded browser engine

---

## Requirements

- **Linux with X11** (an X11 session, or Xwayland under Wayland)
- **GTK3** and **PyGObject** (`python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-notify-0.7` on Debian/Ubuntu - typically already installed on most Linux desktops)
- **[Claude Code](https://docs.anthropic.com/en/docs/claude-code)** installed and logged in (CLI, VS Code extension, or JetBrains plugin - any variant works). The app reads the OAuth token that Claude Code stores locally (`~/.claude/.credentials.json`). If you have `CLAUDE_CONFIG_DIR` set, the app uses that directory instead.

> [!TIP]
> If the token expires, the app automatically runs `claude update` to refresh it. If the token is missing entirely, the app shows a notification - log in to Claude Code and the monitor picks it up automatically.

---

## Quick Start

No pre-built binary is published yet - run from source (see [Building from Source](#building-from-source) below), or build your own standalone binary with PyInstaller (`python build.py`).

---

## How to Use

| Action | What happens |
|---|---|
| Launch normally | Opens the window - decorated, resizable, visible in the taskbar/alt-tab |
| Click the menu button (☰) in the window | App menu: show, autostart toggle, test event commands, restart, project link, quit |

### Reading the progress bars

Each bar has up to four visual elements:

1. **Fill** - how much of the limit you have used
2. **Time dividers** - subtle ticks splitting the session bar into equal hour sections and marking local midnights on the weekly bars
3. **Marker tick** - how much *time* has passed in the current period. The fill turns to the warning color when it passes this marker, warning that you may hit the limit before the period resets
4. **Reset text** - when the limit resets, shown as a countdown with clock time

---

## Configuration

All settings work out of the box - no configuration file is needed. To customize behavior, create a file called `usage-monitor-settings.json` with only the keys you want to change:

```json
{
  "poll_interval": 180,
  "bar_fg": "#00cc66",
  "bar_fg_warn": "#ff6600"
}
```

The app searches for this file in two locations (first match wins):

1. **Next to the binary** (or project root when running from source)
2. **`~/.claude/usage-monitor-settings.json`** (or `$CLAUDE_CONFIG_DIR/usage-monitor-settings.json` if set)

The app never creates or modifies this file. See [Configuration](docs/configuration.md) for all available settings (alert thresholds, polling intervals, colors, language, and more).

---

## Building from Source

<details>
<summary>For developers who want to run or build the app themselves</summary>

### Prerequisites

- Python 3.10+
- `python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-notify-0.7` (Debian/Ubuntu package names; install via your distro's package manager - these are not pip-installable)
- pip

### Setup

Many minimal Linux installs only provide `python3`, not a `python` alias - the commands below use `python3` throughout for that reason. `python3-venv` is required for the `venv` module to include `pip` (via `ensurepip`); on Debian/Ubuntu it doesn't ship with the base `python3` package:

```bash
git clone https://github.com/levzkiraly/xclaude-usage.git
cd xclaude-usage
sudo apt install python3-venv python3-gi gir1.2-gtk-3.0 gir1.2-notify-0.7 python3-xlib
python3 -m venv .venv --system-site-packages  # --system-site-packages so the apt-installed PyGObject/GTK3 is visible
source .venv/bin/activate
pip install requests pyinstaller  # PyGObject/python-xlib are already satisfied via --system-site-packages -
                                   # do NOT `pip install -r requirements.txt` here: pip can't see the apt-installed
                                   # PyGObject and would try to rebuild it from source, which fails without
                                   # libgirepository-dev/libcairo2-dev/pkg-config installed
```

### Run

```bash
python3 -m usage_monitor_for_claude
```

### Build a standalone binary

```bash
python3 build.py
```

Produces `dist/xclaude-usage`, a single-file executable - typically around **20 MB**. Copy it onto your `$PATH` (e.g. `cp dist/xclaude-usage ~/.local/bin/`) to run it as a plain `xclaude-usage` command.

> [!NOTE]
> This build deliberately relies on the system's own GTK3 installation rather than bundling a redundant copy of it - the same relationship the original Windows build had with Edge/WebView2 (never bundled, always the OS-provided one). Two things make this safe, both confirmed by reading PyInstaller's own runtime-hook source rather than assumed:
>
> - **Icon/GTK themes**: the spec strips `share/icons/`/`share/themes/` from the bundle. PyInstaller's GTK hooks otherwise sweep in *every* icon/cursor theme installed on the build machine (over 1 GB uncompressed on a typical desktop) - unnecessary, since `pyi_rth_glib.py` only *prepends* the bundled data dir to `XDG_DATA_DIRS`, so icon lookups still fall through to the target machine's real, already-installed theme.
> - **GTK's native library stack**: the spec also excludes GTK/Cairo/Pango/GDK/GLib/GObject/GIO/X11/librsvg/libxml2/ICU/gdk-pixbuf's own `.so` files (~85 MB uncompressed) - loaded via GObject-Introspection's standard `dlopen(SONAME)` mechanism, resolved through the normal dynamic-linker search path rather than a hardcoded bundle path, so the system's copies are used instead. `libgmodule-2.0.so.0` is a deliberate exception (kept bundled) - excluding it broke every GLib-based library with `undefined symbol: g_module_check_init`, since they all call into it directly. The bundled `gdk-pixbuf` loader cache is also dropped, and `__main__.py` explicitly clears `GDK_PIXBUF_MODULE_FILE` at startup - PyInstaller's `pyi_rth_gdkpixbuf.py` sets that variable unconditionally, and it (unlike `XDG_DATA_DIRS`) is a hard override, not a prepend, so a dangling bundled path there would otherwise block icon rendering even though the system's own loaders are perfectly usable.
>
> The `.venv` this is built from also pins `setuptools==75.6.0` - a newer pip-installed `setuptools` drops its own bundled `pkg_resources`, and Debian's system copy de-vendors `jaraco` (expects a separate package that isn't installed), which breaks PyInstaller's own `pkg_resources` runtime hook.

### Run the test suite

```bash
python3 -m unittest discover -s tests
```

GTK widget tests require a live X display; run under `xvfb-run` in a headless environment:

```bash
xvfb-run python3 -m unittest discover -s tests
```

</details>

---

## Contributing

Contributions are welcome - whether it's bug reports, feature ideas, or pull requests. [Open an issue](https://github.com/levzkiraly/xclaude-usage/issues) to report bugs or ask questions.

<details>
<summary>For developers who want to contribute to the project</summary>

The [`.claude/CLAUDE.md`](.claude/CLAUDE.md) file contains project conventions, coding standards, and architectural guidelines. `MIGRATION_PLAN.md` documents the full design rationale behind the X11 port - read it before making architectural changes.

### Adding features

- Security-critical code (credentials, API calls) stays isolated in [`api.py`](usage_monitor_for_claude/api.py)
- All user-facing changes need updates in [`CHANGELOG.md`](CHANGELOG.md), [`README.md`](README.md), and [`docs/configuration.md`](docs/configuration.md) where applicable
- Tests are required - run `python -m unittest discover -s tests` (under `xvfb-run` if headless) before committing

</details>

---

## License

MIT

---

## Disclaimer

This is an independent, community-built project, ported from [Usage Monitor for Claude](https://github.com/jens-duttke/usage-monitor-for-claude) (Windows) by Jens Duttke. It is **not** created, endorsed, or officially supported by [Anthropic](https://www.anthropic.com/). "Claude" and "Anthropic" are trademarks of Anthropic, PBC. Use of these names is solely for descriptive purposes to indicate compatibility.
