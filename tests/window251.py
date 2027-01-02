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
from desktop import tk,App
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
import storage
path=home/'Owner.vault'
v=storage.open_owner(path)
import time
def spin():
 stop=time.monotonic()+.25
 while time.monotonic()<stop:root.update();time.sleep(.01)
root=tk.Tk()
app=App(root,v)
ch=app.direct('GPT')
ch.d['list']=[dict(at=d.now(),task=str(i),targets=[dict(id=secure.new_id(),agent='GPT',reply='ok')]) for i in range(800)]
app.save()
ch.close()
ch=app.direct('GPT')
spin()
assert len(ch.d['list'])==128
ch.page_msg=ch.d['list'][0]
ch.render()
spin()
ch.canvas.yview_moveto(0)
ch.canvas.event_generate('<MouseWheel>',delta=120)
spin()
assert len(ch.d['list'])==192 and ch.page_start==56,(len(ch.d['list']),ch.page_start)
assert ch.marks[0][0]['task']=='664'
ch.close()
v.close()
root.destroy()
v=storage.open_owner(path)
assert any(len(r['list'])==800 for r in v.d['history']['data'])
v.close()
print('PASS scroll into deferred SQLite rows, evict on close, reopen')
