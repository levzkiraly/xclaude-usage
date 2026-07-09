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
  `webview/platforms/gtk.py` source, see citations below) - pywebview's primary, most maintained
  Linux backend. (Originally also justified as matching `pystray`'s preferred tray backend stack;
  that rationale no longer applies now that tray support is deferred - see below - but
  GTK3+WebKit2GTK remains the right choice on its own merits.)
- **Redesign (this update)**: the app's primary appearance changes from a taskbar-hidden tray
  flyout to an ordinary decorated top-level window (taskbar/alt-tab visible, WM-native title bar
  for move/resize). Tray-icon support (`pystray`, StatusNotifierItem/AppIndicator3) is **deferred
  out of scope** for this pass - implementing it correctly is fragmented across window
  managers/desktop environments (GNOME needs an extension for any tray at all; KDE/XFCE/others
  differ), and that fragmentation shouldn't block shipping a usable windowed app. See **Deferred:
  tray icon** near the end of this document.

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
  **Deferred** - a decorated top-level window gets WM-native title-bar dragging for free; this
  citation only matters again if a future frameless/tray-flyout mode is added, see **Deferred:
  tray icon**.
- [Gtk.Window.set_skip_taskbar_hint](https://docs.gtk.org/gtk3/method.Window.set_skip_taskbar_hint.html) /
  [set_skip_pager_hint](https://docs.gtk.org/gtk3/method.Window.set_skip_pager_hint.html) (GTK 2.2+).
  **Deferred** - the redesigned main window must NOT skip the taskbar/pager; these hints are the
  opposite of what's wanted now. Kept here only for the deferred tray-flyout mode.
- [StatusNotifierItem specification](https://www.freedesktop.org/wiki/Specifications/StatusNotifierItem/) -
  modern D-Bus based tray-icon protocol (supersedes the legacy XEmbed
  [System Tray Protocol](https://specifications.freedesktop.org/systemtray/latest-single/)).
  `pystray`'s Linux backends already implement the fallback cascade automatically:
  AppIndicator3 (preferred) > GTK > Xorg/Xlib (pystray docs/FAQ) - no app-code changes needed,
  only packaging-level dependency declarations. **Deferred**, see **Deferred: tray icon**.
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

**`tray_icon.py`** - **deferred entirely, out of scope for this pass** (see **Deferred: tray icon**
below). The module, its `pystray` dependency, and its tests are not ported now; the app is fully
usable without it.

**`verbose.py`** - full rewrite of diagnostics, no 1:1 port:
- OS info: `platform.freedesktop_os_release()` (stdlib, Python 3.10+, reads `/etc/os-release`)
  instead of `sys.getwindowsversion()`.
- "Admin" -> `os.geteuid() == 0`, with a note that the semantics differ from Windows UAC.
- DPI/display -> `Gdk.Monitor.get_scale_factor()` / workarea instead of `GetDpiForSystem`/`GetSystemMetrics`.
- "Runtimes" section -> GTK version (`Gtk.get_major_version()` etc.) and WebKitGTK version instead
  of WebView2/.NET Framework registry probing.
- `setup_console()` (`AttachConsole`/`AllocConsole`/`CONOUT$`) becomes a no-op: a Linux terminal-run
  binary already has stdout/stderr; document this instead of porting it.
- The package-version report loop (currently
  `for pkg in ('pywebview', 'pythonnet', 'clr-loader', 'pystray', 'Pillow', 'requests')` in
  `verbose.py`) drops `pythonnet`/`clr-loader` (Windows-only, already covered elsewhere in this
  plan) and drops `pystray`/`Pillow` too - confirmed via a source grep that `Pillow` (`PIL.ImageFont`/
  `ImageDraw`) is used **only** by `tray_icon.py` to draw the tray icon bitmap, so with that module
  deferred, `Pillow` becomes an unused dependency for this pass (`verbose.py` itself only reports
  its version as a string, it doesn't import it). Re-add both when tray work resumes.

**`settings.py`**:
- `MessageBoxW` for invalid-JSON errors -> `Gtk.MessageDialog`, dispatched onto the GTK main loop
  via `GLib.idle_add` (needs verifying against pywebview's GTK thread model during implementation).
- `_detect_system_time_format`'s `GetLocaleInfoEx` -> `locale.nl_langinfo(locale.T_FMT)` (POSIX-only
  stdlib call - this becomes the real implementation, checking the returned format string for
  `%p`/`%I` vs `%H`). `_detect_currency_symbol` already uses the portable `locale` module - unchanged.

**`popup.py` -> `main_window.py`** (largest module; explicit filename exception to the "same
filename" rule above, since the module's role changes from transient popup to the app's primary
window - X11/GTK's model is genuinely simpler here, not just a port):
- `webview.create_window(...)` call mostly unchanged; pass `gui='gtk'` explicitly for determinism.
  The window is created **decorated** (no `frameless=True`) and normal (no `on_top`) - it should
  look and behave like any other GTK application window.
- Taskbar/pager hiding is **removed outright**, not ported: no `set_skip_taskbar_hint`/
  `set_skip_pager_hint` calls (replaces the `WS_EX_TOOLWINDOW`/`GetWindowLongW`/`SetWindowLongW`
  block). The window must appear in the taskbar/pager/alt-tab by design - that's the point of the
  redesign.
- Hide-during-layout trick: `self._window.native.set_opacity(0.0)` / `.set_opacity(1.0)` (replaces
  `SetLayeredWindowAttributes`) - kept as-is, since it's about masking the initial-content-load
  flash and is unaffected by the windowed-vs-popup distinction.
- Dismiss-on-click-outside/Escape/focus-loss is **removed outright**, not ported: a normal window
  doesn't auto-hide when it loses focus, so the entire Win32 hook thread
  (`WH_MOUSE_LL`/`WH_KEYBOARD_LL`/`SetWinEventHook`) and its GTK equivalent (`focus-out-event`,
  `Gdk.Seat.grab()`) are dropped. Closing/hiding becomes the normal WM close-button/minimize path.
  **Open question, flag for the user**: the source app has a "pinned" vs "unpinned" (auto-dismiss)
  popup state. With no auto-dismiss at all, that whole state machine may collapse to "always
  effectively pinned" - confirm whether the pinned/unpinned toggle should be removed as a user
  feature, or repurposed for something else, before porting `_on_loaded`'s related logic.
- Pinned-popup drag is **removed outright**, not ported: `_begin_drag`/`_drag`/`_end_drag`'s manual
  cursor tracking, DPI-boundary correction, and the JS `pointerdown` -> `_PopupApi.begin_drag()`
  bridge all go away. A decorated window's WM-native title bar already provides move (and resize),
  so no `begin_move_drag` wiring is needed either.
- Tray-relative positioning (`_tray_position`) is **removed outright**, not ported: there is no
  click-to-open event to position relative to anymore. Replace with standard window placement -
  let GTK/the WM choose the initial position on first launch, then persist the window's size and
  position across launches (via the existing `settings.py` store) and restore it on next launch.
  On restore, verify the saved position still lands on a live monitor via
  `Gdk.Display.get_monitor_at_point()`/`get_n_monitors()` (handles a laptop undocked or a monitor
  removed since last run) and fall back to the WM/GTK default position otherwise - this replaces
  the old "clamp to workarea at click time" logic with an equivalent safety check at restore time.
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
  `webview.platforms.edgechromium`, `clr_loader`, `pythonnet`), add `webview.platforms.gtk` and `gi`
  (PyGObject). The `pystray` Linux submodule hidden-import (previously planned as
  `AppIndicator3`/`GTK`/`Xlib`, whichever the installed backend resolves to) is **deferred** along
  with `tray_icon.py` itself - see **Deferred: tray icon**. PyInstaller + `gi`/`PyGObject` typelib
  bundling still has known packaging quirks even without tray - flag as a build spike.
- `build.py`: adapt the hardcoded `.exe` output-path check to the Linux binary name (no extension).
- New: an application `.desktop` file (for launcher visibility, distinct from the autostart one)
  plus a `.png`/`.svg` icon per the XDG Icon Theme spec - the Windows repo has no equivalent today.
- `requirements.txt`: `pywebview` (pin an exact version given the reliance on `.native`'s internal
  structure) and `requests`. `pystray` and `Pillow` are dropped for this pass (both deferred along
  with tray support - see **Deferred: tray icon** and the `verbose.py` note above). Document in the
  README that `PyGObject` and WebKit2GTK are OS-package prerequisites (`python3-gi`,
  `gir1.2-gtk-3.0`, `gir1.2-webkit2-4.1` on Debian/Ubuntu, with Fedora equivalents) - none of these
  are pip-installable, matching how WebView2 isn't pip-installable on the Windows side either.
  (`gir1.2-ayatanaappindicator3-0.1` drops out with tray; re-add when tray work resumes.)

## Tests

Every test file that patches `ctypes.windll.*` or the `winreg` module (`test_autostart.py`,
`test_settings.py`, `test_verbose.py`, `test_popup.py` -> `test_main_window.py`, `test_idle.py`,
`test_single_instance.py`) needs a full rewrite of its mocked surface against the new GTK/Xlib/
D-Bus/filesystem calls - preserve each test's *intent* (what behavior is verified), not its
mock target. `test_main_window.py`'s mock surface is smaller than the old `test_popup.py`'s: drop
coverage for click-outside/Escape/focus-loss dismissal, pinned-drag (`begin_move_drag`), and
pointer-relative positioning (all removed, not ported - see the `popup.py -> main_window.py`
section above); add coverage for the new restore-position-if-monitor-still-live check instead.
`test_tray_icon.py` is **deferred along with `tray_icon.py`** - left as-is/untouched for this
pass, not rewritten, since the source module isn't being ported yet. Tests with no Windows-API
mocking today (`test_app.py`, `test_api.py`, `test_cache.py`, `test_formatting.py`, `test_i18n.py`)
carry over largely unchanged; `test_claude_cli.py`/`test_command.py` need their Windows-only
assertions (`CREATE_NO_WINDOW`, `.cmd`/`.exe` resolution) replaced with the Linux equivalents above.

## Documentation

- `README.md`: Linux install prerequisites (system packages), autostart instructions (XDG file,
  not registry), no single-exe-only distribution story unless PyInstaller's Linux onefile mode is
  used. Describe the app as a normal windowed application (launched from a `.desktop` entry or the
  binary directly); drop any "lives in the tray"/minimize-to-tray language for this pass - note
  tray support as a possible future addition instead of documenting it as present.
- `CHANGELOG.md`: start fresh (e.g. "Initial X11 release, ported from usage-monitor-for-claude
  vX.Y.Z") rather than replaying Windows-only history.
- `.claude/CLAUDE.md`: full rewrite mirroring the current structure/sections, replacing every
  Windows-only rule (DPI/WinForms popup notes, "Windows APIs can be used unconditionally") with
  the new GTK3/WebKit2GTK/X11 constraints established above, and documenting the windowed-first
  architecture (decorated main window, no tray) as the current design - not merely a porting
  detail, so future sessions don't reintroduce tray-flyout assumptions by default.
- `docs/automatic-update-check.md`, `docs/event-commands.md`: replace the Windows PowerShell
  examples with Linux shell equivalents (`notify-send`, `paplay`/`aplay`, POSIX `$VAR` syntax).

## Verification

- Implementation and testing require an actual X11 session (a real Linux DE, or WSL2 with WSLg,
  or a VM/container running an X server) - **not verifiable from this Windows/PowerShell
  environment**; call this out explicitly as an execution prerequisite for whoever implements this.
- `python -m unittest discover -s tests` inside the new repo once the suite is rewritten.
- Manual pass on a real X11 desktop: the main window is decorated and appears in the
  taskbar/pager/alt-tab like any other application; it moves/resizes via the WM's own title bar
  with no custom drag code; window size/position persists across a relaunch, and falls back
  sensibly if the saved position no longer lands on a live monitor (e.g. after undocking a
  laptop); the autostart entry is honored after a real login; the single-instance replace-prompt
  dialog appears when launched twice.
- Tray-icon manual verification (appears/responds to clicks, dark/light icon switching,
  pinned-popup drag via `begin_move_drag`) is **out of scope for this pass** - see
  **Deferred: tray icon**.

## Deferred: tray icon

The redesign decision (this update) makes the app's primary appearance an ordinary windowed
application; tray-icon support is deferred out of scope rather than solved now, because
implementing it correctly is fragmented across window managers/desktop environments - GNOME
requires a third-party extension for any tray icon at all, KDE/XFCE/others differ in their
StatusNotifierHost implementations - and that fragmentation would otherwise gate a usable v1
behind DE-specific branches. This section consolidates everything pulled out of the sections
above so a future pass can pick it back up without re-deriving it:

- **Source module**: `tray_icon.py` is not ported. Its Windows implementation (theme-aware icon
  bitmap drawn with `Pillow`, registry-based theme detection) stays in
  `usage-monitor-for-claude` untouched; the X11 port would use
  `Gtk.Settings.get_default().get_property('gtk-application-prefer-dark-theme')` (live updates via
  the `notify::gtk-application-prefer-dark-theme` GObject signal) for theme detection, and try
  common Linux font paths (DejaVu Sans Bold, Liberation Sans Bold, Noto Sans Bold) for the icon
  label font, falling back to `ImageFont.load_default()` as today.
- **Dependencies**: re-add `pystray` and `Pillow` to `requirements.txt`; re-add the `pystray`
  Linux submodule hidden-import to `usage_monitor_for_claude.spec` (verify the exact submodule
  name against pystray's source, matching whichever backend - AppIndicator3/GTK/Xlib - the
  installed system resolves to, rather than guessing); re-add `gir1.2-ayatanaappindicator3-0.1`
  (or the Fedora equivalent) to the README's OS-package prerequisites list.
- **Protocol**: [StatusNotifierItem specification](https://www.freedesktop.org/wiki/Specifications/StatusNotifierItem/)
  - `pystray`'s Linux backends already implement the AppIndicator3 > GTK > Xorg/Xlib fallback
  cascade automatically (pystray docs/FAQ), so no app-code changes are expected beyond the
  packaging-level dependency declarations above.
- **Window-side hooks that only make sense with a tray/flyout present** (all removed outright from
  `main_window.py` in this pass, not merely postponed - revisit only if a future design reinstates
  a tray-triggered flyout rather than the current always-visible window):
  - `set_skip_taskbar_hint(True)` / `set_skip_pager_hint(True)`.
  - Click-outside/Escape/focus-loss auto-dismiss via `focus-out-event`, `key-press-event`
    (`Gdk.KEY_Escape`), and `Gdk.Seat.grab()`.
  - Pinned-popup drag via `begin_move_drag(button, root_x, root_y, timestamp)`, and the JS
    `pointerdown` -> `_PopupApi.begin_drag()` bridge that triggered it.
  - Pointer-relative positioning (`_tray_position`): position at the pointer location at click
    time, clamped to `Gdk.Display.get_monitor_at_point(x, y).get_workarea()`.
- **Tests**: `test_tray_icon.py` is left untouched for this pass (not rewritten against the new
  GTK/D-Bus mocks) since the source module isn't ported yet.
- **Open design question carried over from the `main_window.py` section**: confirm with the user
  whether the pinned/unpinned popup-state toggle should be removed as a feature now that there's
  no auto-dismiss to pin against, repurposed, or reintroduced specifically for a future
  tray-triggered flyout mode.
