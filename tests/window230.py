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
import time
from unittest.mock import patch
def walk(w):
 for x in w.winfo_children():
  yield x
  yield from walk(x)
for i in range(120):
 ch.d['list'].append(dict(task='로그인',at=d.now(),targets=[dict(agent='GPT',id=secure.new_id(),reply='기록 확인')]))
wb.insight(ch)
wb.insight(ch)
for _ in range(100):
 root.update()
 if any('기록 확인' in x.get('1.0','end') for x in walk(root) if isinstance(x,tk.Text)):break
 time.sleep(.02)
else:raise AssertionError('background')
sel=next(x for x in walk(root) if isinstance(x,wb.ttk.Combobox) and '전체' in x['values'])
sel.current(1)
with patch.object(wb.mb,'askyesno',return_value=True):
 next(x for x in walk(root) if isinstance(x,tk.Button) and x['text']=='기억 초기화').invoke()
assert ch.d['cut230']['GPT']==120 and not wb.related(ch.d,'로그인')
for _ in range(35):root.update();time.sleep(.02)
assert not any(isinstance(x,wb.ttk.Combobox) and '전체' in x['values'] for x in walk(root))
assert not errors
print('PASS background cut')
root.destroy()
