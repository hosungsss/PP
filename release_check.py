"""Verify the three preview packages and print the updater asset hashes."""
import hashlib
from pathlib import Path
import sys
import tarfile
import zipfile


def verify(files, commands, root):
    manifest = files.pop(root + '/SHA256SUMS').decode().splitlines()
    seen = set()
    for line in manifest:
        expected, name = line.split('  ./', 1)
        path = root + '/' + name
        if path in seen or hashlib.sha256(files[path]).hexdigest() != expected:
            raise ValueError(path)
        seen.add(path)
    if seen != files.keys() or not commands <= files.keys():
        raise ValueError('incomplete manifest')
    for src in Path(__file__).with_name('app').glob('*.py'):
        if files[root + '/payload/' + src.name] != src.read_bytes():
            raise ValueError(src.name)


def add(files, name, data, mode, root):
    if (not name.startswith(root + '/') or name in files or '\\' in name
            or set(name.split('/')) & {'', '.', '..'}):
        raise ValueError(name)
    if name.endswith(('.command', '.sh')) and not mode & 0o100:
        raise ValueError(name)
    files[name] = data


def check(root):
    assets = [root / 'PpalliPpalli-Setup-2.5.0-x64.exe',
              root / 'PpalliPpalli-2.5.0-macOS.zip',
              root / 'PpalliPpalli-2.5.0-Linux-x86_64.tar.gz']
    with assets[0].open('rb') as f:
        if f.read(2) != b'MZ':
            raise ValueError('invalid Windows executable')
        f.seek(60)
        f.seek(int.from_bytes(f.read(4), 'little'))
        if f.read(4) != b'PE\0\0':
            raise ValueError('PE header')
    mac = 'PpalliPpalli-Mac'
    files = {}
    with zipfile.ZipFile(assets[1]) as z:
        for item in z.infolist():
            if item.is_dir():
                continue
            mode = item.external_attr >> 16
            if mode & 0o170000 != 0o100000:
                raise ValueError(item.filename)
            add(files, item.filename, z.read(item), mode, mac)
    verify(files, {mac + '/Install.command', mac + '/payload/pypdf/__init__.py'} |
           {mac + '/payload/' + x + '.command' for x in ('Start','GPT','Claude','Gemini')}, mac)
    linux = 'PpalliPpalli-Linux'
    files = {}
    with tarfile.open(assets[2], 'r:gz') as t:
        for entry in t:
            if entry.isdir():
                continue
            if not entry.isfile():
                raise ValueError(entry.name)
            add(files, entry.name, t.extractfile(entry).read(), entry.mode, linux)
    verify(files, {linux + '/' + x for x in ('Install.sh','payload/Start.sh','requirements.txt')}, linux)
    for asset in sorted(assets):
        with asset.open('rb') as f:
            print(hashlib.file_digest(f, 'sha256').hexdigest(), asset.name, sep='  ')


if __name__ == '__main__':
    check(Path(sys.argv[1]))
