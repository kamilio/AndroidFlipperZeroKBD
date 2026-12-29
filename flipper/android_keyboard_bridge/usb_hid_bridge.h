#pragma once

#include <stdint.h>
#include <stdbool.h>

bool usb_hid_bridge_start(void);
void usb_hid_bridge_stop(void);
bool usb_hid_bridge_is_usb_connected(void);

bool usb_hid_key_down(uint8_t mods, uint8_t keycode);
bool usb_hid_key_up(uint8_t mods, uint8_t keycode);

bool usb_hid_mouse_move(int8_t dx, int8_t dy);
bool usb_hid_mouse_button_down(uint8_t button);
bool usb_hid_mouse_button_up(uint8_t button);
bool usb_hid_mouse_scroll(int8_t delta);

void usb_hid_panic_release(void);
