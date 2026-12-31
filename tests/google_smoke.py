import os,tempfile
from pathlib import Path
folder=tempfile.TemporaryDirectory()
home=Path(folder.name)
for name in ("HOME","USERPROFILE","CODEX_HOME","APPDATA","LOCALAPPDATA"):
 os.environ[name]=str(home/name)
os.environ["CODEX_HOME"]=str(home/".codex")
os.environ["USERPROFILE"]=os.environ["HOME"]=str(home)
assert Path.home()==home
import desktop as d,secure
from desktop import Vault,tk,App
sounds=[]
d.notify=lambda v:sounds.append(1)
clip=['']
tk.Misc.clipboard_clear=lambda self:clip.__setitem__(0,'')
tk.Misc.clipboard_append=lambda self,x:clip.__setitem__(0,clip[0]+x)
tk.Misc.clipboard_get=lambda self:clip[0]

store={}
def fake(h,create=False):
 if create:store[h['account']]=os.urandom(32)
 return store[h['account']]
secure.device=fake
(home/'test').mkdir();v=Vault(home/'test/Owner.vault',new='Owner')
root=tk.Tk()
app=App(root,v)
errors=[]
def fail(t,e,tb):
 import traceback
 traceback.print_exception(t,e,tb);errors.append(e)
root.report_callback_exception=fail
root.update()
print('PASS main window',flush=True)
import time
def widgets(w):
 for child in w.winfo_children():
  yield child
  yield from widgets(child)
def click(w,text):
 next(x for x in widgets(w) if isinstance(x,tk.Button) and x['text']==text).invoke()
def spin(sec):
 stop=time.monotonic()+sec
 while time.monotonic()<stop:root.update();time.sleep(.012)
app.pump=lambda:None
import fast156,webchat
from unittest.mock import patch
fake=home/'agy'
fake.write_text("""#!/usr/bin/env python3
from pathlib import Path
import sys
state=Path(__file__).with_name('signed')
if sys.argv[1:]==['login','--status']:sys.exit(0 if state.exists() else 1)
if sys.argv[1:]==['login']:
 with state.open('x') as f:f.write('signed')
elif sys.argv[1:]==['models'] and state.exists():print('gemini-test-flash')
else:sys.exit(2)
""")
fake.chmod(0o700)
ch=app.direct('Gemini')
spin(.3)
webchat.connect(ch)
with patch.object(fast156,'agy',return_value=None),patch.object(fast156,'google_help') as help_page:
 click(ch.web_window,'Google · Gemini 로그인 후 시작')
 help_page.assert_called_once()
 assert not ch.d.get('web153')
with patch.object(fast156,'agy',return_value=fake):
 click(ch.web_window,'Google · Gemini 로그인 후 시작')
 until=time.monotonic()+7
 while not ch.d.get('web153') and time.monotonic()<until:spin(.15)
 assert ch.d['web153']['model156']=='gemini-test-flash'
 assert not ch.d['list'] and not errors
print('PASS Gemini missing, install without restart, button, login, status and model binding without sending')
root.destroy()
