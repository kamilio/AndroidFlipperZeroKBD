#pragma once
#include "furi.h"
typedef struct {int id;} FuriHalUsbInterface;
extern FuriHalUsbInterface usb_hid;
bool furi_hal_usb_is_locked(void);
FuriHalUsbInterface* furi_hal_usb_get_config(void);
bool furi_hal_usb_set_config(FuriHalUsbInterface*,void*);
