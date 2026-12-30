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
import studio,connectors
a=Vault(home/'test/피클.vault',new='피클')
v.d['route']=dict(type='GitHub',repo='demo/test',repo_id=123)
connectors.pair(v,a)
app.prefs['피클']=True
ch=app.direct('피클')
ch.input.insert('1.0','예약 취소 테스트');ch.send()
rec=list(v.d['sent'].values())[-1]
assert rec['stage']=='post'
app.prefs['피클']=False
with patch.object(app,'job') as job:
 app.pump()
 assert not job.called,'disabled automatic send scheduled'
 assert rec['state'].endswith('취소') and 'packet' not in rec
 app.scan(True);assert not job.called
print('PASS revoked automatic post and scan exclusion')
ch.input.insert('1.0','승인한 질문');ch.send()
m=ch.d['list'][-1];r=m['targets'][0]
app.reserve(m,r)
with patch.object(app,'job') as job:
 app.pump();assert job.called
print('PASS individual approval preserved')
v.d['sent'][r['id']].update(stage=None,state='기록 완료')
with patch.object(app,'job',side_effect=lambda f,cb,**kw:cb(f())),patch.object(d,'Exchange') as ex,patch.object(d,'dispatch',return_value=[]) as dispatch_mock:
 app.scan(True)
 ex.assert_called_once_with(v.d['route'],readonly=True)
 snap=dispatch_mock.call_args.args[0].d
 assert set(snap['sent'])=={r['id']} and 'packet' not in snap['sent'][r['id']]
 assert not {'history','sign','audit'} & snap.keys()
print('PASS read-only minimal scan')
studio.show(ch)
def children(w):
 for widget in w.winfo_children():
  yield widget
  yield from children(widget)
title=next(x for x in children(ch.studio) if isinstance(x,tk.Entry) and x.get()=='새 연구 노트')
body=next(x for x in children(ch.studio) if isinstance(x,tk.Text))
assert ch.studio.allow_close()
with patch.object(mb,'askyesno',return_value=False) as ask:
 title.insert('end',' 수정')
 assert ch.close() is False and ch.w.winfo_exists()
 title.delete(len('새 연구 노트'),'end')
 body.insert('1.0','미저장')
 app.quit();assert root.winfo_exists() and ask.call_count==2
 assert body.get('1.0','end-1c')=='미저장'
print('PASS title and body guarded on parent closure')
assert not errors
root.destroy()
