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
root=tk.Tk()
app=App(root,v)
ch=app.direct('GPT')
import performance250 as perf
from tkinter.scrolledtext import ScrolledText
ch.d['list']=[dict(at=d.now(),task=f'질문 {i}',targets=[dict(id=secure.new_id(),agent='GPT',reply=f'답변 {i}')]) for i in range(34)]
app.save()
perf.viewer(app,root)
root.update()
def recurse(w):
 for child in w.winfo_children():
  yield child
  yield from recurse(child)
box=next(x for x in recurse(root) if isinstance(x,ScrolledText))
more=next(x for x in recurse(root) if isinstance(x,tk.Button) and x['text']=='다음 16건')
assert '답변 33' in box.get('1.0','end') and '답변 17' not in box.get('1.0','end')
more.invoke()
assert '답변 17' in box.get('1.0','end')
more.invoke()
assert '답변 0' in box.get('1.0','end')
app.h['daily250']=True
perf.maintain(app,False)
assert len(list((home/'update-backups').glob('daily-*.vault')))==1
print('PASS DB viewer pages and daily backup')
root.destroy()
v.close()
