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
from desktop import Vault,tk,App,mb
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
app.job=lambda *a,**kw:False
import quick
quick.login_center.check=lambda name:('ok','ready')
quick.sessions.bind=lambda name:dict(cli=name,path='test',sha='a'*64)
v.d['route']=dict(type='GitHub',repo='demo/test',repo_id=123)
rm=d.room('Test',d.AGENTS)
app.rooms.append(rm)
ch=app.open(rm)
ch.input.insert('1.0','first question')
quick.show(ch)
w=ch.quick_window
spin(.45)
boxes=[x for x in widgets(w) if isinstance(x,tk.Checkbutton)]
assert len(boxes)==5
for b in boxes:b.invoke()
mb.askyesno=lambda *a,**k:False
click(w,'연결하고 질문 보내기')
assert not v.d['sent']
mb.askyesno=lambda *a,**k:True
click(w,'연결하고 질문 보내기')
if w.winfo_exists():print([x['text'] for x in widgets(w) if isinstance(x,tk.Label)])
assert len(v.d['sent'])==5
ch.input.insert('1.0','second question')
ch.send_now()
assert len(v.d['sent'])==10
assert all('first question' not in r['packet'] for r in list(v.d['sent'].values())[5:] if r.get('plain'))
app.mail['피클']=False
ch.input.insert('1.0','third')
ch.send_now()
assert len(v.d['sent'])==10 and ch.input.get('1.0','end-1c')=='third'
assert not errors
print('PASS quick')
root.destroy()
