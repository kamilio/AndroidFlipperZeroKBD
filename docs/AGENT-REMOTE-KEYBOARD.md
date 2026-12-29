# Agent Remote Keyboard (kamilio fork)

This fork adds a Mac app, a CLI, an agent skill, and reviewed Flipper input handling.
The original Android app still uses the same keyboard/mouse frames. Android and Mac
cannot control a single BLE connection simultaneously.

## Install and open

```sh
python3 -m venv .venv
.venv/bin/pip install -r desktop/requirements.txt
python3 desktop/build_macos.py --install
open -a "$HOME/Applications/Agent Remote Keyboard.app"
```

The native AppKit window uses a local Python service on `127.0.0.1:8767`.
It uses native controls, menus, keyboard events, and clipboard access. Keep this checkout and its `.venv` in place. The installer places the
app in `~/Applications`, the CLI in `~/.local/bin`, and the skill in
`~/.codex/skills/agent-remote-keyboard`. Re-run it after moving the checkout.

Build the FAP with `make flipper-build FIRMWARE_DIR=/path/to/momentum` after
`make flipper-link`. Copy the built FAP to `/ext/apps/Bluetooth/agent_remote_keyboard.fap`.
No firmware flash is necessary. Tested build target: Momentum API 87.1.

## Pair and use

1. Open **Bluetooth → Agent Remote Keyboard** on the Flipper. This build advertises
   the normal device name with **-agent-kb** appended, e.g. **Onge0ri-agent-kb**.
   This changes Bluetooth only while the app runs; the default Flipper name is
   restored on exit. USB stays **Agent Remote Keyboard**. macOS may cache the
   old Bluetooth name; the CLI prefers the current advertisement name.
2. Connect the Flipper USB cable to the target computer.
3. The Mac app reconnects to the saved Flipper automatically. For the first pairing,
   use Devices → Scan nearby → Connect. Accept any macOS/Flipper pairing confirmation. The BLE name can be just `Onge0ri`; the scanner also recognizes
   Flipper's short advertising service IDs, not just the full GATT UUID.
4. Click the capture area to type. **⌘V pastes inline**, without a separate field.
   **⌘C copies on the target**, mapping
   to Ctrl+C for TV/Windows/Linux by default. The following ⌘V sends Paste to the
   target. If the Mac clipboard has changed since that copy, ⌘V types the Mac
   clipboard instead. **⌥⌘V always types the Mac clipboard**. This tracks the Mac
   clipboard generation, without reading back the target clipboard. Preferences switches that to Command
   for Mac targets, and configures the other editing shortcuts (⌘X/⌘A/⌘Z/⌘Y).
5. **⌘Tab stays on the Mac by default.** Preferences stores a comma-separated list
   of local shortcuts (default: Cmd+Tab, Cmd+Shift+Tab, Cmd+Space, Cmd+Q). macOS may
   reserve system shortcuts even when removed; on-screen chords can always send them.
6. Switching apps releases all held keys and suspends capture. Returning resumes it
   by default; Preferences can disable this. Escape explicitly pauses capture and
   stops an active paste. Show keyboard reveals the on-screen keyboard.

Physical capture disables itself when the USB bridge is connected to this same
Mac, preventing a feedback loop. Move the USB cable to the target computer to use
it. Escape, focus loss, Stop, and disconnect release held keys. Mac system shortcuts
may be intercepted by macOS; use on-screen modifiers to send those chords.

Clipboard contents are never displayed or saved by the native app; unsupported characters reject the entire text
before typing. Target layout must be **US**, with Caps Lock off, for text/password paste. Enter/Tab need
explicit multiline enablement; no Enter is appended. Clipboard text remains in
memory only, with no history or payload logging. Keyboard preferences, the paired device ID, and redacted activity metadata are saved.
Copy on the target updates its own clipboard: USB HID cannot read it back to Mac.

## CLI

```sh
agent-remote-keyboard scan
agent-remote-keyboard --device DEVICE_UUID pair
agent-remote-keyboard status
agent-remote-keyboard key cmd+a
agent-remote-keyboard type --text 'Hello from the Mac'
agent-remote-keyboard paste             # type local clipboard; never prints it
agent-remote-keyboard type              # stdin; suitable for secret-provider pipes
agent-remote-keyboard release
agent-remote-keyboard doctor
agent-remote-keyboard app               # opens the native Mac app
agent-remote-keyboard app --browser     # optional legacy browser controller
```

Use `~/.local/bin/agent-remote-keyboard` if that directory is not on PATH. The device
ID is saved at `~/.config/agent-remote-keyboard/device.json`; it contains no passwords.
Disconnect the Mac app before using the standalone CLI: BLE accepts one controller
at a time. On macOS, encrypted characteristic access triggers OS bonding automatically.
Reconnects use the saved CoreBluetooth peripheral directly instead of requiring a
fresh scan. Scans recognize the custom suffix and retain a saved-device option
marked “not seen in scan” when no advertisement arrived. This is a saved identity,
not a claim that the device is currently nearby.
The controller checks the fork's status handshake before typing. Commands are
acknowledged and never automatically replayed after a timeout: part may have arrived.
The acknowledgement confirms USB report acceptance, not the destination text field.

