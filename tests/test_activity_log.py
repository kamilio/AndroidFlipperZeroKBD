import asyncio
from contextlib import redirect_stdout, redirect_stderr
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'desktop'))
import activity_log as activity
spec=importlib.util.spec_from_file_location('log_keyboard',ROOT/'desktop/agent_keyboard.py')
k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)

class Activity(unittest.TestCase):
    def test_payloads_and_freeform_errors_cannot_enter_log(self):
        with tempfile.TemporaryDirectory() as folder:
            log=activity.ActivityLog(directory=folder)
            secret='NeverPersist-Password!9'
            log.emit('command.failed',command='type',reason='transport',text=secret,
                     clipboard=secret,error=RuntimeError(secret),keycode=4,mods=2,device=secret,token=secret)
            log.emit('command.failed',command=secret,reason=secret,stage=secret,progress=secret)
            log.emit(secret,text=secret)
            raw=log.path.read_text()
            self.assertNotIn(secret,raw)
            self.assertNotIn('keycode',raw)
            self.assertEqual(len(raw.splitlines()),2)
            self.assertEqual(log.path.stat().st_mode & 0o777,0o600)
            self.assertEqual(log.directory.stat().st_mode & 0o777,0o700)
            self.assertIn('reason=transport',activity.render(raw.splitlines()[0]))

    def test_rotation_is_bounded_and_reader_keeps_following(self):
        with tempfile.TemporaryDirectory() as folder:
            log=activity.ActivityLog(directory=folder,max_bytes=350,backups=3)
            reader=activity.TailReader(log.path)
            self.assertEqual(reader.recent(0),[])
            seen=[]
            try:
                for i in range(25):
                    log.emit('scan.completed',devices=i)
                    seen.extend(json.loads(row)['devices'] for row in reader.read())
            finally:reader.close()
            self.assertEqual(seen,list(range(25)))
            self.assertLessEqual(len(list(Path(folder).glob('activity.jsonl*'))),5) # current + 3 backups + lock
            self.assertFalse(Path(str(log.path)+'.4').exists())

    def test_concurrent_cli_and_app_writers_do_not_interleave_json(self):
        with tempfile.TemporaryDirectory() as folder:
            script="import sys;from activity_log import ActivityLog;log=ActivityLog(directory=sys.argv[1]);[log.emit('scan.completed',devices=i) for i in range(40)]"
            processes=[subprocess.Popen([sys.executable,'-c',script,folder],env={**os.environ,'PYTHONPATH':str(ROOT/'desktop')}) for _ in range(3)]
            for process in processes:self.assertEqual(process.wait(timeout=10),0)
            entries=[json.loads(row) for row in (Path(folder)/'activity.jsonl').read_text().splitlines()]
            self.assertEqual(len(entries),120)
            self.assertEqual(len({e['session'] for e in entries}),3)

    def test_unwritable_log_does_not_fail_keyboard_operation(self):
        log=activity.ActivityLog()
        with patch.object(log,'prepare',side_effect=OSError('sensitive error')),redirect_stderr(io.StringIO()) as output:
            log.emit('keys.released');log.emit('keys.released')
        self.assertEqual(output.getvalue().count('Activity log unavailable'),1)
        self.assertNotIn('sensitive',output.getvalue())

    def test_logs_command_does_not_open_bluetooth(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'AGENT_KEYBOARD_LOG_DIR':folder}):
            activity.ActivityLog(directory=folder).emit('service.started')
            args=type('Args',(),dict(command='logs',path=False,lines=50,follow=False,json=False))()
            with patch.object(k,'Remote',side_effect=AssertionError('must not create Bluetooth client')),redirect_stdout(io.StringIO()) as output:
                asyncio.run(k.run(args))
            self.assertIn('Desktop service started',output.getvalue())

class TypingActivity(unittest.IsolatedAsyncioTestCase):
    async def test_real_typing_path_only_logs_progress_not_text_or_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            log=activity.ActivityLog(directory=folder)
            remote=k.Remote()
            async def ready():pass
            async def tap(mod,key):pass
            async def release():pass
            remote.ensure_ready=ready;remote.tap=tap;remote.release=release
            with patch.object(k,'record',log.emit):
                await remote.type_text('Private-Example!9')
            raw=log.path.read_text()
            self.assertNotIn('Private-Example!9',raw)
            events=[json.loads(row)['event'] for row in raw.splitlines()]
            self.assertEqual(events[0],'typing.started');self.assertEqual(events[-1],'typing.completed')
            self.assertIn('typing.progress',events)

    async def test_failed_typing_never_logs_transport_payload(self):
        with tempfile.TemporaryDirectory() as folder:
            log=activity.ActivityLog(directory=folder)
            remote=k.Remote()
            async def ready():pass
            async def tap(mod,key):raise RuntimeError('transport bytes: Private-Example!9')
            async def release():pass
            remote.ensure_ready=ready;remote.tap=tap;remote.release=release
            with patch.object(k,'record',log.emit),self.assertRaises(RuntimeError):
                await remote.type_text('Private-Example!9')
            raw=log.path.read_text()
            self.assertNotIn('Private-Example!9',raw)
            self.assertNotIn('transport bytes',raw)
            self.assertEqual(json.loads(raw.splitlines()[-1])['reason'],'transport')
