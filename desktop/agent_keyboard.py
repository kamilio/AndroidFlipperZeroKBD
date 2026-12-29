#!/usr/bin/env python3
"""Agent Remote Keyboard: a paired BLE controller for the Flipper USB bridge."""
import argparse
import asyncio
import contextlib
import json
import os
from pathlib import Path
import secrets
import time
import subprocess
import sys
import webbrowser
from activity_log import configure as configure_log, record, show_logs, log_directory

SERVICE = '8fe5b3d5-2e7f-4a98-2a48-7acc60fe0000'
WRITE = '19ed82ae-ed21-4c9d-4145-228e62fe0000'
NOTIFY = '19ed82ae-ed21-4c9d-4145-228e61fe0000'
CONFIG = Path.home() / '.config/agent-remote-keyboard/device.json'
PREFERENCES = CONFIG.with_name('preferences.json')
DEFAULT_PREFERENCES = {'local_shortcuts':['cmd+tab','cmd+shift+tab','cmd+space','cmd+q'],
                       'resume_on_focus':True,'target_modifier':'ctrl','allow_newlines':False}

def preferences(value=None):
    if value is None:
        try: value=json.loads(PREFERENCES.read_text())
        except (OSError,ValueError): value={}
        return {**DEFAULT_PREFERENCES,**value}
    if not isinstance(value,dict): raise KeyboardError('Invalid preferences.')
    shortcuts=value.get('local_shortcuts',DEFAULT_PREFERENCES['local_shortcuts'])
    if not isinstance(shortcuts,list) or len(shortcuts)>32: raise KeyboardError('Use at most 32 local shortcuts.')
    normalized=[]
    for item in shortcuts:
        if not isinstance(item,str): raise KeyboardError('Invalid local shortcut.')
        item=item.lower().replace(' ','')
        mods,_=chord(item)
        names=[name for name,bit in [('cmd',8),('ctrl',1),('alt',4),('shift',2)] if mods & bit]
        normalized.append('+'.join(names+[item.split('+')[-1]]))
    shortcuts=list(dict.fromkeys(normalized))
    modifier=value.get('target_modifier','ctrl')
    if modifier not in ('ctrl','cmd'): raise KeyboardError('Choose Control or Command for target shortcuts.')
    result={'local_shortcuts':shortcuts,'target_modifier':modifier,
            'resume_on_focus':bool(value.get('resume_on_focus',True)),
            'allow_newlines':bool(value.get('allow_newlines',False))}
    PREFERENCES.parent.mkdir(parents=True,exist_ok=True)
    temporary=PREFERENCES.with_suffix('.tmp');temporary.write_text(json.dumps(result)+'\n')
    temporary.chmod(0o600);temporary.replace(PREFERENCES)
    return result

_local_usb_cache = (float('-inf'), True)

def local_usb_target():
    global _local_usb_cache
    if sys.platform != 'darwin': return False
    if time.monotonic() - _local_usb_cache[0] > 2:
        try:
            result = subprocess.run(['/usr/sbin/ioreg','-r','-c','IOUSBHostDevice','-d','1','-l'],capture_output=True,timeout=2)
            _local_usb_cache = (time.monotonic(), b'Agent Remote Keyboard' in result.stdout)
        except (OSError, subprocess.TimeoutExpired): pass
    return _local_usb_cache[1]
KEYS = {**{chr(97+i): 4+i for i in range(26)}, **{str((i+1)%10): 0x1e+i for i in range(10)},
        'enter': 0x28, 'escape': 0x29, 'backspace': 0x2a, 'tab': 0x2b, 'space': 0x2c,
        'minus': 0x2d, 'equal': 0x2e, 'leftbracket': 0x2f, 'rightbracket': 0x30,
        'backslash': 0x31, 'semicolon': 0x33, 'quote': 0x34, 'backquote': 0x35,
        'comma': 0x36, 'period': 0x37, 'slash': 0x38, 'capslock': 0x39,
        **{'f'+str(i+1): 0x3a+i for i in range(12)}, 'insert': 0x49, 'home': 0x4a,
        'pageup': 0x4b, 'delete': 0x4c, 'end': 0x4d, 'pagedown': 0x4e,
        'right': 0x4f, 'left': 0x50, 'down': 0x51, 'up': 0x52}
