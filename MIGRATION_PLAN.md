# Migrate Usage Monitor for Claude to X11 (new repo: Xclaude)

## Context

"Usage Monitor for Claude" (`~/git/usage-monitor-for-claude`) is a Windows-only Python tray
application that polls the Anthropic OAuth usage API and shows quota bars in a tray icon and a
themed HTML popup. It is built on `pywebview` (WinForms + Edge WebView2 on Windows) and `pystray`,
and reaches into Win32 directly (`ctypes.windll`, `winreg`) for DPI-aware popup positioning,
click-outside/Escape dismissal, pinned-popup dragging, dark/light taskbar theme detection, idle
detection, single-instance enforcement, and autostart.

The user decided (via two clarifying questions asked before the first draft of this plan):

- **Scope**: create a **new, separate git repository** (this one, `xclaude-usage`), X11-only.
  Windows support is *not* preserved; the existing repo is untouched.
- **Redesign**: the app's primary appearance changes from a taskbar-hidden tray flyout to an
  ordinary top-level window. Tray-icon support is **deferred out of scope** for this pass -
  implementing it correctly is fragmented across window managers/desktop environments (GNOME
  needs an extension for any tray at all; KDE/XFCE/others differ) - and that fragmentation
  shouldn't block shipping a usable windowed app.

