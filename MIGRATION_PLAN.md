# Migrate Usage Monitor for Claude to X11 (new repo: Xclaude)

## Context

"Usage Monitor for Claude" (`c:\git\usage-monitor-for-claude`) is a Windows-only Python tray
application that polls the Anthropic OAuth usage API and shows quota bars in a tray icon and a
themed HTML popup. It is built on `pywebview` (WinForms + Edge WebView2 on Windows) and `pystray`,
and reaches into Win32 directly (`ctypes.windll`, `winreg`) for DPI-aware popup positioning,
click-outside/Escape dismissal, pinned-popup dragging, dark/light taskbar theme detection, idle
detection, single-instance enforcement, and autostart.

The user decided (via two clarifying questions asked before this plan was finalized):

- **Scope**: create a **new, separate git repository at `c:\git\Xclaude`**, X11-only. Windows
  support is *not* preserved in the new repo; the existing repo is untouched.
- **Toolkit**: `pywebview`'s GTK3 + WebKit2GTK backend (verified against pywebview's actual
  `webview/platforms/gtk.py` source, see citations below), matching `pystray`'s preferred Linux
  tray backend stack so the whole app shares one native toolkit.

A full inventory of every Windows dependency was produced (manual reads of every module + an
`Explore` agent pass over the whole repo, tests, spec file, and docs). This plan maps each one to
its X11/GTK/freedesktop.org equivalent, citing the specifications and library sources consulted.

## Verified sources consulted

- pywebview GTK backend source (`webview/platforms/gtk.py`, github.com/r0x0r/pywebview, fetched
  directly): GTK3 + WebKit2GTK 4.1/4.0 + libsoup; `window.native` is the real
  `Gtk.ApplicationWindow`; `resize()`/`move()` use logical GTK pixels with **no manual DPI math** -
  GDK/the compositor apply the per-monitor scale factor transparently; `frameless` -> `set_decorated(False)`;
  `on_top` -> `set_keep_above(True)`, already handled by the existing `webview.create_window(...)` kwargs.
