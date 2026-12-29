#!/usr/bin/env python3
"""Build the native Mac window and optionally install app, CLI and skill."""
import argparse
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--install',action='store_true');args=p.parse_args()
app=root/'dist/Agent Remote Keyboard.app';contents=app/'Contents';macos=contents/'MacOS'
macos.mkdir(parents=True,exist_ok=True)
cache=root/'dist/module-cache';cache.mkdir(exist_ok=True)
subprocess.run(['swiftc','-module-cache-path',str(cache),str(root/'desktop/Launcher.swift'),'-o',str(macos/'AgentRemoteKeyboard'),'-framework','Cocoa','-framework','WebKit'],check=True)
info={'CFBundleExecutable':'AgentRemoteKeyboard','CFBundleIdentifier':'com.kamilio.agent-remote-keyboard',
      'CFBundleName':'Agent Remote Keyboard','CFBundleDisplayName':'Agent Remote Keyboard','CFBundlePackageType':'APPL',
      'CFBundleShortVersionString':'0.6.0','CFBundleVersion':'1','LSMinimumSystemVersion':'12.0',
      'NSBluetoothAlwaysUsageDescription':'Connect to your Flipper keyboard bridge over Bluetooth.',
      'NSAppTransportSecurity':{'NSAllowsLocalNetworking':True},'AgentRepository':str(root)}
(contents/'Info.plist').write_bytes(plistlib.dumps(info))
subprocess.run(['codesign','--force','--deep','--sign','-',str(app)],check=True)
print(app)
if args.install:
    target=Path.home()/'Applications'/app.name
    target.parent.mkdir(parents=True,exist_ok=True)
    # Never overwrite a signed executable in place: macOS can retain the old
    # inode's code-signing pages and SIGKILL the new binary even if codesign verifies.
    with tempfile.TemporaryDirectory(prefix='.agent-keyboard-install-',dir=target.parent) as stage:
        staged=Path(stage)/app.name
        shutil.copytree(app,staged)
        if target.exists(): target.rename(Path(stage)/'previous.app')
        staged.rename(target)
    binary=Path.home()/'.local/bin/agent-remote-keyboard';binary.parent.mkdir(parents=True,exist_ok=True)
    binary.write_text('#!/bin/sh\nexec '+shlex.quote(str(root/'agent-remote-keyboard'))+' "$@"\n');binary.chmod(0o755)
    skill=Path.home()/'.codex/skills/agent-remote-keyboard'
    shutil.copytree(root/'skills/agent-remote-keyboard',skill,dirs_exist_ok=True)
    print('Installed:',target,binary,skill,sep='\n')
