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
import webchat,sessions,monitor
from unittest.mock import patch
ch=app.direct('GPT')
g=d.room('group',['GPT','Claude'])
app.rooms.insert(0,g)
g['direct154']={'GPT':dict(cli='GPT',path='old-group',sha='old'),'Claude':dict(cli='Claude',path='claude',sha='claude')}
ch.d['web153']=dict(cli='GPT',path='new-direct',sha='new')
with patch.object(webchat.mb,'askyesno',return_value=True),patch.object(webchat,'one') as submit:
 monitor.trial(app,'GPT',ch.w)
 assert submit.call_args.args[3]['path']=='new-direct'
 print('trial direct window',submit.call_args.args[0] is ch,'selected path',submit.call_args.args[3]['path'])
group=app.open(g)
import threading
gate=threading.Event()
pair=threading.Barrier(2,timeout=5)
def fake_run(binding,name,text):
 pair.wait()
 for i in range(200):binding['_preview'](f'{name} partial {i}')
 assert gate.wait(5)
 return name+' final'
with patch.object(sessions,'run',side_effect=fake_run) as run:
 group.input.insert('1.0','parallel')
 webchat.send(group)
 spin(.6)
 rows=g['list'][-1]['targets']
 assert len(rows)==2 and run.call_count==2
 for row in rows:
  assert app.visible240[row['id']]['text']==row['agent']+' partial 199'
  assert 'paint240' in row
 group.render()
 spin(.2)
 gate.set()
 spin(.6)
 assert not errors and not app.previews and not app.visible240
 assert all(r['reply']==r['agent']+' final' and r['dispatch240']<=r['paint240'] for r in rows)
 for agent in ('GPT','Claude'):
  stats=monitor.stats(app)[agent]
  assert stats['displaySamples']==1 and stats['displayP95ms']>=0
 print('PASS parallel 400 updates, redraw, final and cleanup',[(r['agent'],r['paint240']) for r in rows])
root.destroy()
