#include "android_keyboard_bridge.h"
#include <string.h>
#include <furi_hal_bt.h>
#include <profiles/serial_profile.h>
#include <gap.h>
#include <services/serial_service.h>
#include <services/dev_info_service.h>
#include <services/battery_service.h>
#include "usb_hid_bridge.h"
#include "screenshot.h"

#define SERIAL_BUFFER 128
#define QUEUE_SIZE 64

// Reuse the authenticated Serial GATT service, but own the profile. The normal
// Serial profile starts firmware RPC on every connection and steals callbacks.
// A distinct profile identity prevents that race while retaining existing bonds.
static void agent_gap_config(GapConfig* config,FuriHalBleProfileParams params) {
    ble_profile_serial->get_gap_config(config,params);
    const char* suffix="-agent-kb";
    size_t limit=sizeof(config->adv_name)-strlen(suffix)-1;
    config->adv_name[limit]='\0';
    strlcat(config->adv_name,suffix,sizeof(config->adv_name));
}


typedef struct {
    FuriHalBleProfileBase base;
    BleServiceDevInfo* info;
    BleServiceBattery* battery;
    BleServiceSerial* serial;
} AgentProfile;
static const FuriHalBleProfileTemplate agent_profile;
static uint16_t serial_callback(SerialServiceEvent event,void* ctx);

static FuriHalBleProfileBase* agent_profile_start(FuriHalBleProfileParams params) {
    AndroidKeyboardBridge* a=params;
    AgentProfile* profile=calloc(1,sizeof(*profile));
    profile->base.config=&agent_profile;
    profile->info=ble_svc_dev_info_start();
    profile->battery=ble_svc_battery_start(true);
    profile->serial=ble_svc_serial_start();
    a->serial=profile->serial;
    ble_svc_serial_set_callbacks(profile->serial,SERIAL_BUFFER,serial_callback,a);
    ble_svc_serial_set_rpc_active(profile->serial,true);
    return &profile->base;
}
static void agent_profile_stop(FuriHalBleProfileBase* base) {
    furi_check(base && base->config==&agent_profile);
    AgentProfile* profile=(AgentProfile*)base;
    ble_svc_serial_set_callbacks(profile->serial,0,NULL,NULL);
    ble_svc_serial_stop(profile->serial);
    ble_svc_battery_stop(profile->battery);
    ble_svc_dev_info_stop(profile->info);
    free(profile);
}
static const FuriHalBleProfileTemplate agent_profile={
    .start=agent_profile_start,.stop=agent_profile_stop,.get_gap_config=agent_gap_config,
};

