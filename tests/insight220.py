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
import workbench as wb
ch=app.direct('GPT')
ch.input.insert('1.0','로그인')
ch.d['list'].append(dict(task='인증 장애',targets=[dict(agent='GPT',reply='기록 확인')]))
wb.insight(ch)
root.update()
def descendants(w):
 for item in w.winfo_children():
  yield item
  yield from descendants(item)
assert any('기록 확인' in x.get('1.0','end') for x in descendants(root) if isinstance(x,tk.Text))
assert ch.input.get('1.0','end-1c')=='로그인'
wb.insight(ch,dict(task='시간',targets=[dict(agent='GPT',reply='시간 30초'),dict(agent='Claude',reply='시간 20초')]))
root.update()
assert any('30초' in x.get('1.0','end') and '20초' in x.get('1.0','end') for x in descendants(root) if isinstance(x,tk.Text))
assert not errors
print('PASS local retrieval, preview, no automatic send')
root.destroy()
