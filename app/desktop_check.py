"""Run every required check without opening a personal profile."""
import sys,tempfile,os,traceback
from pathlib import Path

def check(report):
    report('01 runtime')
    if sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:raise RuntimeError('x64 runtime required')
    report('02 compile')
    root=Path(__file__).resolve().parent
    for p in sorted(root.glob('*.py')):
        compile(p.read_bytes(),p.name,'exec')
    report('03 import')
    import tkinter, desktop,relay,start,approval,gemini_agent,relay_mcp,link_clients
    import updater,workbench,components,login_center,sessions,automatic,rabbit_tray,win32gui,win32api,win32con
    import keyring.backends.Windows,win32cred,cryptography,nacl
    import selfcheck
    report('04 display')
    window=tkinter.Tk()
    try:
        window.withdraw()
        window.update_idletasks()
    finally:window.destroy()
    report('05 key store and encrypted round trip')
    selfcheck.check()
    report('06 PASS')

if __name__=='__main__':
    log=Path(os.environ.get('TEMP') or tempfile.gettempdir())/'PpalliPpalli-250-check.log'
    stage=1
    def report(message):
        global stage
        stage=int(message[:2])
        print(message,flush=True)
        try:
            with log.open('w' if stage==1 else 'a',encoding='utf8') as f:f.write(message+'\n')
        except OSError:pass
    try:check(report)
    except Exception as ex:
        entry=traceback.extract_tb(ex.__traceback__)[-1]
        file=Path(getattr(ex,'filename',None) or entry.filename).name
        line=getattr(ex,'lineno',None) or entry.lineno
        report(f'{stage:02d} FAIL {type(ex).__name__} {file} line {line} winerror={getattr(ex,"winerror",None)}')
        sys.exit(stage)
