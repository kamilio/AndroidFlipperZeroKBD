---
name: agent-remote-keyboard
description: Pair and control a Flipper running Agent Remote Keyboard over Bluetooth, sending keyboard input to its USB-connected computer. Use the CLI or Mac app for typing, shortcuts, clipboard/password paste, connection diagnosis, and key release.
---

Use `agent-remote-keyboard` on PATH, or `~/.local/bin/agent-remote-keyboard`.
The source repository is the `kamilio/AndroidFlipperZeroKBD` fork. The native Mac
app is `~/Applications/Agent Remote Keyboard.app`.

The bridge advertises as the device name plus `-agent-kb` (this laptop pairs
with `Onge0ri-agent-kb`). macOS may temporarily display its cached old name.

The controller is this laptop over BLE; the target is whichever computer the
Flipper's USB cable is plugged into. Confirm the intended target/focused field
from the user's task before typing. Input changes that target, not the controller.
Existing task authorization covers its requested keystrokes; do not ask again
for every key or routine reconnect. Pairing alone does not authorize unrelated
commands or sending credentials to a new destination.

- On Flipper, open **Bluetooth → Agent Remote Keyboard**. It becomes a USB HID
  device; the USB serial port disappearing is expected. Back restores USB serial.
- `agent-remote-keyboard scan` finds devices. Pair with
  `agent-remote-keyboard --device DEVICE_ID pair`. On macOS use the returned UUID,
  not a guessed Bluetooth MAC. macOS bonds automatically on encrypted GATT access;
  accept the system/Flipper pairing prompt if needed. Only the device ID is saved.
- `agent-remote-keyboard status` must report USB and Bluetooth connected, with
  `paused` and `fault` false. It verifies this fork's protocol before any typing.
  If paused, press OK on Flipper. If missing, check Bluetooth permissions and the
  app; another phone/Flipper client may own the Bluetooth connection. Disconnect
  the Mac app before using the standalone CLI (only one controller at a time).
- `agent-remote-keyboard key cmd+a` or `key enter` sends an acknowledged tap/chord.
- `agent-remote-keyboard type --text 'non-secret example'` types ordinary text.
  Use stdin for secrets or `agent-remote-keyboard paste` to type this Mac's
  clipboard. Never put passwords in arguments, logs, generated scripts, saved
  files, or a progress message. Do not read/print the clipboard merely to inspect it.
- Paste is US-layout printable ASCII. The USB target must use US layout with Caps Lock off.
  Unsupported characters reject the whole paste before typing. Enter/Tab require
  `--allow-newlines`; no Enter is appended. Do not transliterate passwords.
- `agent-remote-keyboard release` stops typing and releases held keys/buttons.
  On a timeout, do not automatically retry text: part may already be typed.
  Release keys, inspect the target if possible, then recover within the task scope.
- `open -a "$HOME/Applications/Agent Remote Keyboard.app"` opens the native UI;
  `agent-remote-keyboard app` opens the native app too; `app --browser` opens the
  optional legacy browser controller. The native app reconnects automatically.
  Click its capture area to begin. Cmd+C sends Copy to the target (Control by
  default, configurable for Mac targets). The next Cmd+V pastes on that target;
  a newer copy on the Mac switches Cmd+V back to typing the Mac clipboard.
  Option+Cmd+V always types the Mac clipboard. No target clipboard is read back.
  Preferences configures local shortcuts; Cmd+Tab stays on the Mac by default.
  App switching releases keys and suspends capture; returning resumes by default.
  Escape explicitly pauses capture or stops a paste. It is disabled when the
  bridge USB target is this same Mac, preventing a keyboard feedback loop.

The native app never displays clipboard contents and stores no password history.
Keyboard preferences, the paired device ID, and redacted activity metadata persist. Copy on the target affects its own
clipboard; HID cannot read that clipboard back to this Mac. Acknowledgements mean
USB report acceptance, not that a particular application or field received it.

Use `agent-remote-keyboard logs -f` to watch CLI and app activity without taking
Bluetooth ownership. `logs --json -f` gives structured records with process/session
IDs; `logs -n 100` shows recent history and `logs --path` prints the path. Logs
rotate automatically. Events show command outcomes, connection/USB status, coarse
typing progress, and releases; never log typed/clipboard text or individual keys.
A failed typing command may have sent part of its text; logs are not evidence that
a retry is safe. Inspect the target and recover within the user's task scope.
