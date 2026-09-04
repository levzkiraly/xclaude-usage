# Project Guidelines

Apply Python best practices and clean code principles. Only change code relevant to the prompt.
Prioritize readability and auditability - users handle credentials and must be able to verify the code is safe at a glance.

## Platform

- Linux/X11-only application - no Windows API usage, no `sys.platform` guards for Windows
- Native GTK3 via PyGObject throughout - no embedded browser (`pywebview`), no HTML/CSS/JS. See `MIGRATION_PLAN.md` for why this was a deliberate choice, not an incidental one: the popup's entire content is a handful of labels, progress bars, and one link - content that maps directly onto stock GTK3 widgets
- One `MainWindow` class: decorated, resizable, taskbar-visible. Do not reintroduce tray-flyout-style hooks (`set_skip_taskbar_hint`, click-outside dismiss, pointer-relative positioning) - those were deliberately dropped, not merely deferred. Do not reintroduce a swallow/panel-embedded mode - genuine FvwmButtons `Swallow` embedding was tried and abandoned: GTK3 widget content reliably never rendered once the window was raw-reparented, confirmed even with a plain Xlib test window put through the same reparent sequence with no GTK/Cairo involved at all. See `MIGRATION_PLAN.md` for the historical design rationale (now superseded)
- `Gtk.Application` is the app's main loop (`app.py`) - `GLib.timeout_add_seconds` drives the poll loop, not a background thread. Business logic (`_calculate_poll_interval`, `_align_to_reset`, threshold/reset detection) stays pure and thread-agnostic; only the scheduling glue (`_tick`) is GLib-specific
- WM_CLASS is set once at startup via `GLib.set_prgname()` + `Gdk.set_program_class()` - never use the deprecated `Gtk.Window.set_wmclass()`. The main window and the single-instance replace-prompt dialog must always carry different `set_title()` values (see `single_instance.DIALOG_TITLE` vs `main_window.WINDOW_TITLE`) - WM_CLASS is process-wide, so title is the only thing that lets window switchers/pagers distinguish the two

## Single-instance vs. GApplication uniqueness

- `XclaudeUsageApp` is constructed with `Gio.ApplicationFlags.NON_UNIQUE` - GApplication's own D-Bus single-instance negotiation is deliberately disabled
- `single_instance.ensure_single_instance()` (POSIX `fcntl.flock`) is the actual single-instance guard, and **must** run before `Gtk.Application.run()` is called (see `__main__.py`) - without `NON_UNIQUE`, a second launch's `g_application_run()` would silently hand off to the primary instance before this check ever runs, deleting the replace-running-instance prompt
- Do not remove `NON_UNIQUE` "to simplify" - the two mechanisms are not redundant, see `MIGRATION_PLAN.md` "Single-instance vs. GApplication uniqueness"

## Idle and Lock Detection

