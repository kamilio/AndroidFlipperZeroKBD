#pragma once

#include <furi.h>
#include <stdatomic.h>
#include <gui/gui.h>
#include <bt/bt_service/bt.h>
#include <furi_ble/profile_interface.h>
#include <input/input.h>
#include <services/serial_service.h>
#include <notification/notification_messages.h>

#include "protocol.h"

#define AKB_TAG "AndroidKBBridge"

/** Flipper LCD framebuffer size used by optional screenshot capture. */
#define AKB_FB_SIZE 1024

typedef struct {
    Bt* bt;
    FuriHalBleProfileBase* profile;
    BleServiceSerial* serial;
    Gui* gui;
    ViewPort* view_port;
    NotificationApp* notifications;

    FuriMutex* mutex;
    FuriMessageQueue* hid_queue;

    AkbProtocolParser parser;

    bool ble_active, ble_phone_connected, usb_connected;
    bool paused, release_pending, ble_need_buffer_notify;
    bool status_pending, release_ack_pending;
    atomic_bool exit_requested;
    atomic_bool backlight_forced;
    atomic_bool toggle_light;
    uint32_t frames_received, hid_applied, faults;
    char status_line[48];

#ifdef AKB_SCREENSHOT
    uint8_t fb_copy[AKB_FB_SIZE];
    volatile bool fb_valid;
    volatile bool screenshot_request;
    uint8_t down_press_count;
    uint32_t down_first_tick;
#endif
} AndroidKeyboardBridge;