MODS = {'ctrl': 1, 'shift': 2, 'alt': 4, 'option': 4, 'cmd': 8, 'meta': 8, 'win': 8}
PLAIN = "-=[]\\;'`,./"
SHIFTED = '_+{}|:"~<>?'
PUNCT = dict(zip(PLAIN, [0x2d,0x2e,0x2f,0x30,0x31,0x33,0x34,0x35,0x36,0x37,0x38]))

class KeyboardError(Exception):
    pass

def log_reason(error):
    # Never persist exception text: BLE errors can include write payloads.
    if isinstance(error,asyncio.TimeoutError): return 'timeout'
    if type(error).__name__ == 'BleakDeviceNotFoundError': return 'not_found'
    if isinstance(error,KeyboardError):
        if str(error).startswith('Typing stopped.'): return 'cancelled'
        if 'acknowledgement' in str(error) or str(error).startswith('Bluetooth timed out'): return 'timeout'
        return 'rejected'
    if str(error) == 'BLE is not authorized - check macOS privacy settings': return 'permission'
    return 'transport'

def transport_error(error):
    # Classify known setup errors without exposing arbitrary transport messages,
    # which can include write payloads. The first macOS permission prompt can
    # outlast CoreBluetooth initialization; reconnect after accepting it.
    message = str(error)
    if message == 'BLE is not authorized - check macOS privacy settings':
        return 'Allow Agent Remote Keyboard in System Preferences → Security & Privacy → Bluetooth, then connect again.'
    if message == 'Bluetooth device is turned off':
        return 'Enable Bluetooth and accept any macOS Bluetooth permission prompt, then connect again.'
    if type(error).__name__ == 'BleakDeviceNotFoundError':
        return 'Flipper was not found. Keep it nearby with Agent Remote Keyboard open; disconnect other controllers.'
    return 'Bluetooth operation failed. Check permissions, pairing, and the Flipper app.'

def text_keys(text, allow_newlines=False):
    if len(text) > 8192:
        raise KeyboardError('Paste is limited to 8192 characters per send.')
    result = []
    for char in text:
        mods = 0
        if char in '\r\n\t':
            if not allow_newlines:
                raise KeyboardError('Paste contains Enter or Tab. Enable multiline explicitly; nothing was typed.')
            key = 0x2b if char == '\t' else 0x28
        elif char == ' ': key = 0x2c
        elif 'a' <= char <= 'z': key = KEYS[char]
        elif 'A' <= char <= 'Z': key, mods = KEYS[char.lower()], 2
        elif char in '0123456789': key = KEYS[char]
        elif char in '!@#$%^&*()': key, mods = KEYS['1234567890'['!@#$%^&*()'.index(char)]], 2
        elif char in PUNCT: key = PUNCT[char]
        elif char in SHIFTED: key, mods = PUNCT[PLAIN[SHIFTED.index(char)]], 2
        else:
            raise KeyboardError('Text contains characters outside the US keyboard layout; nothing was typed.')
        result.append((mods, key))
    return result

def chord(value):
    parts = value.lower().split('+')
    mods = 0
    for part in parts[:-1]:
        if part not in MODS: raise KeyboardError('Unknown modifier: '+part)
        mods |= MODS[part]
    if parts[-1] not in KEYS: raise KeyboardError('Unknown key name. Use names such as enter, a, space, or cmd+c.')
    return mods, KEYS[parts[-1]]

def saved_device():
    try: return json.loads(CONFIG.read_text())['device']
    except (OSError, ValueError, KeyError): return None

def save_device(address):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG.with_suffix('.tmp')
    temporary.write_text(json.dumps({'device': address})+'\n')
    temporary.chmod(0o600)
    temporary.replace(CONFIG)

