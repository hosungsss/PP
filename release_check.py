"""Prepare checksums for reviewed Windows and macOS release artifacts."""
import hashlib,zipfile,sys
from pathlib import Path

def check(root):
    files=[root/'PpalliPpalli-Setup-1.3.3-x64.exe',root/'PpalliPpalli-1.3.3-macOS.zip']
    with files[0].open('rb') as f:
        if f.read(2)!=b'MZ':raise ValueError('invalid Windows executable')
    with zipfile.ZipFile(files[1]) as z:
        if z.testzip():raise ValueError('ZIP CRC')
        base='PpalliPpalli-Mac/'
        for cmd in ['Install.command','payload/Start.command','payload/Claude.command','payload/GPT.command','payload/Gemini.command']:
            if not (z.getinfo(base+cmd).external_attr>>16)&0o111:raise ValueError(cmd)
        for line in z.read(base+'SHA256SUMS').decode().splitlines():
            expected,name=line.split('  ./',1)
            if hashlib.sha256(z.read(base+name)).hexdigest()!=expected:raise ValueError(name)
    for f in files:
        with f.open('rb') as handle:print(hashlib.file_digest(handle,'sha256').hexdigest(),f.name,sep='  ')

if __name__=='__main__':check(Path(sys.argv[1]))
