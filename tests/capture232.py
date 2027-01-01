"""Optional screenshots of synthetic test windows only."""
import os

def capture(window,destination):
    if os.environ.get('PP_CAPTURE')!='1':
        return
    from PIL import ImageGrab
    window.update_idletasks()
    x,y=window.winfo_rootx(),window.winfo_rooty()
    box=x,y,x+window.winfo_width(),y+window.winfo_height()
    with ImageGrab.grab(bbox=box) as image:
        image.save(destination)
