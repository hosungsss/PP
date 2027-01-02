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
from unittest.mock import patch
path=home/'Owner.vault'
v=storage.open_owner(path)
root=tk.Tk()
app=App(root,v)
ch=app.direct('GPT')
ch.input.insert('1.0','실패 시험')
app.prefs['GPT']=True
def reserve(msg,row,**kwargs):
 v.d['sent'][row['id']]=dict(peer='GPT',stage='post',state='전송 대기')
def fail_save():
 assert len(v.d['sent'])==1
 raise OSError('disk full')
with patch.object(app,'reserve',side_effect=reserve) as queued,patch.object(app,'save',side_effect=fail_save) as save,patch.object(d.mb,'showerror'):
 ch.send()
assert queued.called and save.called and not v.d['sent']
assert ch.d['list']==[] and ch.input.get('1.0','end-1c')=='실패 시험'
app.save()
v.close()
v=storage.open_owner(path)
assert any(not r['list'] and r.get('draft')=='실패 시험' for r in v.d['history']['data'] if r.get('direct')=='GPT')
v.close()
root.destroy()
