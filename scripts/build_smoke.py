"""Build and inspect a native test executable. No personal profile or provider calls."""
from pathlib import Path
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
app=root/'app'
assets=['glyphs','gemini-runtime','NOTICE.txt','SECURITY.md','Rabbit.ico']
assets.extend(p.name for p in sorted(app.glob('*.png')))
args=[sys.executable,'-m','PyInstaller','--clean','--noconfirm','--onedir',
      '--name','PPCheck','--paths',str(app),'--collect-data','tkinterdnd2',
      '--collect-submodules','keyring.backends','--exclude-module','pytest']
for name in assets:
    dest=name if (app/name).is_dir() else '.'
    args+=['--add-data',str(app/name)+':'+dest]
subprocess.run(args+['scripts/native_check.py'],cwd=root,check=True,timeout=720)
binary=root/'dist'/'PPCheck'/('PPCheck.exe' if sys.platform=='win32' else 'PPCheck')
subprocess.run([str(binary)],cwd=root,check=True,timeout=60)
