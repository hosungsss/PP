"""Installed Windows runner. Never open the real Owner database or call an AI."""
import os
import sys
import json
import time
import subprocess
import uuid
from pathlib import Path
import soak210


def main():
    seconds=int(sys.argv[1]) if len(sys.argv)>1 else 259200
    if seconds not in (5,86400,259200):raise ValueError('duration')
    folder=Path(os.environ['LOCALAPPDATA'])/'PpalliPpalli-QA'/uuid.uuid4().hex
    folder.mkdir(parents=True)
    print('Results:',folder,flush=True)
    report=folder/'result.json'
    start=time.monotonic()
    status='FAILED'
    code=-1
    try:
        with (folder/'ui.log').open('x') as log:
            code=subprocess.call([sys.executable,'-B','-E','-s','-X','utf8',str(Path(__file__).with_name('soak210.py')),str(seconds)],cwd=folder,stdout=log,stderr=subprocess.STDOUT)
        entries=list(folder.glob('soak-*.jsonl'))
        raw=(folder/'ui.log').read_text(encoding='utf8',errors='replace')
        if code==0 and len(entries)==1 and soak210.check(entries[0])=='PASS' and f'PASS {seconds} seconds' in raw and (seconds<259200 or 'PASS 24h continuous UI' in raw):
            status='PASS'
    finally:
        report.write_text(json.dumps(dict(status=status,exit_code=code,seconds=seconds,elapsed=round(time.monotonic()-start,2)),indent=2),encoding='utf8')
        print(status,report)
    return int(status!='PASS')


if __name__=='__main__':sys.exit(main())