- Idle time: `Xlib.display.Display()` + `root.screensaver_query_info().idle / 1000.0` (XScreenSaver X extension via `python-xlib`) - import `Xlib` lazily inside `idle._get_display()`, never at module level, so the app stays importable when `python3-xlib` isn't installed (idle time then reports 0.0)
- Lock detection has no ratified freedesktop.org spec - `idle.py` probes a cascade (`org.freedesktop.login1` `LockedHint` -> `org.gnome.ScreenSaver` -> `org.freedesktop.ScreenSaver` -> `org.xfce.ScreenSaver`) and caches whichever answers. A `NotSupported` D-Bus error from `org.freedesktop.ScreenSaver.GetActive` (modern GNOME's real behavior) must be treated as "unknown," never as "not locked" - do not weaken this to a blanket except/pass that returns `False`
- When no interface answers (expected on a bare window-manager session with no DE screensaver service), `is_workstation_locked()` returns `False` - this is a genuine, documented limit, not a bug to "fix" with a guess

## Quota Fields

- Never hardcode API quota field names (e.g. `five_hour`, `seven_day_sonnet`) in display logic, alert handling, or reset detection - new fields must be auto-detected from the API response structure
- A quota field is any dict entry with `utilization` and `resets_at` keys; `extra_usage` has a separate structure and is handled independently
- Quota fields can be `null` in the API response (e.g. when a quota type is not enabled for the account) - always use `(data.get('key') or {})` instead of `data.get('key', {})` when chaining `.get()` calls, because the latter returns `None` when the key exists with a `null` value
- Labels, periods, and sort order are derived from the field name via `parse_field_name()` - no per-field mapping tables
- Model-scoped limits (e.g. a weekly Fable limit) arrive only inside the `limits` array via `scope.model`, not as top-level fields - `_merge_scoped_limits()` in `api.py` normalizes each into a synthetic top-level field (e.g. `seven_day_fable`) so all of the above applies unchanged
- Locale files use template keys (`session_label`, `weekly_label`, `notify_threshold_generic`) - never add per-field translation keys

## Security & Transparency

- All URLs and API endpoints as top-level constants - no dynamic URL construction
- Network communication exclusively with `api.anthropic.com` - no other destinations
- Credentials used only in HTTP Authorization headers - never log, store, or transmit elsewhere
- Minimal local writes: the single-instance lock file (PID + version only) and, if enabled, the autostart `.desktop` file - neither contains usage data or credentials. No other file writes
- No `eval()`, `exec()`, `compile()`, or dynamic imports - no dynamic code execution
- No obfuscation - no base64-encoded strings, no encoded URLs or tokens
- Modular package architecture in `usage_monitor_for_claude/` - small focused modules are easier to audit than one large file
- Security-critical code (credentials, API calls) isolated in `api.py` - the only module handling credentials
- Pure data files (translations, config) stay separate - they contain no logic or credential access
- Minimal, well-known dependencies only: PyGObject, python-xlib, requests - no embedded browser engine

## Type Hints & Documentation

- Module docstring as very first element in file (title with equals underline, blank line, description)
- Always include `from __future__ import annotations` as first import (after module docstring)
- Type hints in function signatures only, not in docstrings
- numpydoc (NumPy-style) docstrings for all public functions, classes, and non-trivial methods
- Skip docstrings for trivial/self-explanatory methods (1-3 lines where the name fully describes the behavior)
- Never mention changes, improvements, or type hints in comments or docstrings
- `# type: ignore` only with specific error code and short reason: `# type: ignore[code]  # reason`

## Formatting

- PEP8-based with extended line length of 140-160 characters (flexible for arg parsing when alignment improves readability)
- Function signatures and calls on one line when reasonable
- Never use deep indentation to align with previous line's opening bracket/parenthesis
- When breaking lines, use standard 4-space indentation from statement start
- Single quotes (`'`) default, double (`"`) when containing single quotes, triple-double (`"""`) for docstrings
- Use hyphens (`-`) for dashes in text, never em dashes (`—`) or en dashes (`–`)

## Spacing

- Two blank lines between top-level functions/classes, one between methods
- Blank lines separate logical blocks (after guards, before returns)

## Imports

- Three groups separated by blank lines: standard library, third-party (`gi`/`gi.repository` counts as third-party), local
- Within groups: `import` before `from...import`, sorted alphabetically
- Relative imports within the `usage_monitor_for_claude` package (e.g. `from .api import ...`), except `__main__.py` which requires absolute imports for PyInstaller compatibility
- `gi.require_version(...)` must precede the corresponding `from gi.repository import ...` in every module that imports GTK/Gdk/Notify directly - do not rely on another module having already called it
- Absolute imports for external packages, avoid wildcards

## Structure

- Main exported functions first, then helpers in logical order
- In library modules: prefix non-exported helpers with underscore; in executable scripts: no underscore prefix (everything is internal)
- `__all__` for library modules; omit for executable scripts

## Style

- Prefer functional/modular code over classes, except where GTK's object model requires a class (widgets, `Gtk.Application`)
- Isolate side effects in dedicated modules (e.g. `api.py`, `command.py`, `notifications.py`) - keep helper and utility functions pure
- Descriptive, self-explanatory variable and parameter names, no global variables (module-level caches like `idle._cached_probe_name` are the deliberate exception, not a pattern to extend elsewhere) - no ambiguous names like `other`, `data2`, `flag`
- Comments only for complex/non-obvious code and math operations - never about improvements or changes

## List Comprehensions

- Avoid complex comprehensions with multiple conditions or long expressions
- Use explicit loops with guard clauses when: multiple conditions, repeated function calls per item, or unclear logic

## Validation & Errors

- Validate inputs at function start with assertions or exceptions
- Early returns and guard clauses

## PyInstaller / Build

- Spec file: `usage_monitor_for_claude.spec` - all build config lives there
- When adding new data files (translations, configs): add them to the `datas` list in the spec file
- When adding new imports: check if PyInstaller detects them automatically; if not, add to `hiddenimports`
- PyGObject/GTK3 itself is expected to be installed system-wide, not bundled - do not add `gi`'s native typelibs to `datas`/`binaries`

## Running Instance

- The installed app (`~/.local/bin/xclaude-usage`) is a frozen PyInstaller bundle - it does not read the source tree. Source edits have no effect on it until it is rebuilt (`python build.py`) and reinstalled
- When a report describes the app's observed runtime behavior, the fix is not delivered until it runs in the user's instance: rebuild, reinstall, restart, and verify against the live window - not just the test suite
- For iterating during development, run from source (`python -m usage_monitor_for_claude`) rather than rebuilding - it picks up edits on restart instead of costing a ~2.5 minute build

## README

- Keep the feature list and descriptions in `README.md` in sync when adding, changing, or removing user-facing features
- Write feature descriptions from the user's perspective - lead with the problem solved or value gained, not the implementation. Ask: "why would someone choose this tool because of this feature?"

## Changelog

- Update `CHANGELOG.md` for every user-facing change (new features, bug fixes, behavior changes, UI changes)
- Do not add changelog entries for internal refactors, code style changes, or documentation-only changes unless they affect the user
- Changes to `CLAUDE.md` are invisible to users - never mention them in changelog entries or commit messages
- Add entries under the `## [Unreleased]` section, grouped by: Added, Changed, Fixed, Removed
- Write entries from the user's perspective - describe what changed, not how the code changed
- One bullet point per logical change; keep it concise (one sentence)

## Testing

- After completing all changes, run the full test suite (`python -m unittest discover -s tests`, under `xvfb-run` if no live display) and ensure all tests pass - this applies to any change (code, locale files, config, data files), not just Python modules
- Fix the code to make tests pass - never weaken or remove tests to avoid failures
- When adding new functionality or changing existing behavior, update or add corresponding tests
- Tests are not optional extras - they are essential. Cover edge cases (concurrent events, boundary values, empty/missing data) not just the happy path
- Tests live in `tests/` (outside the package, not included in PyInstaller builds)
- Use `unittest` from the standard library - no additional test dependencies
- Mock time-dependent logic by patching `datetime`/`time` in the module under test
- GTK widget tests (`test_bars.py`, `test_main_window.py`) require a live or Xvfb X display - this is a real environment prerequisite, not a flaky-test smell

## Git

- NEVER create commits without explicit user instruction
- Never push, tag, or run any destructive git operations

## Execution

- Always activate the virtual environment before running Python code (`--system-site-packages` so system-installed PyGObject is visible - see README's Building from Source section)
