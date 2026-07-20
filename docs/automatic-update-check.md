# Automatic Update Check

The app itself never contacts GitHub - it communicates exclusively with `api.anthropic.com`. Update checking is available as an optional shell script that you run via [event commands](event-commands.md). This keeps the security model intact while giving you full control over when and how updates are checked.

The script queries the GitHub Releases API, compares the latest version against the running app version, and shows a desktop notification (via `notify-send`) if a newer release exists. If no update is available or the network is unreachable, nothing happens.

## Setup

### 1. Save the script

Save the following as `check-update.sh` somewhere on your `$PATH`, or reference it by full path in the event command below. Make it executable (`chmod +x check-update.sh`).

```bash
#!/bin/sh
# check-update.sh - checks GitHub releases for a newer Xclaude Usage version
current_version="${USAGE_MONITOR_VERSION:-0.0.0}"

release_json=$(curl -sf --max-time 10 https://api.github.com/repos/levzkiraly/xclaude-usage/releases/latest) || exit 0

latest_version=$(printf '%s' "$release_json" | grep -o '"tag_name": *"[^"]*"' | head -1 | sed 's/.*"v\{0,1\}\([^"]*\)"/\1/')
release_url=$(printf '%s' "$release_json" | grep -o '"html_url": *"[^"]*"' | head -1 | sed 's/.*"\(https[^"]*\)"/\1/')

[ -z "$latest_version" ] && exit 0

# Compare versions with sort -V (version sort); if latest != current and latest sorts higher, notify.
highest=$(printf '%s\n%s\n' "$current_version" "$latest_version" | sort -V | tail -1)
if [ "$highest" = "$latest_version" ] && [ "$latest_version" != "$current_version" ]; then
    notify-send "Xclaude Usage" "Version $latest_version available (current: $current_version)" \
        --icon=xclaude-usage
    # Optional: open the release page directly instead of just notifying
    # xdg-open "$release_url" >/dev/null 2>&1 &
fi
```

The app automatically sets the `USAGE_MONITOR_VERSION` environment variable for all event commands, so the script always knows the currently running version without hardcoding it.

### 2. Configure the event command

Add the script to your [`usage-monitor-settings.json`](configuration.md). Choose when to check based on your preference:

**Check on every quota reset** (session resets roughly every 5 hours):

```json
{
  "on_reset_command": "~/bin/check-update.sh"
}
```

**Check only on weekly resets** (once every 7 days):

```json
{
  "on_reset_command": "[ \"$USAGE_MONITOR_VARIANT\" = \"seven_day\" ] && ~/bin/check-update.sh"
}
```

> [!NOTE]
> If you already have an `on_reset_command`, use an array to run both:
> ```json
> {
>   "on_reset_command": [
>     "your-existing-command",
>     "~/bin/check-update.sh"
>   ]
> }
> ```

### 3. Restart the app

Use **Restart** from the app menu to load the new settings.

## How it works

1. On each configured event, the app launches the script as a background process
2. The script sends a single HTTPS request to `https://api.github.com/repos/levzkiraly/xclaude-usage/releases/latest`
3. If the latest release tag is newer than `USAGE_MONITOR_VERSION`, a desktop notification appears via `notify-send`
4. If the request fails (no internet, API down, rate-limited), the script exits silently

The script never downloads or installs anything automatically.

## Security notes

- The script is a plain text file - you can read and verify every line before using it
- The only network request goes to `api.github.com` (GitHub's public API, no authentication required)
- No data is sent to GitHub beyond the standard HTTPS request
- The script never writes files, modifies settings, or downloads executables
- Errors are silently ignored - a failed update check never affects the app
