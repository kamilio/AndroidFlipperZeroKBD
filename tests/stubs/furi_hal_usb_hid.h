#pragma once
#include "furi.h"
typedef struct {uint32_t vid,pid;char manuf[32],product[32];} FuriHalUsbHidConfig;
bool furi_hal_hid_is_connected(void);
bool furi_hal_hid_kb_press(uint16_t);
bool furi_hal_hid_kb_release(uint16_t);
bool furi_hal_hid_kb_release_all(void);
bool furi_hal_hid_mouse_release(uint8_t);
bool furi_hal_hid_mouse_press(uint8_t);
bool furi_hal_hid_mouse_move(int8_t,int8_t);
bool furi_hal_hid_mouse_scroll(int8_t);
