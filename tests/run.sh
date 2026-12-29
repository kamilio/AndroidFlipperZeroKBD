#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p dist/tests
clang -std=c11 -g -Wall -Wextra -Werror -fsanitize=address,undefined -Itests/stubs -Iflipper/android_keyboard_bridge tests/test_bridge.c flipper/android_keyboard_bridge/protocol.c flipper/android_keyboard_bridge/usb_hid_bridge.c -o dist/tests/bridge
./dist/tests/bridge
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
