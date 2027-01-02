"""Build unsigned test packages on isolated native CI runners from tracked files."""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'build'/'preview'
VERSION='2.5.1'


def run(*args,**kwargs):
    subprocess.run(args,check=True,**kwargs)


def sources(dest):
    names=subprocess.check_output(['git','ls-files','-z','app'],cwd=ROOT).decode().split('\0')
    for name in filter(None,names):
        src=ROOT/name
        if src.is_symlink() or not src.is_file():raise ValueError(name)
        target=dest/src.relative_to(ROOT/'app')
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(src,target)


def windows():
    stage=OUT/'windows'
    app=stage/'app'
    sources(app)
    for name in ('soak210.py','soak200.py','endurance251.py'):
        shutil.copy2(ROOT/'tests'/name,app/name)
    (app/'Run-72h.cmd').write_text('@echo off\n"%~dp0runtime\\python.exe" -B -E -s -X utf8 "%~dp0endurance251.py" 259200\npause\n',encoding='ascii')
    shutil.copy2(ROOT/'release.nsi',stage)
    (stage/'build').mkdir()
    runtime=app/'runtime'
    runtime.mkdir()
    base=Path(sys.base_prefix)
    for name in ['python.exe','pythonw.exe','LICENSE.txt']:
        shutil.copy2(base/name,runtime)
    for dll in base.glob('*.dll'):shutil.copy2(dll,runtime)
    for folder in ('DLLs','Lib','tcl'):
        shutil.copytree(base/folder,runtime/folder,ignore=shutil.ignore_patterns('site-packages','__pycache__','*.pyc','test','tests','idlelib'))
    run(sys.executable,'-m','pip','install','--only-binary=:all:','--no-compile','--target',runtime/'Lib/site-packages',
        'cryptography','PyNaCl','mcp==1.29.0','keyring','filelock','pillow','tkinterdnd2','pypdf','pywin32')
    for name in ('gh','rclone'):
        exe=Path(shutil.which(name))
        if name=='rclone':
            # Chocolatey's bin/rclone.exe is a relative-path shim, not a portable binary.
            candidates=list(Path('C:/ProgramData/chocolatey/lib').glob('rclone*/tools/**/rclone.exe'))
            if len(candidates)!=1:raise RuntimeError('Expected one Chocolatey rclone payload')
            exe=candidates[0]
        shutil.copy2(exe,app/(name+'.exe'))
        run(app/(name+'.exe'),'version' if name=='rclone' else '--version')
    (stage/'rabbit.rc').write_text('1 ICON "app/Rabbit.ico"\n',encoding='ascii')
    run('windres','rabbit.rc','-O','coff','-o','rabbit.o',cwd=stage)
    run('gcc','-mwindows','-O2',ROOT/'launcher.c',stage/'rabbit.o','-o',app/'PpalliPpalli.exe')
    run(runtime/'python.exe','-B','-E','-s','-X','utf8','desktop_check.py',cwd=app)
    with (stage/'remove.nsh').open('w',encoding='utf-8-sig') as f:
        for item in sorted(app.rglob('*'),key=lambda p:-len(p.parts)):
            rel=str(item.relative_to(app)).replace('$','$$')
            op='RMDir' if item.is_dir() else 'Delete'
            print(f' {op} "$INSTDIR\\{rel}"',file=f)
    run('C:/Program Files (x86)/NSIS/makensis.exe','/V2','release.nsi',cwd=stage)
    return Path(shutil.copy2(next((stage/'build').glob('*.exe')),OUT))


def unix(mac):
    stage=OUT/('PpalliPpalli-Mac' if mac else 'PpalliPpalli-Linux')
    payload=stage/'payload'
    sources(payload)
    if mac:
        shutil.copy2(ROOT/'macOS/Install.command',stage)
        for arch in ('arm64','x86_64'):
            platform='macosx_14_0_'+arch
            run(sys.executable,'-m','pip','download','--only-binary=:all:','--platform',platform,'--dest',stage/platform,
                'cryptography','PyNaCl','mcp==1.29.0','keyring','filelock','pillow','tkinterdnd2','pypdf')
        run(sys.executable,'-m','pip','install','--no-compile','--target',payload,'pypdf')
    else:
        for f in ['requirements.txt','Install.sh','README.md']:shutil.copy2(ROOT/'linux'/f,stage)
        shutil.copy2(ROOT/'linux/Start.sh',payload)
    lines=[]
    for p in sorted(stage.rglob('*')):
        if not p.is_file():continue
        if p.suffix in ('.sh','.command'):p.chmod(0o755)
        lines.append(hashlib.sha256(p.read_bytes()).hexdigest()+'  ./'+p.relative_to(stage).as_posix())
    (stage/'SHA256SUMS').write_text('\n'.join(lines)+'\n',encoding='utf8')
    suffix='macOS' if mac else 'Linux-x86_64'
    return Path(shutil.make_archive(str(OUT/f'PpalliPpalli-{VERSION}-{suffix}'),'zip' if mac else 'gztar',OUT,stage.name))


if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=False)
    asset=windows() if sys.platform=='win32' else unix(sys.platform=='darwin')
    print('SHA256',hashlib.sha256(asset.read_bytes()).hexdigest(),asset.name)
