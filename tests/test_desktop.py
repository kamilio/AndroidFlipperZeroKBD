import asyncio
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import tempfile
import sys
sys.path.insert(0,str(Path(__file__).parents[1]/'desktop'))
spec=importlib.util.spec_from_file_location('keyboard',Path(__file__).parents[1]/'desktop/agent_keyboard.py')
k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)
class Layout(unittest.TestCase):
    def test_all_printable_ascii(self):
        self.assertEqual(len(k.text_keys(''.join(chr(i) for i in range(32,127)))),95)
        self.assertEqual(k.text_keys('Aa!@'),[(2,4),(0,4),(2,30),(2,31)])
    def test_reject_whole_paste(self):
        for text in ['abc\n','abc\t','abcé','abc😀','x'*8193]:
            with self.assertRaises(k.KeyboardError): k.text_keys(text)
    def test_chord(self):
        self.assertEqual(k.chord('cmd+shift+v'),(10,25))
        with self.assertRaises(k.KeyboardError): k.chord('meta+unknown')
class Preferences(unittest.TestCase):
    def test_shortcuts_normalize_and_persist(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(k,'PREFERENCES',Path(folder)/'preferences.json'):
            saved=k.preferences({'local_shortcuts':['Shift+Cmd+Tab','cmd+tab'],'target_modifier':'cmd'})
            self.assertEqual(saved['local_shortcuts'],['cmd+shift+tab','cmd+tab'])
            self.assertEqual(k.preferences(),saved)
            self.assertNotIn('text',saved)
    def test_reject_invalid_preferences(self):
        for value in [{'local_shortcuts':['cmd+oops']},{'local_shortcuts':'cmd+tab'},{'target_modifier':'invalid'}]:
            with self.assertRaises(k.KeyboardError):k.preferences(value)
class USBDetection(unittest.TestCase):
    def test_first_probe_before_two_seconds(self):
        with patch.object(k.sys,'platform','darwin'), patch.object(k.time,'monotonic',return_value=0.1), \
             patch.object(k,'_local_usb_cache',(float('-inf'),True)), \
             patch.object(k.subprocess,'run',return_value=SimpleNamespace(stdout=b'Agent Remote Keyboard')) as probe:
            self.assertTrue(k.local_usb_target())
            probe.assert_called_once()
    def test_probe_failure_keeps_capture_disabled(self):
        with patch.object(k.sys,'platform','darwin'), patch.object(k,'_local_usb_cache',(float('-inf'),True)), \
             patch.object(k.subprocess,'run',side_effect=OSError):
            self.assertTrue(k.local_usb_target())
class Behavior(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        patched=patch.object(k,'record');patched.start();self.addCleanup(patched.stop)
    async def test_validate_before_any_connection(self):
        remote=k.Remote()
        called=[]
        async def ready(): called.append('ready')
        remote.ensure_ready=ready
        with self.assertRaises(k.KeyboardError): await remote.type_text('good then é')
        self.assertEqual(called,[])
    async def test_failure_releases_and_does_not_retry(self):
        remote=k.Remote();calls=[]
        async def ready(): pass
        async def tap(mod,key): calls.append(key);raise k.KeyboardError('failed')
        async def release(): calls.append('release')
        remote.ensure_ready=ready;remote.tap=tap;remote.release=release
        with self.assertRaises(k.KeyboardError): await remote.type_text('abc')
        self.assertEqual(calls,[4,'release'])
    async def test_ambiguous_key_down_still_sends_key_up(self):
        remote=k.Remote();calls=[]
        async def key(mod,code,down):
            calls.append(down)
            if down: raise k.KeyboardError('ack lost')
        remote.key=key
        with self.assertRaises(k.KeyboardError): await remote.tap(0,4)
        self.assertEqual(calls,[True,False])
    async def test_stop_interrupts_long_paste(self):
        remote=k.Remote();calls=[]
        async def ready(): pass
        async def tap(mod,key): calls.append(key);remote.stopping=True
        async def release(): calls.append('release')
        remote.ensure_ready=ready;remote.tap=tap;remote.release=release
        with self.assertRaises(k.KeyboardError):await remote.type_text('abcd')
        self.assertEqual(calls,[4,'release'])
if __name__=='__main__':unittest.main()
