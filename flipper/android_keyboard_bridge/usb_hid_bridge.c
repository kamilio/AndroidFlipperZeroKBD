#include "usb_hid_bridge.h"
#include <furi.h>
#include <furi_hal_usb.h>
#include <furi_hal_usb_hid.h>
#include <string.h>

static FuriHalUsbInterface* previous;
static bool started;
static FuriHalUsbHidConfig identity = {
    .vid=0x046D, .pid=0xC529,
    .manuf="Agent Remote Keyboard", .product="Agent Remote Keyboard",
};
static bool held[256];
static uint8_t modifiers[256];

bool usb_hid_bridge_start(void) {
    if(furi_hal_usb_is_locked()) return false;
    previous = furi_hal_usb_get_config();
    started = furi_hal_usb_set_config(&usb_hid, &identity);
    memset(held, 0, sizeof(held));
    memset(modifiers, 0, sizeof(modifiers));
    return started;
}
void usb_hid_panic_release(void) {
    // HAL clears its cached report even when USB is disconnected.
    furi_hal_hid_kb_release_all();
    furi_hal_hid_mouse_release(7);
    memset(held, 0, sizeof(held));
    memset(modifiers, 0, sizeof(modifiers));
}
void usb_hid_bridge_stop(void) {
    if(started) {
        usb_hid_panic_release();
        furi_hal_usb_set_config(previous, NULL);
    }
    previous = NULL;
    started = false;
}
bool usb_hid_bridge_is_usb_connected(void) {
    return started && furi_hal_hid_is_connected();
}
static void normalize(uint8_t* mods, uint8_t* code) {
    if(*code >= 0xE0 && *code <= 0xE7) {
        *mods |= 1u << (*code - 0xE0);

    }
}
bool usb_hid_key_down(uint8_t mods, uint8_t code) {
    if(!usb_hid_bridge_is_usb_connected()) return false;
    normalize(&mods, &code);
    if(held[code]) return modifiers[code] == mods; // Avoid duplicate HID slots.
    unsigned keys = 0;
    for(unsigned i = 1; i < 256; ++i) keys += held[i] && i < 0xE0;
    if(code && code < 0xE0 && keys >= 6) return false;
    held[code] = true;
    modifiers[code] = mods;
    return furi_hal_hid_kb_press(((uint16_t)mods << 8) | (code >= 0xE0 ? 0 : code));
}
bool usb_hid_key_up(uint8_t mods, uint8_t code) {
    if(!usb_hid_bridge_is_usb_connected()) return false;
    normalize(&mods, &code);
    if(!held[code]) return true;
    mods = modifiers[code]; // Release the original modifiers, regardless of sender state.
    held[code] = false;
    modifiers[code] = 0;
    uint8_t remaining = 0;
    for(unsigned i = 0; i < 256; ++i) if(held[i]) remaining |= modifiers[i];
    // Only remove modifier bits no longer used by another held key.
    return furi_hal_hid_kb_release(((uint16_t)(mods & ~remaining) << 8) | (code >= 0xE0 ? 0 : code));
}
bool usb_hid_mouse_move(int8_t dx, int8_t dy) {
    return usb_hid_bridge_is_usb_connected() && furi_hal_hid_mouse_move(dx, dy);
}
bool usb_hid_mouse_button_down(uint8_t button) {
    return usb_hid_bridge_is_usb_connected() && furi_hal_hid_mouse_press(button);
}
bool usb_hid_mouse_button_up(uint8_t button) {
    return usb_hid_bridge_is_usb_connected() && furi_hal_hid_mouse_release(button);
}
bool usb_hid_mouse_scroll(int8_t delta) {
    return usb_hid_bridge_is_usb_connected() && furi_hal_hid_mouse_scroll(delta);
}