## Live activity log

```sh
agent-remote-keyboard logs -f           # recent activity, then follow live
agent-remote-keyboard logs -n 100       # recent entries only
agent-remote-keyboard logs -f --json    # structured events for agent tooling
agent-remote-keyboard logs --path      # path for tail -F or other tools
```

Both the standalone CLI and native app service append to this log. Viewing it
never connects to Bluetooth or interrupts the current controller. Entries cover
command lifecycle, connection stages/failures, changes in USB/paused/fault status,
coarse typing progress, key release, and keyboard activity (at most once per five
seconds). Normal status polling is quiet unless the state changes.

The logger accepts only known event names and allowlisted metadata. It never
records typed text, clipboard contents, individual keys/keycodes/modifiers, command
arguments, tokens, or raw exception messages. Error reasons use fixed categories.
JSON records include a process ID and session ID to distinguish concurrent agents.

On this Mac, the file is `~/Library/Logs/AgentRemoteKeyboard/activity.jsonl`.
It rotates at 2 MiB with three backups (up to about 8 MiB total); `logs -f` follows
rotation automatically. The directory is private (0700), files are 0600, and CLI
and app writers share a file lock. Log failures do not interrupt keyboard work.
`AGENT_KEYBOARD_LOG_DIR` overrides the directory for isolated tests or custom setups.

## Flipper controls and fixes

- OK pauses/resumes; Left releases keys; Up toggles backlight; Back exits.
- A dedicated BLE profile owns the authenticated Serial service. Firmware RPC
  cannot take over its callback during pairing/reconnect; existing bonds remain valid.
- BLE disconnect clears queued input and requests a main-thread release.
- Queue overflow clears the queue, releases keys, and pauses until OK.
- Duplicate presses do not consume extra HID slots; shared modifiers remain held
  until their last key is released. Six-key rollover is enforced.
- Malformed frames and mouse masks are rejected. Parser fragments reset on disconnect.
- BLE callbacks only queue work; buffer notifications and USB operations run on the
  main thread, avoiding serial callback lock inversion.
- Input goes through the active viewport rather than intercepting pairing-dialog
  buttons globally. USB startup failures remain visible. Exit restores USB mode.
- UI refresh is capped at 10 Hz and shows actionable connection status rather than
  replacing it with raw keycodes. No typed payload is logged or displayed.

Protocol extensions (all retain the six-byte `FB 4B 03` framing):

| Direction | Event | Byte 4 | Byte 5 |
|---|---|---|---|
| Client → Flipper | `70` status | 0 | 0 |
| Flipper → client | `80` status | bit flags | protocol version 1 |
| Client → Flipper | `7F` release | 0 | 0 |
| Flipper → client | `81` ack | original event | result |

Status flags: USB=1, BLE=2, paused=4, fault=8. Results: 0 accepted, 1 disconnected,
2 paused, 3 USB failure. Status requests may be retried; HID input must not be
retried blindly. The Android client can ignore these response extensions.

## Verification

`sh tests/run.sh` runs the production parser/USB code with ASan/UBSan, lifecycle
callback checks, and Python layout/transaction tests. `tests/desktop_ui.cjs` runs
real-browser flows with mocked transport using Playwright Core and Chrome:
`NODE_PATH=/path/to/node_modules node tests/desktop_ui.cjs` while the local app runs.
It tests capture, Escape/release, masked paste/clear, modifier chords, and cancelling
queued keys. No real passwords or keystrokes are used by these tests.

Live validation on macOS 12.5 / Momentum API 87.1 (2026-12-29): the dedicated
BLE profile passed three fresh connect/status/disconnect cycles, followed by an
exact USB text comparison of all 95 printable ASCII characters in a native scratch
window. The test checked focus before every tap and stopped on focus loss.
The native app installer uses a fresh bundle replacement to avoid stale macOS
code-signing pages after updates. Same-Mac USB detection probes on the first call
and keeps physical capture disabled if the initial probe fails.

The installed native app also completed pairing, connection, and acknowledged USB
text input. On first launch, accept the separate macOS Bluetooth permission prompt;
if initialization finishes before the prompt, click Connect again. The live smoke
test is available as `.venv/bin/python tests/hardware_smoke.py --via-app` (or omit
`--via-app` to test the CLI transport). It sends a fixed harmless sample into its
own native window, requires the USB target to be this Mac, and stops on focus loss.
Compile that window first with:

```sh
swiftc -module-cache-path dist/module-cache tests/HidTarget.swift -o dist/HidTarget -framework Cocoa
```

Native UX validation (0.7.0):

```sh
python3 desktop/build_macos.py
'dist/Agent Remote Keyboard.app/Contents/MacOS/AgentRemoteKeyboard' --ui-test --self-test
```

This mode uses a simulated bridge and a fixed mock clipboard string. It does not
access Bluetooth, send USB input, or read the real clipboard. It tests native
Command key equivalents, local Cmd+Tab exclusion, direct paste, Escape during
paste, app-switch suspension/resume, explicit pause, missing USB, same-Mac capture
blocking, and preference changes. `--snapshot /path/to/image.png` saves the test
window without requiring screen-recording permission.
