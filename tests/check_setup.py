import sys,os,tempfile,types
from pathlib import Path
from unittest.mock import patch
folder=tempfile.TemporaryDirectory()
home=Path(folder.name)
for name in ("HOME","USERPROFILE","CODEX_HOME","APPDATA","LOCALAPPDATA"):
 os.environ[name]=str(home/name)
os.environ["CODEX_HOME"]=str(home/".codex")
os.environ["USERPROFILE"]=os.environ["HOME"]=str(home)
assert Path.home()==home
import desktop as d,secure
from desktop import *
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
import components as c,time
c.LINUX=False  # exercise WinGet callbacks using the mocks below
ready={'Codex CLI','GitHub CLI','Google Drive'};calls=[]
def setup(n):
 calls.append(n)
 if n=='Claude Code' and calls.count(n)==1:raise RuntimeError('retry')
 ready.add(n)
def wait():
 end=time.time()+6
 while app.installing:
  root.update();time.sleep(.02);assert time.time()<end
 assert not errors
with patch.object(c,'probe',lambda n:(n in ready,'test')),patch.object(c,'install',setup),patch.object(c.login_center,'check',lambda a:(True,'ok')),patch.object(c.mb,'askyesno',return_value=True):
 c.show(app);wait()
 win=app.installer
 def click(t):next(w for w in win.winfo_children() if isinstance(w,tk.Button) and w['text']==t).invoke()
 enterprise=next(child for box in win.winfo_children() for row in box.winfo_children() for child in row.winfo_children() if isinstance(child,tk.Checkbutton) and child['text'].startswith('Gemini CLI'))
 assert not win.getboolean(win.getvar(enterprise['variable']))
 enterprise.invoke()
 click('선택한 항목 일괄 설치');wait()
 assert calls==['Node.js','Claude Code','Claude Code','Gemini CLI'],calls
 click('다시 진단');wait()
 assert any(isinstance(w,tk.Label) and '미준비 0개' in w['text'] for w in win.winfo_children())
 print('PASS detection selection retry progress recheck')
with patch.object(c,'MAC',True),patch.object(c,'BASE',home),patch.object(c,'probe',lambda n:(n=='Node.js','')),patch.object(c,'call',lambda a,b,tmp:(tmp/'node_modules').mkdir()):
 p=home/'gemini-runtime';(p/'node_modules').mkdir(parents=True)
 for f in ('package.json','package-lock.json','node_modules/old'):(p/f).touch()
 try:c.install('Gemini CLI')
 except RuntimeError:pass
 else:raise AssertionError
 assert (p/'node_modules/old').exists()
 print('PASS Gemini rollback')
root.destroy()
