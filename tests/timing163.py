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
from unittest.mock import patch
import monitor,sessions,login_center
ch=app.direct('GPT')
def reply(binding,name,text):
 time.sleep(.12)
 binding['_preview']('mock')
 time.sleep(.25)
 return 'mock reply'
with patch.object(login_center,'check',return_value=('ok','ready')),patch.object(sessions,'bind',return_value=dict(cli='GPT',path='fake',sha='test')),patch.object(sessions,'run',reply):
 for i in range(5):
  ch.d.pop('web153',None)
  ch.input.insert('1.0',f'probe {i}')
  ch.send_now()
  click(ch.web_window,'ChatGPT 로그인 후 질문 보내기')
  spin(1.4)
  t=ch.d['list'][-1]['targets'][0]
  assert t['reply']=='mock reply' and t['connect163']>=t['first155']
  print('connect-to-preview / worker-to-preview / worker-end',t['connect163'],t['first155'],t['elapsed155'])
 row=monitor.stats(app)['GPT']
 print(row)
 assert row['connectSamples']==5 and row['successPct']==100 and not errors
root.destroy()
