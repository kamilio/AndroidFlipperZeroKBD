#include "protocol.h"
#include "usb_hid_bridge.h"
#include <furi_hal_usb.h>
#include <stdio.h>
static bool connected=true,locked=false,configure_ok=true;
FuriHalUsbInterface usb_hid={1},serial={2};
static FuriHalUsbInterface* current=&serial;
static uint8_t keys[6],mods,mouse;
static unsigned press_calls;
bool furi_hal_usb_is_locked(void){return locked;}
FuriHalUsbInterface* furi_hal_usb_get_config(void){return current;}
bool furi_hal_usb_set_config(FuriHalUsbInterface* p,void* ctx){(void)ctx;if(!configure_ok)return false;current=p;return true;}
bool furi_hal_hid_is_connected(void){return connected;}
bool furi_hal_hid_kb_press(uint16_t code){press_calls++;for(unsigned i=0;i<6;i++)if(!keys[i]){keys[i]=code&255;break;}mods|=code>>8;return connected;}
bool furi_hal_hid_kb_release(uint16_t code){for(unsigned i=0;i<6;i++)if(keys[i]==(code&255)){keys[i]=0;break;}mods&=~(code>>8);return connected;}
bool furi_hal_hid_kb_release_all(void){memset(keys,0,sizeof(keys));mods=0;return connected;}
bool furi_hal_hid_mouse_release(uint8_t b){mouse&=~b;return connected;}
bool furi_hal_hid_mouse_press(uint8_t b){mouse|=b;return connected;}
bool furi_hal_hid_mouse_move(int8_t x,int8_t y){(void)x;(void)y;return connected;}
bool furi_hal_hid_mouse_scroll(int8_t y){(void)y;return connected;}
int main(void){
 FuriMessageQueue q={0};AkbProtocolParser p;
 const uint8_t down[]={0xfb,0x4b,3,1,2,4},up[]={0xfb,0x4b,3,2,2,4};
 for(unsigned split=0;split<=6;split++){
  akb_protocol_init(&p,&q);q.count=0;
  akb_protocol_feed(&p,down,split);akb_protocol_feed(&p,down+split,6-split);
  assert(q.count==1 && ((AkbHidCmd*)q.items[0])->keycode==4);
 }
 akb_protocol_init(&p,&q);q.count=0;
 for(unsigned i=0;i<64;i++)akb_protocol_feed(&p,down,6);
 akb_protocol_feed(&p,up,6);assert(p.overflow&&p.release_requested&&q.count==0);
 akb_protocol_feed(&p,down,6);assert(q.count==0);
 akb_protocol_init(&p,&q);
 const uint8_t invalid[]={0xfb,0x4b,3,0x11,0xff,0};
 akb_protocol_feed(&p,invalid,6);assert(!q.count&&p.invalid_frames==1);
 const uint8_t release[]={0xfb,0x4b,3,0x7f,0,0};
 akb_protocol_feed(&p,down,6);akb_protocol_feed(&p,release,6);assert(p.release_requested&&!q.count);
 const uint8_t status[]={0xfb,0x4b,3,0x70,0,0};
 akb_protocol_feed(&p,status,6);assert(p.status_requested);
 uint32_t random=1;
 for(unsigned i=0;i<100000;i++) {random=random*1664525+1013904223;uint8_t b=random>>24;akb_protocol_feed(&p,&b,1);assert(p.length<=sizeof(p.buffer));if(p.overflow)akb_protocol_init(&p,&q);}
 locked=true;assert(!usb_hid_bridge_start());usb_hid_bridge_stop();assert(current==&serial);
 locked=false;configure_ok=false;assert(!usb_hid_bridge_start());usb_hid_bridge_stop();assert(current==&serial);
 configure_ok=true;assert(usb_hid_bridge_start());assert(current==&usb_hid);
 assert(usb_hid_key_down(2,4));unsigned before=press_calls;
 assert(usb_hid_key_down(2,4)&&press_calls==before);
 assert(usb_hid_key_down(2,5));assert(usb_hid_key_up(0,4));assert(mods==2&&keys[1]==5);
 assert(usb_hid_key_up(0,5));assert(!mods);
 assert(usb_hid_key_down(0,0xe1));assert(usb_hid_key_down(0,0xe0));assert(mods==3);
 assert(usb_hid_key_up(0,0xe1));assert(mods==1);assert(usb_hid_key_up(0,0xe0));assert(!mods);
 for(unsigned i=4;i<10;i++)assert(usb_hid_key_down(0,i));assert(!usb_hid_key_down(0,10));
 usb_hid_mouse_button_down(1);connected=false;usb_hid_panic_release();assert(!mods&&!mouse);
 for(unsigned i=0;i<6;i++)assert(!keys[i]);connected=true;
 assert(usb_hid_key_down(0,4));usb_hid_bridge_stop();assert(current==&serial&&!mods&&!keys[0]);
 puts("PASS fragmented frames, overflow release, malformed events, 100k parser mutations, duplicate keys, shared modifiers, rollover, disconnected release, USB rollback");
}