static void lock(AndroidKeyboardBridge* a) { furi_check(furi_mutex_acquire(a->mutex,FuriWaitForever)==FuriStatusOk); }
static void unlock(AndroidKeyboardBridge* a) { furi_mutex_release(a->mutex); }
static void reset_input(AndroidKeyboardBridge* a) {
    furi_message_queue_reset(a->hid_queue);
    akb_protocol_init(&a->parser,a->hid_queue);
    a->release_pending=true;
}
static void input_callback(InputEvent* e,void* ctx) {
    AndroidKeyboardBridge* a=ctx;
    if(e->type!=InputTypeShort) return;
    if(e->key==InputKeyBack) atomic_store(&a->exit_requested,true);
    else if(e->key==InputKeyUp) atomic_store(&a->toggle_light,true);
    else if(e->key==InputKeyOk) {
        lock(a);a->paused=!a->paused;a->faults=0;reset_input(a);unlock(a);
    } else if(e->key==InputKeyLeft) {
        lock(a);reset_input(a);unlock(a);
    }
    if(e->key==InputKeyDown) akb_screenshot_on_down_short(a);
}
static void draw_callback(Canvas* canvas,void* ctx) {
    AndroidKeyboardBridge* a=ctx;
    lock(a);
    canvas_clear(canvas);
    canvas_set_font(canvas,FontPrimary);
    canvas_draw_str_aligned(canvas,64,1,AlignCenter,AlignTop,"Agent Keyboard");
    canvas_set_font(canvas,FontSecondary);
    const char* state=a->faults ? "Input stopped: OK to resume" : a->paused ? "Paused: OK to resume" :
        !a->ble_active ? "Enable Bluetooth in Settings" : !a->usb_connected ? "Connect USB to target" :
        !a->ble_phone_connected ? "Connect from Mac / phone" : "Ready to type";
    canvas_draw_str(canvas,2,22,state);
    canvas_draw_str(canvas,2,34,a->usb_connected ? "USB: connected" : "USB: waiting for host");
    canvas_draw_str(canvas,2,46,a->ble_phone_connected ? "Bluetooth: connected" : "Bluetooth: waiting");
    canvas_draw_str(canvas,2,62,"OK Pause  Up Light  Back Exit");
    unlock(a);
}
static uint16_t serial_callback(SerialServiceEvent event,void* ctx) {
    AndroidKeyboardBridge* a=ctx;
    if(event.event==SerialServiceEventTypeDataReceived) {
        // Serial holds its own buffer mutex. Only queue work here; no BLE TX,
        // notification or USB operations until the main thread releases this lock.
        lock(a);
        a->ble_need_buffer_notify=true;
        a->frames_received+=akb_protocol_feed(&a->parser,event.data.buffer,event.data.size);
        if(a->parser.status_requested) {a->status_pending=true;a->parser.status_requested=false;}
        if(a->parser.release_requested) {
            a->release_pending=true;
            a->release_ack_pending=!a->parser.overflow;
            a->parser.release_requested=false;
        }
        if(a->parser.overflow) {a->paused=true;a->faults++;}
        unlock(a);
    }
    return SERIAL_BUFFER;
}
static void status_callback(BtStatus status,void* ctx) {
    AndroidKeyboardBridge* a=ctx;
    lock(a);
    a->ble_phone_connected=status==BtStatusConnected;
    if(!a->ble_phone_connected) reset_input(a);
    unlock(a);
}
static void reply(AndroidKeyboardBridge* a,uint8_t event,uint8_t first,uint8_t second) {
    uint8_t data[]={0xFB,0x4B,3,event,first,second};
    if(a->serial) ble_svc_serial_update_tx(a->serial,data,sizeof(data));
}
static bool apply(const AkbHidCmd* c) {
    switch(c->type) {
    case AkbHidCmdKeyDown:return usb_hid_key_down(c->mods,c->keycode);
    case AkbHidCmdKeyUp:return usb_hid_key_up(c->mods,c->keycode);
    case AkbHidCmdMouseMove:return usb_hid_mouse_move(c->dx,c->dy);
    case AkbHidCmdMouseButtonDown:return usb_hid_mouse_button_down(c->mouse_button);
    case AkbHidCmdMouseButtonUp:return usb_hid_mouse_button_up(c->mouse_button);
    case AkbHidCmdMouseScroll:return usb_hid_mouse_scroll(c->scroll);
    case AkbHidCmdPanic:usb_hid_panic_release();return true;
    }
    return false;
}
int32_t android_keyboard_bridge_app(void* p) {
    UNUSED(p);
    AndroidKeyboardBridge* a=calloc(1,sizeof(*a));
    a->mutex=furi_mutex_alloc(FuriMutexTypeNormal);
    a->hid_queue=furi_message_queue_alloc(QUEUE_SIZE,sizeof(AkbHidCmd));
    atomic_init(&a->exit_requested,false);
    atomic_init(&a->backlight_forced,false);
    atomic_init(&a->toggle_light,false);
    akb_protocol_init(&a->parser,a->hid_queue);
    a->bt=furi_record_open(RECORD_BT);
    a->gui=furi_record_open(RECORD_GUI);
    a->notifications=furi_record_open(RECORD_NOTIFICATION);
    a->view_port=view_port_alloc();
    view_port_draw_callback_set(a->view_port,draw_callback,a);
    view_port_input_callback_set(a->view_port,input_callback,a);
    gui_add_view_port(a->gui,a->view_port,GuiLayerFullscreen);
    akb_screenshot_init(a);
    bool usb_started=usb_hid_bridge_start();
    if(!usb_started) {a->paused=true;a->faults=1;}
    if(furi_hal_bt_is_gatt_gap_supported()) {
        bt_disconnect(a->bt);
        furi_delay_ms(200);
        bt_set_status_changed_callback(a->bt,status_callback,a);
        a->profile=bt_profile_start(a->bt,&agent_profile,a);
        if(a->profile) {
            lock(a);a->ble_active=true;unlock(a);
            furi_hal_bt_start_advertising();
        }
    }
    uint32_t last_draw=0;
    while(!atomic_load(&a->exit_requested)) {
        bool usb=usb_hid_bridge_is_usb_connected();
        lock(a);
        if(a->usb_connected && !usb) reset_input(a);
        a->usb_connected=usb;
        bool release=a->release_pending;
        bool release_ack=a->release_ack_pending;
        a->release_pending=a->release_ack_pending=false;
        if(release) {a->parser.overflow=false;a->parser.length=0;}
        bool notify=a->ble_need_buffer_notify;a->ble_need_buffer_notify=false;
        bool status=a->status_pending;a->status_pending=false;
        bool connected=a->ble_phone_connected,paused=a->paused;
        uint8_t flags=(usb?1:0)|(connected?2:0)|(paused?4:0)|(a->faults?8:0);
        uint32_t now=furi_get_tick();
        AkbHidCmd cmd;
        bool have_cmd=!release && furi_message_queue_get(a->hid_queue,&cmd,0)==FuriStatusOk;
        unlock(a);
        if(notify && a->serial) ble_svc_serial_notify_buffer_is_empty(a->serial);
        if(release) {
            usb_hid_panic_release();
            if(release_ack) reply(a,0x81,AKB_EVENT_RELEASE_ALL,0);
        }
        if(status) reply(a,0x80,flags,1);
        if(have_cmd) {
            uint8_t result=!usb || !connected ? 1 : paused ? 2 : apply(&cmd) ? 0 : 3;
            if(result==3) {
                usb_hid_panic_release();lock(a);a->paused=true;a->faults++;reset_input(a);unlock(a);
            }
            reply(a,0x81,cmd.event,result);
            if(!result) {lock(a);a->hid_applied++;unlock(a);}
            if(cmd.type==AkbHidCmdKeyDown || cmd.type==AkbHidCmdKeyUp) furi_delay_ms(10);
        }
        if(atomic_exchange(&a->toggle_light,false)) {
            bool forced=!atomic_load(&a->backlight_forced);
            atomic_store(&a->backlight_forced,forced);
            notification_message(a->notifications,forced ? &sequence_display_backlight_enforce_on : &sequence_display_backlight_enforce_auto);
        }
        akb_screenshot_poll(a);
        if((uint32_t)(now-last_draw)>=furi_ms_to_ticks(100)) {view_port_update(a->view_port);last_draw=now;}
        furi_delay_ms(2);
    }
    // Detach producers before destroying the queue; no unbounded drain on exit.
    bt_set_status_changed_callback(a->bt,NULL,NULL);
    if(a->profile) {
        ble_svc_serial_set_callbacks(a->serial,0,NULL,NULL);
        bt_disconnect(a->bt);
        bt_profile_restore_default(a->bt);
    }
    usb_hid_bridge_stop();
    if(atomic_load(&a->backlight_forced)) notification_message(a->notifications,&sequence_display_backlight_enforce_auto);
    akb_screenshot_free(a);
    gui_remove_view_port(a->gui,a->view_port);
    view_port_free(a->view_port);
    furi_record_close(RECORD_NOTIFICATION);furi_record_close(RECORD_GUI);furi_record_close(RECORD_BT);
    furi_message_queue_free(a->hid_queue);furi_mutex_free(a->mutex);free(a);
    return 0;
}
