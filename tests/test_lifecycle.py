"""Run production connection/reset callbacks with an actual queued input state."""
from pathlib import Path
import subprocess
import tempfile
import unittest
root=Path(__file__).parents[1]
source=(root/'flipper/android_keyboard_bridge/android_keyboard_bridge.c').read_text()
def function(signature):
    start=source.rindex(signature)
    end=source.index('\n}',start)+2
    return source[start:end]
class Lifecycle(unittest.TestCase):
    def test_disconnect_and_overflow(self):
        preamble=r'''
#include "protocol.h"
#define SERIAL_BUFFER 128
enum {BtStatusConnected,BtStatusAdvertising,BtStatusOff};
typedef int BtStatus;
enum {SerialServiceEventTypeDataReceived};
typedef struct {int event;struct {const uint8_t* buffer;unsigned size;} data;} SerialServiceEvent;
typedef struct {
 FuriMessageQueue* hid_queue;AkbProtocolParser parser;bool release_pending,release_ack_pending,ble_phone_connected;
 bool status_pending,ble_need_buffer_notify,paused;unsigned frames_received,faults;
} AndroidKeyboardBridge;
static void lock(AndroidKeyboardBridge* a){(void)a;}
static void unlock(AndroidKeyboardBridge* a){(void)a;}
'''
        main=r'''
int main(void){
 FuriMessageQueue q={0};AndroidKeyboardBridge a={.hid_queue=&q};akb_protocol_init(&a.parser,&q);
 const uint8_t bytes[]={0xfb,0x4b,3,1,2,4};
 status_callback(BtStatusConnected,&a);assert(a.ble_phone_connected);
 SerialServiceEvent e={.event=SerialServiceEventTypeDataReceived,.data={bytes,6}};
 serial_callback(e,&a);assert(q.count==1);
 status_callback(BtStatusAdvertising,&a);
 assert(!a.ble_phone_connected&&a.release_pending&&!q.count&&!a.parser.length);
 a.release_pending=false;status_callback(BtStatusConnected,&a);
 for(unsigned i=0;i<65;i++)serial_callback(e,&a);
 assert(a.paused&&a.release_pending&&a.faults&&!q.count);
 return 0;
}
'''
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'test.c';binary=Path(temp)/'test'
            path.write_text(preamble+'\n'.join(function(s) for s in ['static void reset_input','static uint16_t serial_callback','static void status_callback'])+main)
            subprocess.run(['clang','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-I'+str(root/'tests/stubs'),'-I'+str(root/'flipper/android_keyboard_bridge'),str(path),str(root/'flipper/android_keyboard_bridge/protocol.c'),'-o',str(binary)],check=True)
            subprocess.run([str(binary)],check=True)
