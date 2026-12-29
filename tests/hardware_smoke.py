"""Opt-in live BLE→USB test. Requires Flipper USB connected to this Mac.

Run with .venv/bin/python tests/hardware_smoke.py [--via-app]. The native target
must first be compiled from HidTarget.swift to dist/HidTarget. Sends only the
fixed harmless sample; stops if the scratch window loses focus.
"""
import argparse
import asyncio
from contextlib import suppress
from pathlib import Path
import re
import subprocess
import sys
from AppKit import NSWorkspace
from aiohttp import ClientSession, ClientConnectorError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'desktop'))
from agent_keyboard import Remote, KeyboardError
SAMPLE = 'Agent keyboard test: ' + ''.join(chr(i) for i in range(32,127))

async def test(connect, type_text, release, close):
    target = task = None
    try:
        state = await connect()
        if not state.get('local_usb'):
            raise KeyboardError('Connect the Flipper USB cable to this Mac for this test.')
        print('Connected to local USB test target', flush=True)
        (ROOT / 'dist/hardware-output.txt').write_text('')
        target = subprocess.Popen([str(ROOT / 'dist/HidTarget'), str(ROOT)])
        await asyncio.sleep(1)
        def focused():
            return NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier() == target.pid
        if not focused(): raise KeyboardError('Scratch window is not focused; nothing typed.')
        task = asyncio.create_task(type_text(SAMPLE))
        while not task.done():
            await asyncio.sleep(0.025)
            if target.poll() is None and not focused():
                await release()
                raise KeyboardError('Scratch window lost focus; input stopped.')
        await task
        if (ROOT / 'dist/hardware-output.txt').read_text() != SAMPLE:
            raise KeyboardError('Received USB text did not match the fixed test sample.')
        print('PASS exact BLE-to-USB text including all 95 printable ASCII characters', flush=True)
    finally:
        with suppress(Exception): await release()
        if task and not task.done():
            with suppress(Exception): await asyncio.wait_for(task,5)
        with suppress(Exception): await close()
        if target and target.poll() is None: target.terminate()

async def main(via_app):
    if not via_app:
        remote = Remote()
        await test(remote.connect,remote.type_text,remote.release,remote.close)
        return
    async with ClientSession() as session:
        for attempt in range(30):
            try:
                async with session.get('http://127.0.0.1:8767/') as response:
                    page = await response.text()
                break
            except ClientConnectorError:
                if attempt == 29: raise KeyboardError('Open the Mac app before using --via-app.')
                await asyncio.sleep(0.2)
        token = re.search("const token='([^']+)'",page).group(1)
        headers = {'Origin':'http://127.0.0.1:8767','X-Agent-Token':token}
        async def api(action,**data):
            async with session.post('http://127.0.0.1:8767/api',json=dict(action=action,**data),headers=headers) as response:
                result = await response.json()
                if response.status != 200: raise KeyboardError(result.get('error','Local API failed'))
                return result
        await test(lambda:api('connect'),lambda text:api('text',text=text,multiline=False),
                   lambda:api('release'),lambda:api('disconnect'))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--via-app',action='store_true')
    args = parser.parse_args()
    asyncio.run(main(args.via_app))