- [Gdk.Monitor.get_workarea](https://docs.gtk.org/gdk3/method.Monitor.get_workarea.html) (GTK 3.22+) -
  per-monitor usable area excluding panels, in application pixels.
- [Gtk.Window.begin_move_drag](https://docs.gtk.org/gtk3/method.Window.begin_move_drag.html) -
  delegates window movement to the window manager via the platform's native mechanism
  (`_NET_WM_MOVERESIZE` on X11, per the [EWMH spec](https://specifications.freedesktop.org/wm/latest-single/)).
- [Gtk.Window.set_skip_taskbar_hint](https://docs.gtk.org/gtk3/method.Window.set_skip_taskbar_hint.html) /
  [set_skip_pager_hint](https://docs.gtk.org/gtk3/method.Window.set_skip_pager_hint.html) (GTK 2.2+).
- [StatusNotifierItem specification](https://www.freedesktop.org/wiki/Specifications/StatusNotifierItem/) -
  modern D-Bus based tray-icon protocol (supersedes the legacy XEmbed
  [System Tray Protocol](https://specifications.freedesktop.org/systemtray/latest-single/)).
  `pystray`'s Linux backends already implement the fallback cascade automatically:
  AppIndicator3 (preferred) > GTK > Xorg/Xlib (pystray docs/FAQ) - no app-code changes needed,
  only packaging-level dependency declarations.
- [Desktop Application Autostart Specification](https://specifications.freedesktop.org/autostart-spec/autostart-spec-latest.html) -
  `.desktop` file in `~/.config/autostart/` (per the
  [XDG Base Directory spec](https://specifications.freedesktop.org/basedir-spec/basedir-spec-latest.html)).
- `api.py`'s credential reading (`~/.claude/.credentials.json` via `pathlib.Path.home()`) was
  confirmed **already platform-neutral** - no registry, no DPAPI, no Secret Service API involved.
  Zero changes needed here; the Secret Service API was researched but is not applicable since the
  app never stores its own secrets, only reads a file Claude Code's CLI already manages.

## New repo bootstrap

- `git init` a fresh repository at `c:\git\Xclaude` (fresh history, not a clone - this is a
  one-way fork dropping Windows support entirely, so carrying over Windows-only commit history
  provides no value).
- Copy the source tree from `usage-monitor-for-claude`, **excluding**: `.git/`, `dist/`, `build/`,
  `UsageMonitorForClaude.exe`, `usage_monitor_for_claude.ico`, `version_info.py` (all Windows-only
  build artifacts with no X11 equivalent).
- Keep the Python package name `usage_monitor_for_claude` (only the repo directory is named
  `Xclaude`) - minimizes import-path churn; rename only if the user asks for it later.

## Per-module port plan

Each item replaces the Windows implementation in place (same filename, new body) unless noted.

**`idle.py`** - `GetLastInputInfo`/`OpenInputDesktop` have no single portable X11 equivalent:
- Idle time: the **XScreenSaver X extension** (`XScreenSaverQueryInfo`, from `libXss`) reports
  idle milliseconds directly, functionally matching `GetLastInputInfo`. Access via `python-xlib`'s
  `Xlib.ext.xscreensaver` if it exposes this cleanly, otherwise a small ctypes binding to
  `libXss.so.1` - **verify the exact python-xlib API during implementation**, do not guess the
  call signature.
- Lock detection: X11 has no core-protocol "is the screen locked" call. The de facto standard is
  the `org.freedesktop.ScreenSaver.GetActive` D-Bus method, implemented by GNOME/KDE/XFCE's
  screensaver services (not an X11-core mechanism, but the closest cross-DE analogue) - flag as a
  research spike, since behavior is DE-dependent and needs empirical confirmation on a real session.

**`single_instance.py`** - Win32 mutex + shared memory -> POSIX lock file:
- Exclusive lock via `fcntl.flock()` on a file under `$XDG_RUNTIME_DIR` (falls back to
  `~/.local/state/usage-monitor-for-claude/`) per the XDG Base Directory spec.
- Store holder PID + version as the lock file's content (replaces the named shared-memory mapping).
- "Replace running instance?" dialog -> a GTK `Gtk.MessageDialog` (replaces `MessageBoxW`).
- Terminate old instance: `os.kill(pid, signal.SIGTERM)`, then poll `/proc/<pid>` or catch
  `ProcessLookupError` to confirm exit (replaces `OpenProcess`+`TerminateProcess`+`WaitForSingleObject`).

**`autostart.py`** - `winreg` Run key -> `.desktop` file at
`~/.config/autostart/usage-monitor-for-claude.desktop` (`Type=Application`, `Exec=<path>`,
`X-GNOME-Autostart-enabled=true`) per the Autostart spec. `sync_autostart_path` becomes: re-read
the `Exec=` line, rewrite it if the binary path moved (same logic, key-file line instead of a
registry value).

**`tray_icon.py`**:
- Theme detection has **no single cross-DE registry equivalent** on Linux. Recommend
  `Gtk.Settings.get_default().get_property('gtk-application-prefer-dark-theme')` - GTK's own
  dark-mode notion, which every native GTK app already relies on. Live updates via the
  `notify::gtk-application-prefer-dark-theme` GObject signal (replaces `RegNotifyChangeKeyValue`).
- Font loading (`arialbd.ttf`/WINDIR) -> try common Linux font paths (DejaVu Sans Bold,
  Liberation Sans Bold, Noto Sans Bold), same `ImageFont.load_default()` final fallback as today.

**`verbose.py`** - full rewrite of diagnostics, no 1:1 port:
- OS info: `platform.freedesktop_os_release()` (stdlib, Python 3.10+, reads `/etc/os-release`)
  instead of `sys.getwindowsversion()`.
- "Admin" -> `os.geteuid() == 0`, with a note that the semantics differ from Windows UAC.
- DPI/display -> `Gdk.Monitor.get_scale_factor()` / workarea instead of `GetDpiForSystem`/`GetSystemMetrics`.
- "Runtimes" section -> GTK version (`Gtk.get_major_version()` etc.) and WebKitGTK version instead
  of WebView2/.NET Framework registry probing.
- `setup_console()` (`AttachConsole`/`AllocConsole`/`CONOUT$`) becomes a no-op: a Linux terminal-run
  binary already has stdout/stderr; document this instead of porting it.

**`settings.py`**:
- `MessageBoxW` for invalid-JSON errors -> `Gtk.MessageDialog`, dispatched onto the GTK main loop
  via `GLib.idle_add` (needs verifying against pywebview's GTK thread model during implementation).
- `_detect_system_time_format`'s `GetLocaleInfoEx` -> `locale.nl_langinfo(locale.T_FMT)` (POSIX-only
  stdlib call - this becomes the real implementation, checking the returned format string for
  `%p`/`%I` vs `%H`). `_detect_currency_symbol` already uses the portable `locale` module - unchanged.

**`popup.py`** (largest module - X11/GTK's model is genuinely simpler here, not just a port):
- `webview.create_window(...)` call unchanged; pass `gui='gtk'` explicitly for determinism.
- Taskbar/pager hiding: `self._window.native.set_skip_taskbar_hint(True)` /
  `.set_skip_pager_hint(True)` in `_on_loaded` (replaces the `WS_EX_TOOLWINDOW`/`GetWindowLongW`/
  `SetWindowLongW` block). `.native` is confirmed to be the real `Gtk.ApplicationWindow`.
- Hide-during-layout trick: `self._window.native.set_opacity(0.0)` / `.set_opacity(1.0)` (replaces
  `SetLayeredWindowAttributes`).
- Dismiss-on-click-outside/Escape/focus-loss: replace the entire Win32 hook thread
  (`WH_MOUSE_LL`/`WH_KEYBOARD_LL`/`SetWinEventHook`) with GTK signals on `self._window.native`:
  `focus-out-event`, `key-press-event` (checking `Gdk.KEY_Escape`), and a pointer+keyboard grab via
  `Gdk.Seat.grab()` so outside clicks are delivered to the window. The original 200ms
  foreground-bounce delay was a WebView2-specific quirk - verify empirically whether WebKitGTK
  needs an equivalent workaround before porting it.
- Pinned-popup drag: replace `_begin_drag`/`_drag`/`_end_drag`'s manual cursor tracking and
  DPI-boundary correction with a single `self._window.native.begin_move_drag(button, root_x, root_y, timestamp)`
  call - the window manager performs the entire drag (including monitor/DPI transitions) via
  `_NET_WM_MOVERESIZE`. This requires the real GDK button-press event (button/coords/timestamp),
  so the drag trigger likely needs a GTK-side click handler on the drag region rather than routing
  through the existing JS `pointerdown` -> `_PopupApi.begin_drag()` bridge the same way - work out
  the exact wiring against `popup.js`'s drag-handle markup during implementation.
- Tray-relative positioning (`_tray_position`): there is **no `Shell_TrayWnd` equivalent** on X11 -
  no queryable "the tray" window, since StatusNotifierItem icons live inside whatever panel process
  implements StatusNotifierHost. Recommended replacement (also the conventional Linux UX): position
  the popup at the **pointer location at click time**, clamped to
  `Gdk.Display.get_monitor_at_point(x, y).get_workarea()` so it never overlaps a panel.
- All DPI math (`_BASELINE_DPI`, every `GetDpiForWindow`/`GetDpiForSystem` call) is deleted outright,
  not ported - GTK's `resize()`/`move()` already operate in logical units per the verified source.

**`command.py` / `claude_cli.py` / `__main__.py`**:
- Remove every `creationflags=subprocess.CREATE_NO_WINDOW` (undefined on Linux, no
  console-flash concept to suppress).
- `claude_cli._discover_cli_path`: drop the `.cmd`/`.ps1`/`%APPDATA%\npm` branch; keep
  `shutil.which('claude')`, add a Linux fallback such as `~/.local/bin/claude` /
  npm's global-bin convention on Linux instead of `%APPDATA%\npm`.
- `__main__.py`: delete `SetProcessDpiAwarenessContext` outright (no Windows DPI-awareness concept
  to precede); keep the self-restart `subprocess.Popen` logic minus the Windows-only kwarg.

**`app.py`**: `ctypes.windll.user32.MessageBoxW` crash-log fallback -> log-file-only (a GTK dialog
needs a live main loop, which may itself be what crashed - keep this last-resort path minimal
rather than porting a dialog 1:1).

## Packaging

- New Linux-targeted `usage_monitor_for_claude.spec`: drop `icon=`/`version=` (no `.ico`/VERSIONINFO
  concept on ELF binaries), drop Windows `hiddenimports` (`pystray._win32`,
  `webview.platforms.edgechromium`, `clr_loader`, `pythonnet`), add `webview.platforms.gtk`, `gi`
  (PyGObject), and whichever `pystray` Linux submodule(s) the installed backend resolves to -
  **verify exact submodule names against pystray's source rather than guessing**. PyInstaller +
  `gi`/`PyGObject` typelib bundling has known packaging quirks - flag as a build spike.
- `build.py`: adapt the hardcoded `.exe` output-path check to the Linux binary name (no extension).
- New: an application `.desktop` file (for launcher visibility, distinct from the autostart one)
  plus a `.png`/`.svg` icon per the XDG Icon Theme spec - the Windows repo has no equivalent today.
- `requirements.txt`: `pystray`, `pywebview` (pin an exact version given the reliance on
  `.native`'s internal structure), `Pillow`, `requests`. Document in the README that `PyGObject`
  and WebKit2GTK are OS-package prerequisites (`python3-gi`, `gir1.2-gtk-3.0`,
  `gir1.2-webkit2-4.1`, `gir1.2-ayatanaappindicator3-0.1` on Debian/Ubuntu, with Fedora
  equivalents) - none of these are pip-installable, matching how WebView2 isn't pip-installable
  on the Windows side either.

## Tests

Every test file that patches `ctypes.windll.*` or the `winreg` module (`test_autostart.py`,
`test_settings.py`, `test_verbose.py`, `test_popup.py`, `test_tray_icon.py`, `test_idle.py`,
`test_single_instance.py`) needs a full rewrite of its mocked surface against the new GTK/Xlib/
D-Bus/filesystem calls - preserve each test's *intent* (what behavior is verified), not its
mock target. Tests with no Windows-API mocking today (`test_app.py`, `test_api.py`,
`test_cache.py`, `test_formatting.py`, `test_i18n.py`) carry over largely unchanged;
`test_claude_cli.py`/`test_command.py` need their Windows-only assertions
(`CREATE_NO_WINDOW`, `.cmd`/`.exe` resolution) replaced with the Linux equivalents above.

## Documentation

- `README.md`: Linux install prerequisites (system packages), autostart instructions (XDG file,
  not registry), no single-exe-only distribution story unless PyInstaller's Linux onefile mode is used.
- `CHANGELOG.md`: start fresh (e.g. "Initial X11 release, ported from usage-monitor-for-claude
  vX.Y.Z") rather than replaying Windows-only history.
- `.claude/CLAUDE.md`: full rewrite mirroring the current structure/sections, replacing every
  Windows-only rule (DPI/WinForms popup notes, "Windows APIs can be used unconditionally") with
  the new GTK3/WebKit2GTK/X11 constraints established above.
- `docs/automatic-update-check.md`, `docs/event-commands.md`: replace the Windows PowerShell
  examples with Linux shell equivalents (`notify-send`, `paplay`/`aplay`, POSIX `$VAR` syntax).

## Verification

- Implementation and testing require an actual X11 session (a real Linux DE, or WSL2 with WSLg,
  or a VM/container running an X server) - **not verifiable from this Windows/PowerShell
  environment**; call this out explicitly as an execution prerequisite for whoever implements this.
- `python -m unittest discover -s tests` inside the new repo once the suite is rewritten.
- Manual pass on a real X11 desktop: tray icon appears and responds to clicks; popup positions
  itself sensibly near the click point and stays within the monitor's workarea; pinned-popup drag
  via `begin_move_drag` works correctly across a multi-monitor setup if available; dark/light icon
  switches when the DE's GTK theme preference toggles; the autostart entry is honored after a real
  login; the single-instance replace-prompt dialog appears when launched twice.
