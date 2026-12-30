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
import monitor as mon,time,json
app.h['paused120']=True
with patch.object(mon.components,'probe',return_value=(True,'ready')),patch.object(mon.login_center,'check',return_value=('ok','ready')):
 mon.show(app)
 for i in range(18):root.update();time.sleep(.1)
 assert not errors
 w=app.monitor
 def walk(t):
  for item in t.winfo_children():
   yield item
   yield from walk(item)
 def press(name):
  next(x for x in walk(w) if isinstance(x,tk.Button) and x['text']==name).invoke()
 with patch.object(mon.filedialog,'asksaveasfilename',return_value=str(home/'report.json')):press('보고서 저장')
 assert len(json.loads((home/'report.json').read_text())['agents'])==5
 press('자동 처리 재개');assert not app.h['paused120']
 print('PASS monitor export and resume')
 app.mail['피클']=True
 v.d['route']={'type':'GitHub','repo':'example/test','repo_id':5}
 with patch.object(mon.mb,'askyesno',return_value=False):mon.trial(app,'피클',w)
 assert not v.d['sent']
 with patch.object(mon.mb,'askyesno',return_value=True),patch.object(mon.mb,'showinfo'):
  mon.trial(app,'피클',w);mon.trial(app,'피클',w)
 assert len(v.d['sent'])==1
 app.h['paused120']=True
 uid,s=next(iter(v.d['sent'].items()))
 v.d['used'][uid]=dict(received=s['at']+8,agent='피클',reply=s['test'],plain=True)
 app.apply_replies()
 row=mon.stats(app)['피클'];assert row['seconds']==8 and row['test']=='일치 · 미인증'
 print('PASS opt-in duplicate suppression match latency')
 ch=app.direct('피클');mon.archive(ch)
 (home/'test.md').write_text('preview')
 with patch.object(mon.filedialog,'askopenfilename',return_value=str(home/'test.md')):mon.attach(ch)
 assert 'preview' in ch.input.get('1.0','end')
 assert not errors
 print('PASS archive and document preview')
 root.destroy()