**Toolkit (revised - see architect reviews below): native GTK3 via PyGObject, not `pywebview`.**
The first draft of this plan proposed keeping `pywebview` with its GTK3+WebKit2GTK backend
(embedding an HTML/CSS/JS popup, unchanged from the Windows app's UI implementation). Three
independent architect reviews (summarized in **Architect reviews** below) concluded this was not
the right call once Windows support is dropped: the popup's entire content is a handful of labels,
2-4 progress bars, and one link - content that maps directly onto stock GTK3 widgets, with no
need to carry forward a full WebKit rendering engine, a JS↔Python bridge, or HTML/CSS assets. The
plan now targets **`Gtk.Application` (PyGObject) with native widgets** throughout, and additionally
supports **two window modes** - standalone (decorated, taskbar-visible) and swallow (undecorated,
compact, embeddable in a panel) - because the user's actual desktop is FVWM3, whose `FvwmButtons`
module can `Swallow` (embed) an app's window into a panel cell, and the app should support that
directly rather than only ever appearing as an independent top-level window.

A full inventory of every Windows dependency was produced (manual reads of every module + an
`Explore` agent pass over the whole repo, tests, spec file, and docs). This plan maps each one to
its X11/GTK/freedesktop.org equivalent, citing the specifications and library sources consulted.

## Architect reviews

Three independent architect passes shaped this plan beyond the initial inventory/mapping work.
Their conclusions are folded into the sections below; this is a pointer for anyone wondering why a
section reads differently from a straight Windows→Linux port.

1. **Toolkit review**: is `pywebview`+WebKit2GTK (an embedded browser rendering HTML/CSS/JS) the
   way a Linux-native developer would build this class of app, or would they reach for native
   GTK3 widgets directly? Verdict: native GTK3. Also surfaced a gap the first draft missed
   entirely - `pystray.Icon.run()` is currently the *whole app's main loop and its only menu/action
   surface* (every menu item and every `icon.notify()` call goes through it), and deferring
   `pystray` without replacing that role would leave the new app with no entry point at all.
   Recommended `Gtk.Application`+`GLib.timeout_add` (collapsing the current two-event-loop
   `pywebview`+`pystray` design into one), `Gio.SimpleAction`s for the menu, `gi.repository.Notify`
   for notifications, `AyatanaAppIndicator3` as the future home for tray (in place of `pystray`).
2. **FVWM Swallow review**: checked the above against the user's real, live FVWM3 config (which
   already `Swallow`s `stalonetray`, `FvwmPager`, and `xclock` instances into a `FvwmButtons`
   panel). Verdict: `Gtk.ApplicationWindow` is an ordinary reparentable X11 top-level window, so
   there's no toolkit-level blocker to being swallowed - but genuine swallow-support requires
   additive design: a stable, deliberately-set window class/title, a second (compact/undecorated)
   display mode, an app-controlled sizing flag (not GTK's deprecated geometry-string parsing), and
   a reconciliation between FvwmButtons' own launch/respawn model and the app's single-instance
   logic.
3. **Source-grounding review**: resolved every item the first two passes had flagged as
   unconfirmed, by reading the actual X.Org protocol specs, `python-xlib` source, FVWM3's own C
   source, GTK3's documented command-line options, and ICCCM/EWMH text directly - see **Verified
   sources consulted** below for the specific citations. Also made the final call on the one
   genuine design fork the FVWM review left open (GApplication's built-in D-Bus single-instance
   negotiation vs. the app's own file-lock-based prompt).

## Verified sources consulted

- pywebview GTK backend source (`webview/platforms/gtk.py`, github.com/r0x0r/pywebview) -
  consulted during the toolkit review as part of establishing what `pywebview` would have cost to
  keep (a real `Gtk.ApplicationWindow` under `window.native`, `resize()`/`move()` in logical GTK
  pixels); superseded by the decision to drop `pywebview` entirely (see **Toolkit** above).
- [Gdk.Monitor.get_workarea](https://docs.gtk.org/gdk3/method.Monitor.get_workarea.html) (GTK
  3.22+) - per-monitor usable area excluding panels, for standalone-mode position restore.
- [Gtk.Window.set_decorated](https://docs.gtk.org/gtk3/method.Window.set_decorated.html) - must be
  called before the window's first `show()` to take effect; used for swallow mode.
- [Gtk.Window.set_wmclass](https://docs.gtk.org/gtk3/method.Window.set_wmclass.html) - confirmed
  **deprecated since GTK 3.22**, GTK's own docs say "please do not use it in newly written code."
  `GLib.set_prgname()` + `Gdk.set_program_class()`, called once at startup before any window is
  realized, is the current mechanism for a stable WM_CLASS.
- [Gtk.Window.parse_geometry](https://docs.gtk.org/gtk3/method.Window.parse_geometry.html) -
  deprecated since GTK 3.20, and documented as intended for a window that already has its "final"
  size - not suitable for pre-sizing a soon-to-be-embedded window.
- [GTK3 "Running GTK Applications"](https://docs.gtk.org/gtk3/running.html) - the complete,
  authoritative list of command-line options GTK3 auto-parses (`--gtk-module`,
  `--g-fatal-warnings`, `--gtk-debug`/`--gtk-no-debug`, `--class`, `--name`, `--gdk-debug`/
  `--gdk-no-debug`). **`-geometry`/`--geometry` is not among them** - confirms a custom
  `--swallow-size=WxH` flag is required; there is no GTK3 built-in to lean on.
- [Gio.Application](https://docs.gtk.org/gio/class.Application.html) /
  [Gio.ApplicationFlags](https://docs.gtk.org/gio/flags.ApplicationFlags.html) - confirms
  `NON_UNIQUE` disables GApplication's own D-Bus single-instance negotiation while an
  `application_id` can still be kept for other purposes (see **Single-instance** below); without
  `NON_UNIQUE`, a second launch's `g_application_run()` "promptly returns" without ever
  constructing a window, which would silently break both the existing replace-prompt UX and
  Swallow's expectation that the launched process produces a window.
- [GNOME Client-Side Decorations wiki](https://wiki.gnome.org/Projects/ClientSideDecorations) -
  confirms `set_decorated(False)` alone does not remove CSD; swallow mode must also avoid
  `Gtk.HeaderBar`/`set_titlebar()`.
- `Fvwm3Buttons(1)` man page (installed locally, matches
  [the canonical FvwmButtons manual](https://www.fvwm.org/Man/FvwmButtons/)) - `Swallow`'s
  hangon-matching (name/class/resource/title), `NoClose`/`Close` (default `Close` un-swallows and
  **kills** the process on a clean FVWM restart), `NoHints`/`Hints` (default respects the client's
  own `WM_NORMAL_HINTS`; `NoHints` forces the button's own size), `Size width height`, `UseOld`/
  `Respawn`/`SwallowNew`.
- `FvwmButtons.c` source (`github.com/fvwmorg/fvwm3`, `modules/FvwmButtons/`) - read directly to
  settle plain `Swallow`'s re-trigger behavior (see **FVWM Swallow integration** below): it only
  ever captures the *first* matching window while in the initial listening state
  (`buttonSwallowCount(b) == 1`); a later matching window while already swallowed is explicitly
  ignored (`"This window has already been swallowed by someone else!"`); after the swallowed
  process dies, plain `Swallow` (no `Respawn`/`SwallowNew`) does **not** re-arm - the button
  reverts permanently until the FVWM config is reloaded.
- [X.Org `scrnsaverproto` spec](http://www.x.org/archive/X11R7.7/doc/scrnsaverproto/saver.html) -
  `ScreenSaverQueryInfo`'s `idle` field is a `CARD32`, "the number of milliseconds since the last
  input was received from the user on any of the input devices" - confirms the XScreenSaver
  extension is the right mechanism and its exact semantics.
- `python-xlib` source (`Xlib/ext/screensaver.py`, `Xlib/display.py`,
  github.com/python-xlib/python-xlib) - confirms the actual module name is `screensaver.py` (not
  `xscreensaver.py`, corrected from the first draft's speculation) and that it binds a
  `screensaver_query_info()` method directly onto `Drawable`/`Window` objects automatically -
  `root.screensaver_query_info().idle` needs no manual extension setup.
- KDE's `org.freedesktop.ScreenSaver` D-Bus interface XML
  (`github.com/KDE/kscreenlocker/blob/master/dbus/org.freedesktop.ScreenSaver.xml`) - confirms
  `GetActive` is real and native on KDE.
- GNOME's `gnome-settings-daemon` screensaver-proxy source
  (`plugins/screensaver-proxy/gsd-screensaver-proxy-manager.c`) - confirms modern GNOME registers
  the `org.freedesktop.ScreenSaver` bus name but only implements `Inhibit`/`UnInhibit`/`Throttle`/
  `UnThrottle`; calling `GetActive` on it returns an explicit `org.freedesktop.DBus.Error.NotSupported`,
  which must be handled as "unknown," not "not locked." GNOME's actual working lock-state interface
  is `org.gnome.ScreenSaver`.
- XFCE's `xfce4-screensaver` source (`gs-listener-dbus.c`) - confirms the real interface is
  `org.xfce.ScreenSaver` with **no** `org.freedesktop.ScreenSaver` alias, contradicting a claim
  found during web search; that claim is explicitly not used.
- [`org.freedesktop.login1` (systemd-logind) D-Bus API](https://freedesktop.org/software/systemd/man/latest/org.freedesktop.login1.html) -
  `Session.LockedHint` property, set via `SetLockedHint()`, "intended to be used by the desktop
  environment to tell systemd-logind when the session is locked" - the most DE-independent signal
  available, though not guaranteed if the active locker never talks to logind (e.g. a bare
  `slock`/`i3lock` invocation under FVWM3 with no session manager involvement) - this residual gap
  is real and not resolvable to one universal call; see **Idle and lock detection** below.
- [Idle Inhibition specification](https://specifications.freedesktop.org/idle-inhibit-spec/latest/) -
  the one screensaver-adjacent mechanism that **is** a ratified freedesktop.org spec; it only
  covers inhibiting the screensaver, not querying lock state, confirming there is no ratified spec
  for the latter.
- ICCCM [§4.1.2.5 WM_CLASS](https://tronche.com/gui/x/icccm/sec-4.html#s-4.1.2.5) - two
  null-terminated strings (*Instance*, *Class*) "to be used by both the client and the window
  manager"; this is the ICCCM basis for the WM_CLASS approach above (WM_CLASS is an ICCCM concept,
  **not** an EWMH one - the EWMH spec does not mention WM_CLASS at all, correcting an
  earlier-review attribution).
  ICCCM [§4.2.1/§4.2.4](https://tronche.com/gui/x/icccm/sec-4.html#s-4.2) - clients must expect
  reparenting by the window manager and must accept whatever size they're given - the direct
  textual basis (not just FvwmButtons' own behavior) for why a swallowed window must tolerate
  being resized/repositioned arbitrarily by FvwmButtons.
- [Desktop Application Autostart Specification](https://specifications.freedesktop.org/autostart-spec/autostart-spec-latest.html) -
  `.desktop` file in `~/.config/autostart/` (per the
  [XDG Base Directory spec](https://specifications.freedesktop.org/basedir-spec/basedir-spec-latest.html)).
  Unaffected by any of the three reviews.
- `api.py`'s credential reading (`~/.claude/.credentials.json` via `pathlib.Path.home()`) was
  confirmed **already platform-neutral** - no registry, no DPAPI, no Secret Service API involved.
  Zero changes needed here.

## New repo bootstrap

- `git init` a fresh repository (this one, `xclaude-usage`) - fresh history, not a clone - this is
  a one-way fork dropping Windows support entirely, so carrying over Windows-only commit history
  provides no value.
- Copy the source tree from `usage-monitor-for-claude`, **excluding**: `.git/`, `dist/`, `build/`,
  `UsageMonitorForClaude.exe`, `usage_monitor_for_claude.ico`, `version_info.py` (all Windows-only
  build artifacts with no X11 equivalent), and **`usage_monitor_for_claude/popup/`**
  (`popup.html`/`popup.css`/`popup.js`/`dev.html` - the HTML/CSS/JS popup UI, superseded entirely
  by native GTK3 widgets, see **Per-module port plan** below).
- Keep the Python package name `usage_monitor_for_claude` (only the repo directory is named
  `xclaude-usage`/`Xclaude`) - minimizes import-path churn; rename only if the user asks for it
  later.

## Dual-mode design: standalone vs. swallow

This is the central new concept this plan adds beyond a straight port, driven by the FVWM Swallow
review. The app's main window is a single class with two operating modes, selected by a
command-line flag parsed *before* the `Gtk.Application` is constructed (so it doesn't fight GLib's
own option handling):

- **Standalone mode** (default): decorated, resizable, ordinary top-level window - taskbar/pager/
  alt-tab visible, WM-native title bar for move/resize, full popup content (account section, all
  usage bars, installations list, changelog link), size/position persisted across launches and
  validated against `Gdk.Display.get_monitor_at_point()`/`get_n_monitors()` on restore (falls back
  to WM/GTK default placement if the saved position no longer lands on a live monitor, e.g. after
  undocking a laptop).
- **Swallow mode** (`--swallow`, with `--swallow-size=WxH`): `set_decorated(False)` called before
  the window's first `show()` (must happen before, per the GTK docs above), no `Gtk.HeaderBar`/
  `set_titlebar()` (CSD survives plain `set_decorated(False)` otherwise), fixed size from
  `--swallow-size` via `set_default_size()` (not GTK's deprecated geometry-string parser - see
  **Verified sources consulted**), compact bars-only content reusing the existing `COMPACT_HIDE`
  setting from `settings.py` (repurposed from its old pinned-popup meaning to swallow-mode's
  content definition - this also resolves the open question the first draft carried about whether
  the pinned/unpinned toggle should be removed: it's repurposed, not deleted).

Both modes share one `MainWindow` implementation and the same live-update path (poll results push
into the window via direct widget updates - `set_value()`, `set_text()`, `queue_draw()` - rather
than `evaluate_js`, since there's no embedded browser to marshal JSON into anymore).

## FVWM Swallow integration

Documented as a first-class supported launch path (not merely "the app happens to be
embeddable"), alongside the `.desktop` autostart entry other WMs/DEs need:

```
Swallow(NoClose,UseOld) "Xclaude Usage" 'Exec exec xclaude-usage --swallow --swallow-size=140x100'
```

with `NoHints` (forces FvwmButtons' own cell size rather than trusting the client's
`WM_NORMAL_HINTS`) and an explicit `Size width height` on the button line, since FvwmButtons does
not infer sizes for swallowed windows on its own.

- **`NoClose,UseOld`** mirrors the user's existing `stalonetray` line: `NoClose` avoids FVWM's
  default behavior of un-swallowing *and killing* the process on a clean config restart (which
  would otherwise drop in-memory poll/cache state every time); `UseOld` reattaches the
  still-running process's window rather than relaunching it.
- **Caveat to document for the user, not fixable in the app**: per the confirmed `FvwmButtons.c`
  behavior above, plain `Swallow` does not re-arm after the swallowed process exits without
  `Respawn`/`SwallowNew` - if `xclaude-usage --swallow` ever dies, the user needs either a config
  reload or `SwallowNew` added to the button line to have it re-embedded automatically. This is an
  FVWM-config-side follow-up, independent of anything in the app itself.
- **Window identity**: `GLib.set_prgname()` + `Gdk.set_program_class()` called once at startup
  (before any window is realized) give the app a stable class/resource pair - the GTK3 analogue of
  `xclock`'s `-name XClockAnalog` flag in the user's config. Because WM_CLASS is process-wide
  (unlike each `xclock` invocation, which is a separate process), the main window additionally gets
  a distinct `set_title()`, and the FVWM `Swallow` hangon above matches on that **title** (not
  class/resource) so that a second toplevel from the same process - the single-instance
  replace-prompt `Gtk.MessageDialog` - can never be mistaken for the main window and swallowed
  instead of it.

## Single-instance vs. GApplication uniqueness

Resolved design fork (see **Architect reviews**, pass 3): construct
`Gtk.Application(application_id='<reverse-dns id>', flags=Gio.ApplicationFlags.NON_UNIQUE)`, and
run the rewritten (POSIX-flock-based) `single_instance.py`'s `ensure_single_instance()` check
manually in `main()` **before** calling `app.run(argv)`.

- `NON_UNIQUE` and keeping an `application_id` are not mutually exclusive (confirmed from the
  `Gio.ApplicationFlags` docs) - the ID is kept for `Gio.Notification` routing and any future
  desktop-shell benefit, while GApplication's own D-Bus single-instance negotiation is disabled.
- Without `NON_UNIQUE`, a second launch's `g_application_run()` returns immediately, handing off to
  the existing primary instance's `activate` signal - the new process never constructs a window,
  dialog, or any state, which would silently delete the existing Windows app's "replace running
  instance?" interactive prompt rather than port it, and would also mean Swallow's target window
  might simply never appear on certain relaunch paths.
- FvwmButtons' own launch discipline (`NoClose,UseOld`) already prevents most accidental
  double-launches at the WM level, but only for processes FVWM itself started - a user manually
  running the binary a second time from a terminal, or an autostart race, is untouched by FVWM's
  bookkeeping and still needs the app-level guard.

## Per-module port plan

Each item replaces the Windows implementation in place (same filename, new body) unless noted.

**`idle.py`** - full rewrite, both halves now resolved to concrete calls (see **Verified sources
consulted** for citations):
- Idle time: `Xlib.display.Display()`, then `root.screensaver_query_info().idle / 1000.0` for idle
  seconds - `python-xlib`'s `Xlib/ext/screensaver.py` binds this method automatically onto
  `Drawable`/`Window` objects; no ctypes fallback needed.
- Lock detection: a small probe cascade via `Gio.DBusProxy` (no new dependency - PyGObject is
  already required), tried in order and cached once one answers: `org.freedesktop.login1`
  `Session.LockedHint` (system bus) -> `org.gnome.ScreenSaver.GetActive` (session bus) ->
  `org.freedesktop.ScreenSaver.GetActive` (session bus, **must** treat a
  `org.freedesktop.DBus.Error.NotSupported`/`ServiceUnknown` reply as "unknown," not "not locked" -
  see the GNOME source finding above) -> `org.xfce.ScreenSaver.GetActive` (session bus). If none
  answer meaningfully, return `None` (genuinely unknown) and fall back to pausing purely on the
  XScreenSaver idle threshold. This is expected to be the common case on the user's actual bare
  FVWM3 session with no DE screensaver service running - document this as an honest, sourced limit
  rather than a bug, per the epistemic-ethics standard this plan holds itself to.

**`single_instance.py`** - Win32 mutex + shared memory -> POSIX lock file, composing with
`Gio.ApplicationFlags.NON_UNIQUE` per **Single-instance vs. GApplication uniqueness** above:
- Exclusive lock via `fcntl.flock()` on a file under `$XDG_RUNTIME_DIR` (falls back to
  `~/.local/state/usage-monitor-for-claude/`) per the XDG Base Directory spec.
- Store holder PID + version as the lock file's content (replaces the named shared-memory mapping).
- "Replace running instance?" dialog -> a GTK `Gtk.MessageDialog` (replaces `MessageBoxW`), given
  its own distinct `set_title()` per **FVWM Swallow integration** above.
- Terminate old instance: `os.kill(pid, signal.SIGTERM)`, then poll `/proc/<pid>` or catch
  `ProcessLookupError` to confirm exit (replaces `OpenProcess`+`TerminateProcess`+`WaitForSingleObject`).

**`autostart.py`** - **unaffected by all three architect reviews**, stands as originally drafted:
`winreg` Run key -> `.desktop` file at `~/.config/autostart/usage-monitor-for-claude.desktop`
(`Type=Application`, `Exec=<path>`, `X-GNOME-Autostart-enabled=true`) per the Autostart spec.
`sync_autostart_path` becomes: re-read the `Exec=` line, rewrite it if the binary path moved (same
logic, key-file line instead of a registry value). Documented in the README as one of two supported
launch paths, alongside the FvwmButtons `Swallow` snippet above - autostart for a normal desktop
launch, Swallow for panel embedding under FVWM3 specifically.

**`tray_icon.py`** - **deferred entirely, out of scope for this pass** (see **Deferred: tray icon**
below), unchanged from the original decision. Only its bar-fraction/color-drawing math is extracted
now into the new `bars.py` (see below), since that same drawing logic is needed for the main
window's quota bars regardless of tray status.

**`bars.py`** (new module) - `Gtk.DrawingArea` + Cairo widget rendering a single quota bar (fill,
static divider tick, animated reset-time marker tick, warn-color swap), reusing the
fill/marker-position math already implemented in `tray_icon.py`'s Pillow-based tray-bitmap drawing
(`_draw_usage_bar`) rather than reintroducing it via HTML/CSS. Used by `main_window.py` in both
standalone and swallow content. This is the module that replaces the CSS bar styling in the
now-dropped `popup/popup.css`.

**`notifications.py`** (new module) - thin wrapper around `gi.repository.Notify`
(`Notify.init(...)`, `Notify.Notification.new(...).show()`), replacing `pystray.Icon.notify()`.
Isolated into its own module to keep the one-concern-per-module style the rest of the codebase
already follows.

**`verbose.py`** - full rewrite of diagnostics, no 1:1 port:
- OS info: `platform.freedesktop_os_release()` (stdlib, Python 3.10+, reads `/etc/os-release`)
  instead of `sys.getwindowsversion()`.
- "Admin" -> `os.geteuid() == 0`, with a note that the semantics differ from Windows UAC.
- DPI/display -> `Gdk.Monitor.get_scale_factor()` / workarea instead of `GetDpiForSystem`/`GetSystemMetrics`.
- "Runtimes" section -> GTK version (`Gtk.get_major_version()` etc.) and, if a lock-detection D-Bus
  interface answered, which one - instead of WebView2/.NET Framework registry probing.
- `setup_console()` (`AttachConsole`/`AllocConsole`/`CONOUT$`) becomes a no-op: a Linux terminal-run
  binary already has stdout/stderr; document this instead of porting it.
- The package-version report loop (currently
  `for pkg in ('pywebview', 'pythonnet', 'clr-loader', 'pystray', 'Pillow', 'requests')` in
  `verbose.py`) is now `('PyGObject', 'python-xlib', 'requests')` - drops `pythonnet`/`clr-loader`
  (Windows-only), `pystray`/`Pillow` (tray deferred, and even when tray work resumes it targets
  `AyatanaAppIndicator3` directly rather than `pystray`+`Pillow`, per the toolkit review), and now
  also drops `pywebview` itself (superseded by native GTK3, per the toolkit review - this is a
  change from the first draft, which still kept `pywebview` in this list).

**`settings.py`**:
- `MessageBoxW` for invalid-JSON errors -> `Gtk.MessageDialog`, dispatched onto the GTK main loop
  via `GLib.idle_add`.
- `_detect_system_time_format`'s `GetLocaleInfoEx` -> `locale.nl_langinfo(locale.T_FMT)` (POSIX-only
  stdlib call - this becomes the real implementation, checking the returned format string for
  `%p`/`%I` vs `%H`). `_detect_currency_symbol` already uses the portable `locale` module - unchanged.
- `COMPACT_HIDE` - **repurposed**, not removed: previously governed the pinned/unpinned popup
  content difference; now governs standalone-mode-full vs. swallow-mode-compact content, per
  **Dual-mode design** above. This resolves the open question the first draft flagged about
  whether the pinned/unpinned toggle should be removed as a feature.

**`popup.py` -> `main_window.py`** (largest module; filename change reflects the module's changed
role - from transient popup to the app's primary window in either mode):
- `class MainWindow(Gtk.ApplicationWindow)`, built from native GTK3 widgets - `Gtk.Box`/`Gtk.Grid`
  for layout, `Gtk.Label` for text/`dt`/`dd`-style rows, the new `BarWidget` (from `bars.py`) for
  quota bars, `Gtk.LinkButton` for the changelog link, `Gtk.Separator` for section dividers,
  `Gtk.MenuButton` exposing the `Gio.Menu` built from `app.py`'s actions (see below) - **no
  `pywebview`, no WebKit2GTK, no HTML/CSS/JS, no JS↔Python bridge** (this supersedes the first
  draft's choice to keep `pywebview`+WebKit2GTK, per the toolkit review).
- One class, two modes via a `swallow: bool` constructor argument, per **Dual-mode design** above.
- Taskbar/pager hiding: **removed outright, not ported**, in standalone mode - no
  `set_skip_taskbar_hint`/`set_skip_pager_hint` calls (replaces the `WS_EX_TOOLWINDOW`/
  `GetWindowLongW`/`SetWindowLongW` block); the standalone window must appear in the taskbar/pager/
  alt-tab by design. (Swallow mode doesn't need these hints either - FvwmButtons' cell embedding
  makes the question moot, since the window is never an independent top-level as far as the
  taskbar/pager is concerned.)
- Hide-during-layout trick: `self.set_opacity(0.0)` / `.set_opacity(1.0)` (replaces
  `SetLayeredWindowAttributes`) - kept as-is for standalone mode, masking any initial-content-load
  flash; likely unnecessary in swallow mode given the compact content has no equivalent flash, but
  cheap to keep for symmetry.
- Dismiss-on-click-outside/Escape/focus-loss is **removed outright, not ported**: dropped for the
  same reason as the first draft (a normal window doesn't auto-hide on focus loss), and doubly
  moot in swallow mode since FvwmButtons owns the embedding lifecycle, not focus events.
- Pinned-popup drag is **removed outright, not ported**: no manual cursor tracking, no DPI-boundary
  correction, no JS bridge (there's no JS at all now). Standalone mode's decorated WM-native title
  bar already provides move/resize; swallow mode is moved/sized entirely by FvwmButtons.
- Tray-relative positioning (`_tray_position`) is **removed outright, not ported**: standalone mode
  uses persisted size/position validated against live monitors on restore (as the first draft
  specified); swallow mode uses `--swallow-size` (see **Dual-mode design**) with FvwmButtons owning
  placement entirely.
- All DPI math (`_BASELINE_DPI`, every `GetDpiForWindow`/`GetDpiForSystem` call) is deleted
  outright - GTK's `resize()`/`move()`/native widget sizing already operate in logical units.
- Live data updates: the poll loop pushes results directly into widget state (`set_value()`,
  `set_text()`, `queue_draw()` on the relevant `BarWidget`/`Gtk.Label`s) rather than
  `evaluate_js('updateData(...)')` - there is no JSON round-trip or JS runtime to marshal through
  anymore.

**`app.py`** - substantially rewritten; this section was essentially a placeholder in the first
draft ("`ctypes.windll.user32.MessageBoxW` crash-log fallback -> log-file-only") and the toolkit
review found that understated the actual scope, since dropping `pystray` removes the app's entire
current main loop and menu/action surface, which the first draft never replaced:
- `class XclaudeUsageApp(Gtk.Application)`, constructed with `application_id` and
  `Gio.ApplicationFlags.NON_UNIQUE` (see **Single-instance vs. GApplication uniqueness** above).
- `main()` parses `--swallow`/`--swallow-size` and runs the POSIX-flock single-instance check
  *before* constructing the `Gtk.Application` and calling `app.run(sys.argv)`.
- `do_activate()`/`do_startup()` builds the `MainWindow` (standalone or swallow, per the parsed
  flags).
- Owns a `GLib.timeout_add_seconds(...)`-driven adaptive poll loop, replacing the current
  background `threading.Thread` + `time.sleep` loop - `_calculate_poll_interval`,
  `_align_to_reset`, idle/lock-gating logic (`_is_user_away`, `_wait_for_activity`) are pure,
  portable business logic and carry over almost verbatim, just re-triggered via a
  self-rescheduling GLib timeout instead of a sleeping thread.
- Owns the `Gio.SimpleAction`s that replace `pystray.Menu`'s entries (show, toggle-autostart,
  restart, quit, the test-command submenu items - reset/threshold/startup triggers), surfaced
  through `Gio.Menu` via `MainWindow`'s `Gtk.MenuButton`. This directly fixes the menu/action-surface
  gap the toolkit review identified: the first draft never said what replaces `pystray.Icon`'s menu
  once `tray_icon.py` (and `pystray` itself) are dropped.
- `crash_log`: `ctypes.windll.user32.MessageBoxW` crash-log fallback -> log-file-only (a GTK dialog
  needs a live main loop, which may itself be what crashed - keep this last-resort path minimal
  rather than porting a dialog 1:1). Unchanged from the first draft's decision on this one point.

**`command.py` / `claude_cli.py` / `__main__.py`**:
- Remove every `creationflags=subprocess.CREATE_NO_WINDOW` (undefined on Linux, no
  console-flash concept to suppress).
- `claude_cli._discover_cli_path`: drop the `.cmd`/`.ps1`/`%APPDATA%\npm` branch; keep
  `shutil.which('claude')`, add a Linux fallback such as `~/.local/bin/claude` /
  npm's global-bin convention on Linux instead of `%APPDATA%\npm`.
- `__main__.py`: delete `SetProcessDpiAwarenessContext` outright (no Windows DPI-awareness concept
  to precede). Parse `--swallow`/`--swallow-size` here (before `Gtk.Application` construction, per
  **`app.py`** above). The current `webview.start(func=_run_app)` keep-alive-window mechanism is
  deleted outright, not ported - it existed only because `pywebview` and `pystray` each wanted to
  own "the" event loop; with `Gtk.Application.run()` as the single loop, there is nothing left to
  bridge.

## Packaging

- New Linux-targeted `usage_monitor_for_claude.spec`: drop `icon=`/`version=` (no `.ico`/VERSIONINFO
  concept on ELF binaries), drop Windows `hiddenimports` (`pystray._win32`,
  `webview.platforms.edgechromium`, `clr_loader`, `pythonnet`). Add `gi` (PyGObject) as a hidden
  import; **do not** add `webview.platforms.gtk` - `pywebview` is dropped entirely, not merely
  reconfigured to a different backend (a change from the first draft, which still planned to keep
  it). The `pystray` Linux submodule hidden-import question from the first draft no longer applies
  at all, since `pystray` itself is dropped (tray, when it ships, targets `AyatanaAppIndicator3`
  directly - see **Deferred: tray icon**).
- `build.py`: adapt the hardcoded `.exe` output-path check to the Linux binary name (no extension).
- New: an application `.desktop` file (for launcher visibility, distinct from the autostart one)
  plus a `.png`/`.svg` icon per the XDG Icon Theme spec - the Windows repo has no equivalent today.
- `requirements.txt`: `PyGObject`, `requests`, `python-xlib` (for the idle-detection XScreenSaver
  query). **No `pywebview`** (dropped entirely, superseding the first draft's plan to pin a
  `pywebview` version). `pystray` and `Pillow` remain dropped (tray deferred; even when it resumes,
  it targets `AyatanaAppIndicator3` rather than `pystray`+`Pillow`). Document in the README that
  `PyGObject`, WebKit2GTK... **no** - WebKit2GTK is no longer a prerequisite at all, which directly
  resolves the packaging-risk the first draft flagged twice ("PyInstaller + `gi`/PyGObject typelib
  bundling still has known packaging quirks even without tray"): dropping WebKitGTK from the
  dependency closure shrinks that surface further. Document `python3-gi`, `gir1.2-gtk-3.0`, and
  `gir1.2-notify-0.7` (for `notifications.py`) as OS-package prerequisites (Debian/Ubuntu names,
  with Fedora equivalents), none of which are pip-installable - same rationale as before, just a
  shorter list. (`gir1.2-ayatanaappindicator3-0.1` still drops out with tray; re-add when tray work
  resumes.)

## Tests

Every test file that patches `ctypes.windll.*` or the `winreg` module (`test_autostart.py`,
`test_settings.py`, `test_verbose.py`, `test_idle.py`, `test_single_instance.py`) needs a full
rewrite of its mocked surface against the new GTK/Xlib/D-Bus/filesystem calls - preserve each
test's *intent* (what behavior is verified), not its mock target.

- `test_popup.py` -> `test_main_window.py`: mock surface is now built around native GTK widget
  assertions (widget tree structure, `BarWidget` fraction/color state, action-enabled state)
  instead of `evaluate_js`/`webview` mocks - a further departure from the first draft, which
  expected a smaller-but-still-`pywebview`-shaped mock surface. Drop coverage for click-outside/
  Escape/focus-loss dismissal, pinned-drag (`begin_move_drag`), and pointer-relative positioning
  (all removed, not ported); add coverage for: the restore-position-if-monitor-still-live check,
  the `swallow: bool` mode switch (decoration/size/content differences between the two modes), and
  WM_CLASS/title stability (`GLib.set_prgname()`/`Gdk.set_program_class()` called once, main window
  and single-instance dialog carry different titles).
- `test_app.py`: **no longer "carries over largely unchanged"** as the first draft assumed - `app.py`
  is now built on `Gtk.Application`/`Gio.SimpleAction`/`GLib.timeout_add_seconds` rather than
  `pystray.Icon`, so this needs a comparable rewrite to `test_popup.py`'s, preserving intent (poll
  interval calculation, threshold/reset alert logic, event-command dispatch) against the new
  mocked surface (`Gio.SimpleAction.activate`, a fake `GLib.MainContext` or manual timeout
  invocation instead of thread-based timing).
- New: `test_bars.py` (fraction/color/marker-position math extracted from `tray_icon.py`, now
  independently testable without Pillow), `test_notifications.py` (thin - mostly asserts the
  right `Notify.Notification` calls happen, not that D-Bus delivery works).
- `test_idle.py`: mocks `Xlib.display.Display`/`screensaver_query_info()` and the `Gio.DBusProxy`
  cascade (including the `org.freedesktop.ScreenSaver` `NotSupported`-must-mean-unknown case)
  instead of `ctypes.windll`.
- `test_single_instance.py`'s mock surface is POSIX flock + `Gtk.MessageDialog`, as the first draft
  specified; add a case confirming the dialog's title differs from the main window's.
- `test_tray_icon.py` is **deferred along with `tray_icon.py`** - left as-is/untouched for this
  pass, not rewritten, since the source module isn't being ported yet (only its bar-drawing math is
  extracted into `bars.py`/`test_bars.py`).
- Tests with no Windows-API mocking today (`test_api.py`, `test_cache.py`, `test_formatting.py`,
  `test_i18n.py`) carry over largely unchanged; `test_claude_cli.py`/`test_command.py` need their
  Windows-only assertions (`CREATE_NO_WINDOW`, `.cmd`/`.exe` resolution) replaced with the Linux
  equivalents above.
- **New consideration this pass surfaces**: GTK widget tests typically need a live (or virtual)
  X display to construct widgets against - flag running the suite under `Xvfb`/`xvfb-run` (or
  equivalent headless-X harness) as a CI/local-environment prerequisite that didn't exist for the
  Windows test suite.

## Documentation

- `README.md`: Linux install prerequisites (system packages - now shorter, no WebKit2GTK/
  WebView2-equivalent), autostart instructions (XDG file, not registry). Describe the app as
  supporting **two launch paths**: a normal windowed application (default, launched from a
  `.desktop` entry or the binary directly) and, specifically documented for FVWM3 users, panel
  embedding via `FvwmButtons`' `Swallow` (with the concrete config snippet from **FVWM Swallow
  integration** above, including the `SwallowNew`-vs-manual-reload caveat). Drop any
  "lives in the tray"/minimize-to-tray language for this pass; note tray support as a possible
  future addition (targeting `AyatanaAppIndicator3`, not `pystray`) rather than documenting it as
  present.
- `CHANGELOG.md`: start fresh (e.g. "Initial X11 release, ported from usage-monitor-for-claude
  vX.Y.Z") rather than replaying Windows-only history.
- `.claude/CLAUDE.md`: full rewrite mirroring the current structure/sections, replacing every
  Windows-only rule (DPI/WinForms popup notes, "Windows APIs can be used unconditionally") with
  the GTK3/X11 constraints established above, and documenting: the native-GTK3-widgets
  architecture (no `pywebview`/WebKit2GTK - this is a stronger statement than the first draft's,
  which still assumed an embedded-HTML popup); the dual-mode (standalone/swallow) window design;
  and the windowed-first, tray-deferred posture - so future sessions don't reintroduce either
  tray-flyout assumptions or an HTML/CSS/JS popup by default.
- `docs/automatic-update-check.md`, `docs/event-commands.md`: replace the Windows PowerShell
  examples with Linux shell equivalents (`notify-send`, `paplay`/`aplay`, POSIX `$VAR` syntax).
  Unaffected by the toolkit/Swallow reviews beyond this.

## Verification

- Implementation and testing require an actual X11 session (a real Linux DE, or WSL2 with WSLg,
  or a VM/container running an X server) - **not verifiable from a Windows/PowerShell
  environment**; call this out explicitly as an execution prerequisite for whoever implements this.
- `python -m unittest discover -s tests` inside the new repo once the suite is rewritten (under
  `xvfb-run` or equivalent, per the new **Tests** note above).
- Manual pass, standalone mode, on a real X11 desktop: the main window is decorated and appears in
  the taskbar/pager/alt-tab like any other application; it moves/resizes via the WM's own title bar
  with no custom drag code; window size/position persists across a relaunch, and falls back
  sensibly if the saved position no longer lands on a live monitor (e.g. after undocking a
  laptop); the autostart entry is honored after a real login; the single-instance replace-prompt
  dialog appears when launched twice, with a title distinct from the main window's.
- Manual pass, swallow mode, specifically under the user's real FVWM3 setup: add the `Swallow`
  snippet from **FVWM Swallow integration** to the live config, confirm the window embeds into the
  `FvwmButtons` cell undecorated at the specified size; confirm `NoHints` is actually needed (i.e.
  behavior differs without it); confirm a manually-launched second instance's replace-prompt dialog
  does *not* get captured by the same `Swallow` hangon (title-distinctness check); confirm the
  documented `SwallowNew`-vs-reload caveat by deliberately killing the swallowed process and
  observing that FVWM does not automatically re-embed a relaunch without one of those two.
- Manual pass, idle/lock detection, on the user's actual bare FVWM3 session (no full DE running):
  confirm the XScreenSaver idle-seconds path works; confirm the D-Bus lock-detection cascade
  gracefully bottoms out at `None` (genuinely unknown) rather than erroring, since this is the
  expected, sourced outcome for this specific desktop setup, not a bug to chase.
- Tray-icon manual verification is **out of scope for this pass** - see **Deferred: tray icon**.

## Deferred: tray icon

The redesign decision makes the app's primary appearance either an ordinary windowed application
or (new, see **Dual-mode design**) an FvwmButtons-swallowed panel widget; tray-icon support is
deferred out of scope rather than solved now, because implementing it correctly is fragmented
across window managers/desktop environments - GNOME requires a third-party extension for any tray
icon at all, KDE/XFCE/others differ in their StatusNotifierHost implementations - and that
fragmentation would otherwise gate a usable v1 behind DE-specific branches. This section
consolidates everything pulled out of the sections above so a future pass can pick it back up
without re-deriving it:

- **Source module**: `tray_icon.py` is not ported (only its bar-drawing math, now shared via
  `bars.py`). Its Windows implementation (theme-aware icon bitmap drawn with `Pillow`,
  registry-based theme detection) stays in `usage-monitor-for-claude` untouched. **Revised from
  the first draft**: the X11 port now targets **`AyatanaAppIndicator3` directly**, not `pystray` -
  the toolkit review found that `pystray`'s cross-platform abstraction is solving a problem (one
  tray API across Windows/Linux) that no longer exists once Windows support is dropped, and a
  direct `AyatanaAppIndicator3` binding removes a layer of indirection for no loss of function on
  Linux-only. Theme detection would use
  `Gtk.Settings.get_default().get_property('gtk-application-prefer-dark-theme')` (live updates via
  the `notify::gtk-application-prefer-dark-theme` GObject signal), and try common Linux font paths
  (DejaVu Sans Bold, Liberation Sans Bold, Noto Sans Bold) for the icon label font if `Pillow` is
  reintroduced for icon-bitmap drawing, falling back to `ImageFont.load_default()` as today.
- **Dependencies**: add `pygobject`'s `AyatanaAppIndicator3` gir binding (no separate PyPI package -
  it's a typelib, like `Notify`); re-add `Pillow` only if the icon bitmap is still drawn manually
  rather than via pre-rendered PNG states; add `gir1.2-ayatanaappindicator3-0.1` (or the Fedora
  equivalent) to the README's OS-package prerequisites list. `pystray` is **not** re-added under
  this revised plan.
- **Protocol**: [StatusNotifierItem specification](https://www.freedesktop.org/wiki/Specifications/StatusNotifierItem/) -
  `AyatanaAppIndicator3` implements this directly; no separate fallback-cascade concern the way
  `pystray`'s multi-backend abstraction had, since the app now targets Linux only.
- **Window-side hooks that only make sense with a tray/flyout present** (all removed outright from
  `main_window.py` in this pass, not merely postponed - revisit only if a future design reinstates
  a tray-triggered flyout rather than the current standalone/swallow modes):
  - `set_skip_taskbar_hint(True)` / `set_skip_pager_hint(True)`.
  - Click-outside/Escape/focus-loss auto-dismiss via `focus-out-event`, `key-press-event`
    (`Gdk.KEY_Escape`), and `Gdk.Seat.grab()`.
  - Pinned-popup drag via `begin_move_drag(button, root_x, root_y, timestamp)`, and the JS
    `pointerdown` -> `_PopupApi.begin_drag()` bridge that triggered it - moot now regardless, since
    there is no JS bridge left in the codebase at all.
  - Pointer-relative positioning (`_tray_position`): position at the pointer location at click
    time, clamped to `Gdk.Display.get_monitor_at_point(x, y).get_workarea()`.
- **Tests**: `test_tray_icon.py` is left untouched for this pass (not rewritten against the new
  GTK/D-Bus mocks) since the source module isn't ported yet.
- **Open design question, now resolved rather than carried over**: the first draft asked whether
  the pinned/unpinned popup-state toggle should be removed, repurposed, or reintroduced. **Resolved
  by this plan**: repurposed as the standalone/swallow content switch (`COMPACT_HIDE`), per
  **Dual-mode design** above - not an open question anymore.
