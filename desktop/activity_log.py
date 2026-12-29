"""Private, bounded activity records. No input payloads or free-form error strings."""
import asyncio
from collections import deque
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import stat
import sys
import uuid

COMMANDS = {'pair','status','release','doctor','key','tap','type','text','paste','scan','app','connect','disconnect','preferences'}
EVENTS = {
    'command.started':'Command started', 'command.completed':'Command completed', 'command.failed':'Command failed',
    'service.started':'Desktop service started', 'service.stopped':'Desktop service stopped',
    'connection.started':'Connecting to Flipper', 'connection.stage':'Connection progress',
    'connection.ready':'Keyboard bridge connected', 'connection.failed':'Connection failed',
    'connection.closed':'Bluetooth disconnected', 'connection.lost':'Bluetooth connection lost',
    'bridge.state':'Target status changed', 'scan.started':'Scanning for Flippers', 'scan.completed':'Scan complete',
    'input.activity':'Keyboard input active (contents hidden)', 'keys.released':'Held keys released',
    'typing.started':'Typing started (contents hidden)', 'typing.progress':'Typing progress',
    'typing.completed':'Typing completed', 'typing.failed':'Typing stopped or failed; not retried',
    'preferences.saved':'Keyboard preferences saved',
}
REASONS = {'timeout','rejected','transport','cancelled','not_found','permission','setup'}
STAGES = {'connecting','subscribing','pairing','checking the bridge'}

def log_directory():
    if os.environ.get('AGENT_KEYBOARD_LOG_DIR'): return Path(os.environ['AGENT_KEYBOARD_LOG_DIR']).expanduser()
    return Path.home() / ('Library/Logs/AgentRemoteKeyboard' if sys.platform == 'darwin' else '.local/state/agent-remote-keyboard')

def safe_details(details):
    """Allowlisted metadata only; callers cannot accidentally persist text/keycodes."""
    safe = {}
    for name,value in details.items():
        if name == 'command' and isinstance(value,str) and value in COMMANDS: safe[name] = value
        elif name == 'stage' and isinstance(value,str) and value in STAGES: safe[name] = value
        elif name == 'reason' and isinstance(value,str) and value in REASONS: safe[name] = value
        elif name in ('usb','bluetooth','paused','fault','local_usb') and type(value) is bool: safe[name] = value
        elif name == 'progress' and type(value) is int and value in (25,50,75): safe[name] = value
        elif name == 'devices' and type(value) is int and 0 <= value <= 10000: safe[name] = value
    return safe

class ActivityLog:
    def __init__(self, source='cli', directory=None, max_bytes=2*1024*1024, backups=3):
        self.directory = Path(directory) if directory is not None else log_directory()
        self.path = self.directory / 'activity.jsonl'
        self.source = source if source in ('cli','app') else 'cli'
        self.session = uuid.uuid4().hex[:8]
        self.max_bytes, self.backups = max_bytes, backups
        self.warned = False

    def prepare(self):
        self.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.directory.chmod(0o700)

    def emit(self, event, **details):
        if event not in EVENTS: return
        entry = {'time':datetime.now(timezone.utc).isoformat(timespec='milliseconds'),
                 'source':self.source,'pid':os.getpid(),'session':self.session,'event':event,**safe_details(details)}
        line = (json.dumps(entry,separators=(',',':'))+'\n').encode()
        try:
            self.prepare()
            flags = os.O_CREAT | os.O_WRONLY | getattr(os,'O_NOFOLLOW',0) | os.O_NONBLOCK
            lock = os.open(str(self.path)+'.lock',flags,0o600)
            try:
                if not stat.S_ISREG(os.fstat(lock).st_mode): return
                os.fchmod(lock,0o600); fcntl.flock(lock,fcntl.LOCK_EX)
                if self.path.exists() and self.path.stat().st_size+len(line)>self.max_bytes:
                    for i in range(self.backups,0,-1):
                        old = self.path if i == 1 else Path(str(self.path)+'.'+str(i-1))
                        if old.exists(): old.replace(Path(str(self.path)+'.'+str(i)))
                fd = os.open(self.path,flags | os.O_APPEND,0o600)
                try:
                    if not stat.S_ISREG(os.fstat(fd).st_mode): return
                    os.fchmod(fd,0o600)
                    os.write(fd,line) # One append under a process-shared lock.
                finally: os.close(fd)
            finally: os.close(lock)
        except OSError:
            # Observability must never make key release or password typing fail.
            if not self.warned:
                print('Activity log unavailable; keyboard operation continues.',file=sys.stderr)
                self.warned = True

_log = None

def configure(source='cli'):
    global _log
    _log = ActivityLog(source)

def record(event, **details):
    global _log
    if _log is None: configure()
    _log.emit(event,**details)

def render(line, as_json=False):
    try:
        data = json.loads(line)
        if data.get('event') not in EVENTS: return None
        when = datetime.fromisoformat(data['time']).astimezone().strftime('%H:%M:%S')
        source = data['source'] if data.get('source') in ('cli','app') else '?'
        details = safe_details(data)
        if as_json:
            return json.dumps({k:data[k] for k in ('time','source','pid','session','event')} | details)
        fields = ' '.join(f'{key}={str(value).lower() if type(value) is bool else value}' for key,value in details.items())
        return f"{when}  {source:3}  {EVENTS[data['event']]}" + (' · '+fields if fields else '')
    except (ValueError,KeyError,TypeError,AttributeError): return None

class TailReader:
    """Read an existing descriptor to EOF before following a renamed log file."""
    def __init__(self, path):
        self.path, self.file, self.identity = Path(path), None, None
        self.pending = ''

    def open(self):
        try: file = self.path.open(encoding='utf8')
        except FileNotFoundError: return False
        self.file = file
        st = os.fstat(file.fileno()); self.identity = (st.st_dev,st.st_ino)
        return True

    def recent(self, lines):
        if not self.open(): return []
        if lines == 0: self.file.seek(0,os.SEEK_END); return []
        return list(deque(self.file,maxlen=lines))

    def read(self):
        if self.file is None and not self.open(): return []
        result = self.pending+self.file.read()
        try: st = self.path.stat()
        except FileNotFoundError: st = None
        if st and (st.st_dev,st.st_ino) != self.identity:
            self.file.close(); self.file = None
            if self.open(): result += self.file.read()
        elif st and st.st_size < self.file.tell():
            self.file.seek(0); result += self.file.read()
        chunks = result.split('\n'); self.pending = chunks.pop()
        return chunks

    def close(self):
        if self.file: self.file.close()

async def show_logs(lines=50, follow=False, as_json=False):
    directory = log_directory()
    directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    reader = TailReader(directory/'activity.jsonl')
    def output(rows):
        for row in rows:
            result = render(row,as_json)
            if result is not None: print(result,flush=True)
    try:
        output(reader.recent(lines))
        if follow:
            print('Following activity; Ctrl-C stops viewing. Typed content is never logged.',file=sys.stderr)
            while True:
                output(reader.read())
                await asyncio.sleep(0.2)
    finally: reader.close()