def connection_device(address):
    # CoreBluetooth can reconnect a known UUID without rediscovering advertisements.
    # Bleak 0.22's string-address path always scans first, which can miss a bonded
    # Flipper in low-power advertising. Keep the backend isolated and version pinned.
    if sys.platform != 'darwin': return address
    from Foundation import NSUUID
    from bleak.backends.device import BLEDevice
    from bleak.backends.corebluetooth.CentralManagerDelegate import CentralManagerDelegate
    identifier = NSUUID.alloc().initWithUUIDString_(address)
    if identifier is None: return address
    manager = CentralManagerDelegate.alloc().init()
    peripherals = manager.central_manager.retrievePeripheralsWithIdentifiers_([identifier])
    if not peripherals: return address
    peripheral = peripherals[0]
    return BLEDevice(address,peripheral.name(),(peripheral,manager),0)

async def scan(timeout=10):
    from bleak import BleakScanner
    record('scan.started')
    devices = await BleakScanner.discover(timeout=timeout, return_adv=True)
    found = [{'device': d.address, 'name': a.local_name or d.name or 'Flipper', 'rssi': a.rssi}
            for d, a in devices.values()
            if SERVICE in [x.lower() for x in a.service_uuids] or
            any(x.lower().startswith(('00003080-','00003081-','00003082-')) for x in a.service_uuids) or
            d.address == saved_device() or
            any(marker in ((a.local_name or '')+' '+(d.name or '')).lower()
                for marker in ('flipper', '-agent-kb'))]
    saved = saved_device()
    if saved and not any(d['device'] == saved for d in found):
        found.append({'device':saved,'name':'Saved Flipper (not seen in scan)','rssi':None})
    record('scan.completed',devices=len(found))
    return found

