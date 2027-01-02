"""Import the desktop client in a frozen process, without opening a user vault."""
from pathlib import Path
import sys
import desktop
import monitor
from secure import new_id,valid
from PIL import Image

if __name__=='__main__':
    root=Path(sys._MEIPASS)
    with Image.open(root/'rabbit.png') as icon:
        icon.verify()
    if not (root/'glyphs').is_dir() or not callable(desktop.run_app) or len(monitor.NAMES)!=5 or not valid(new_id()):
        raise RuntimeError('Incomplete desktop bundle')
    print('PASS native desktop import and assets')