class Remote:
    def __init__(self):
        self.client = None
        self.replies = asyncio.Queue(maxsize=128)
        self.lock = asyncio.Lock()
        self.address = None
        self.stopping = False
        self._last_state = None
        self._typing = False
        self._last_input_log = float('-inf')

    def disconnected(self, client):
        if client is self.client:
            self._last_state = None
            record('connection.lost')

    def notification(self, _, data):
        # Firmware responses are complete six-byte GATT values, never RPC data.
        if len(data) == 6 and data[:3] == b'\xfbK\x03' and data[3] in (0x80, 0x81):
            if self.replies.full(): self.replies.get_nowait()
            self.replies.put_nowait(bytes(data))

    async def connect(self, address=None):
        from bleak import BleakClient
        await self.close()
        address = address or saved_device()
        if not address:
            devices = await scan()
            if len(devices) != 1:
                raise KeyboardError('Choose a Flipper using scan, then --device ID pair.')
            address = devices[0]['device']
        record('connection.started')
        stage = 'connecting'
        try:
            self.client = BleakClient(connection_device(address), timeout=30, disconnected_callback=self.disconnected)
            await self.client.connect()
            stage = 'subscribing'
            record('connection.stage',stage=stage)
            await self.client.start_notify(NOTIFY, self.notification)
            self.address = address
            # An authenticated read reliably triggers macOS's PIN prompt;
            # write-without-response can otherwise fail silently before bonding.
            stage = 'pairing'
            record('connection.stage',stage=stage)
            await asyncio.wait_for(self.client.read_gatt_char(WRITE), 90)
            stage = 'checking the bridge'
            record('connection.stage',stage=stage)
            # Reading/writing the encrypted Serial characteristic invokes macOS
            # bonding when needed. Do not call Bleak.pair(), unsupported on Mac.
            for attempt in range(3):
                try:
                    result=await self.status()
                    record('connection.ready')
                    return result
                except KeyboardError:
                    if attempt == 2: raise
                    await asyncio.sleep(0.5)
        except asyncio.TimeoutError:
            record('connection.failed',reason='timeout',stage=stage)
            await self.close()
            raise KeyboardError(
                'Bluetooth timed out while '+stage+'. Keep the Flipper nearby with the keyboard app open. '
                'Disconnect other controllers (including the Mac app before using the CLI), then reconnect.') from None
        except Exception as e:
            record('connection.failed',reason=log_reason(e),stage=stage)
            await self.close()
            raise

    async def exchange(self, event, a=0, b=0):
        if not self.client or not self.client.is_connected:
            raise KeyboardError('Disconnected. Open Agent Remote Keyboard on the Flipper and connect again.')
        while not self.replies.empty(): self.replies.get_nowait()
        frame = bytes((0xfb,0x4b,3,event,a,b))
        try:
            await self.client.write_gatt_char(WRITE, frame, response=True)
            async def wait_reply():
                while True:
                    packet = await self.replies.get()
                    if event == 0x70 and packet[3] == 0x80: return packet
                    if packet[3] == 0x81 and packet[4] == event: return packet
            packet = await asyncio.wait_for(wait_reply(), 3)
        except asyncio.TimeoutError:
            raise KeyboardError('No bridge acknowledgement. Open the forked Agent Remote Keyboard app; input was not retried.') from None
        if packet[3] == 0x81 and packet[5]:
            errors = {1: 'USB target or Bluetooth is disconnected.', 2: 'Paused. Press OK on the Flipper to resume.',
                      3: 'USB rejected input. Keys released; press OK on Flipper to resume.'}
            raise KeyboardError(errors.get(packet[5], 'Bridge rejected input.'))
        return packet

    async def status(self):
        async with self.lock:
            packet = await self.exchange(0x70)
        if packet[5] != 1: raise KeyboardError('Unsupported bridge protocol version.')
        flags = packet[4]
        state={'connected': True, 'device': self.address, 'usb': bool(flags & 1), 'local_usb':local_usb_target(),
               'bluetooth': bool(flags & 2), 'paused': bool(flags & 4), 'fault': bool(flags & 8)}
        if state != self._last_state:
            record('bridge.state',**state)
            self._last_state=state.copy()
        return state

    async def ensure_ready(self):
        state = await self.status()
        if not state['usb']: raise KeyboardError('Connect the Flipper USB cable to the target computer.')
        if state['paused'] or state['fault']: raise KeyboardError('Press OK on the Flipper to resume input.')
        return state

    async def release(self):
        self.stopping = True
        async with self.lock:
            await self.exchange(0x7f)
        record('keys.released')

    async def key(self, mods, key, down):
        if not (0 <= mods <= 255 and (key == 0 or 4 <= key <= 0xe7)):
            raise KeyboardError('Invalid keyboard event.')
        async with self.lock:
            await self.exchange(1 if down else 2, mods, key)
        if not self._typing and time.monotonic()-self._last_input_log >= 5:
            record('input.activity')
            self._last_input_log=time.monotonic()

    async def tap(self, mods, key):
        try:
            await self.key(mods,key,True)
            await asyncio.sleep(0.025)
        finally:
            await self.key(mods,key,False)

    async def type_text(self, text, allow_newlines=False):
        keys = text_keys(text.replace('\r\n','\n'), allow_newlines)
        text = None
        record('typing.started')
        self._typing=True
        try:
            await self.ensure_ready()
            self.stopping = False
            progress=0
            try:
                for sent,(mods,key) in enumerate(keys,1):
                    if self.stopping: raise KeyboardError('Typing stopped. Sent text was not retried.')
                    await self.tap(mods,key)
                    milestone=(sent*100//len(keys))//25*25
                    if milestone in (25,50,75) and milestone>progress:
                        record('typing.progress',progress=milestone);progress=milestone
            finally:
                await self.release()
        except BaseException as e:
            record('typing.failed',reason='cancelled' if isinstance(e,asyncio.CancelledError) else log_reason(e))
            raise
        else: record('typing.completed')
        finally:
            self._typing=False
            keys.clear()

    async def close(self):
        client, self.client = self.client, None
        if client:
            was_connected=bool(client.is_connected)
            with contextlib.suppress(Exception): await client.disconnect()
            if was_connected: record('connection.closed')
        self.address = None
        self._last_state = None

async def serve(remote, port, open_browser):
    from aiohttp import web
    token = secrets.token_urlsafe(32)
    page = Path(__file__).with_name('index.html').read_text().replace('__TOKEN__',token)
    busy = False
    @web.middleware
    async def guard(request, handler):
        # Bound to loopback, strict host and Origin, plus a per-run bearer token.
        if request.host != '127.0.0.1:'+str(port): raise web.HTTPForbidden()
        if request.method == 'POST':
            if request.headers.get('Origin') != 'http://127.0.0.1:'+str(port): raise web.HTTPForbidden()
            if not secrets.compare_digest(request.headers.get('X-Agent-Token',''),token): raise web.HTTPForbidden()
        response = await handler(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'"
        return response
    async def index(request): return web.Response(text=page,content_type='text/html')
    async def api(request):
        nonlocal busy
        data = await request.json()
        action = data.get('action')
        tracked=action in ('scan','connect','disconnect','text','tap')
        if tracked: record('command.started',command=action)
        if busy and action != 'release':
            record('command.failed',command=action,reason='rejected')
            data.clear()
            return web.json_response({'error':'Typing in progress. Use Stop to interrupt.'},status=409)
        try:
            if action == 'preferences':
                result=preferences(data.get('value'))
                if data.get('value') is not None: record('preferences.saved')
            elif action == 'session':
                result={'device':saved_device(),'preferences':preferences(),'connected':False}
                if remote.client and remote.client.is_connected: result.update(await remote.status())
            elif action == 'scan': result = await scan()
            elif action == 'connect':
                result = await remote.connect(data.get('device'))
                save_device(remote.address)
            elif action == 'status': result = await remote.status()
            elif action == 'disconnect':
                try: await remote.release()
                finally: await remote.close()
                result={'connected':False}
            elif action == 'release': await remote.release();result={'ok':True}
            elif action == 'key': await remote.key(int(data['mods']),int(data['key']),bool(data['down']));result={'ok':True}
            elif action == 'tap':
                mods,key=chord(data['chord']);await remote.tap(mods,key);result={'ok':True}
            elif action == 'text':
                busy=True
                try: await remote.type_text(data.pop('text',''),bool(data.get('multiline')))
                finally: busy=False
                result={'ok':True}
            else: raise KeyboardError('Unknown action.')
            if tracked: record('command.completed',command=action)
            return web.json_response(result)
        except (KeyboardError, ValueError, KeyError) as e:
            record('command.failed',command=action,reason=log_reason(e))
            if action in ('key', 'tap', 'text'):
                with contextlib.suppress(Exception): await remote.release()
            return web.json_response({'error':str(e)},status=400)
        except Exception as e:
            record('command.failed',command=action,reason=log_reason(e))
            # Transport exception details can contain payload bytes. Never log them.
            with contextlib.suppress(Exception): await remote.release()
            return web.json_response({'error':transport_error(e)},status=503)
        finally: data.clear()
    app=web.Application(middlewares=[guard],client_max_size=65536)
    app.router.add_get('/',index);app.router.add_post('/api',api)
    runner=web.AppRunner(app,access_log=None);await runner.setup()
    site=web.TCPSite(runner,'127.0.0.1',port);await site.start()
    record('service.started')
    print('Agent Remote Keyboard: http://127.0.0.1:'+str(port),flush=True)
    if open_browser: webbrowser.open('http://127.0.0.1:'+str(port))
    try: await asyncio.Event().wait()
    finally:
        with contextlib.suppress(Exception): await remote.release()
        await remote.close();await runner.cleanup()
        record('service.stopped')

async def run(args):
    if args.command in ('logs','log'):
        if args.path: print(log_directory()/'activity.jsonl');return
        return await show_logs(args.lines,args.follow,args.json)
    remote=Remote()
    if args.command == 'app':
        native=Path.home()/'Applications/Agent Remote Keyboard.app'
        if sys.platform == 'darwin' and native.exists() and not args.no_open and not args.browser:
            subprocess.run(['open','-a',str(native)],check=True)
            return
        return await serve(remote,args.port,not args.no_open)
    if args.command == 'scan': print(json.dumps(await scan(args.timeout),indent=2));return
    if args.command == 'doctor':
        print(json.dumps({'python':sys.version.split()[0], 'saved_device':saved_device(),
            'pairing':'macOS prompts when accessing encrypted BLE. Open the bridge on Flipper first.',
            'layout':'USB target must use US keyboard layout for text/password paste.'},indent=2));return
    text = None
    if args.command == 'paste':
        text=subprocess.run(['pbpaste'],check=True,capture_output=True,text=True).stdout
    elif args.command == 'type': text=args.text if args.text is not None else sys.stdin.read(8193)
    if text is not None:
        text_keys(text.replace('\r\n','\n'),args.allow_newlines) # Validate before connecting or typing.
        if args.dry_run: print(json.dumps({'characters':len(text),'valid':True}));return
    try:
        state=await remote.connect(args.device)
        if args.command == 'pair': save_device(remote.address);print(json.dumps(state,indent=2))
        elif args.command == 'status': print(json.dumps(state,indent=2))
        elif args.command == 'release': await remote.release();print('Keys released.')
        elif args.command == 'key':
            await remote.ensure_ready();await remote.tap(*chord(args.chord));await remote.release();print('Key acknowledged.')
        else:
            await remote.type_text(text,args.allow_newlines);print('Text acknowledged by USB bridge.')
    finally:
        text=None
        with contextlib.suppress(Exception): await remote.release()
        await remote.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device',help='BLE address or macOS device UUID; defaults to paired device')
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('scan',help='Find nearby Flippers');p.add_argument('--timeout',type=float,default=10)
    p=sub.add_parser('logs',aliases=['log'],help='View CLI and app activity; no typed content is logged')
    p.add_argument('-f','--follow',action='store_true',help='Follow live activity, including log rotation')
    p.add_argument('-n','--lines',type=int,default=50,help='Recent entries to show (default 50)')
    p.add_argument('--json',action='store_true',help='Print JSON records for agent tooling')
    p.add_argument('--path',action='store_true',help='Print the log file path')
    for name in ['pair','status','release','doctor']: sub.add_parser(name)
    p=sub.add_parser('key',help='Tap a key or chord, e.g. cmd+c');p.add_argument('chord')
    for name in ['type','paste']:
        p=sub.add_parser(name,help='Type stdin/text' if name=='type' else 'Type the Mac clipboard without logging it')
        if name=='type':p.add_argument('--text',help='Non-secret text; use stdin or paste for passwords')
        p.add_argument('--allow-newlines',action='store_true');p.add_argument('--dry-run',action='store_true')
    p=sub.add_parser('app',help='Open the desktop keyboard');p.add_argument('--port',type=int,default=8767);p.add_argument('--no-open',action='store_true');p.add_argument('--browser',action='store_true',help='Use the optional browser controller instead of the native Mac app')
    args=parser.parse_args()
    watching=args.command in ('logs','log')
    if watching and args.lines < 0: parser.error('--lines must be zero or greater')
    configure_log('app' if args.command == 'app' and (args.no_open or args.browser) else 'cli')
    if not watching: record('command.started',command=args.command)
    try:
        asyncio.run(run(args))
        if not watching: record('command.completed',command=args.command)
    except KeyboardInterrupt:
        if not watching: record('command.failed',command=args.command,reason='cancelled')
    except BrokenPipeError: pass
    except KeyboardError as e:
        if not watching: record('command.failed',command=args.command,reason=log_reason(e))
        parser.exit(1,'Error: '+str(e)+'\n')
    except Exception as e:
        if not watching: record('command.failed',command=args.command,reason=log_reason(e))
        parser.exit(1,('Could not read the activity log.' if watching else transport_error(e))+'\n')
if __name__ == '__main__':main()
