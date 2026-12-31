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
import quick
quick.login_center.check=lambda name:('ok','ready')
quick.sessions.bind=lambda name:dict(cli=name,path='test',sha='a'*64)
v.d['route']=dict(type='GitHub',repo='demo/test',repo_id=123)
rm=d.room('Test',d.AGENTS)
app.rooms.append(rm)
ch=app.open(rm)
ch.input.insert('1.0','first question')
import automatic,base64,mailbox9
from types import SimpleNamespace
d.Exchange=automatic.Exchange=lambda spec,**kw:SimpleNamespace(remote=True,spec=spec)
files={}
def gh(url,payload=None,missing=False):
 if payload:
  assert url not in files
  files[url]=base64.b64decode(payload['content'])+b'group reply'
  return dict(content=dict(path=url.split('/contents/')[1]))
 raw=files[url]
 return dict(type='file',encoding='base64',size=len(raw),content=base64.b64encode(raw).decode())
mailbox9.gh_api=gh
calls=[]
def reply(b,name,text):
 calls.append(name)
 if name=='Claude' and text=='second':raise d.LinkError('테스트 인증 오류')
 b['_preview']('partial')
 return 'reply from '+name
quick.sessions.run=reply
spin(.2)
ch.send_now()
w=ch.hub154
spin(.5)
boxes=[x for x in widgets(w) if isinstance(x,tk.Checkbutton)]
assert len(boxes)==5
for box in boxes:box.invoke()
mb.askyesno=lambda *a,**kw:False
click(w,'선택한 AI에 질문 보내기')
assert not calls and not v.d['sent']
mb.askyesno=lambda *a,**kw:True
click(w,'선택한 AI에 질문 보내기')
spin(1.1)
assert sorted(calls)==['Claude','GPT','Gemini'],calls
for rec in v.d['sent'].values():rec['due']=0
spin(3)
app.nextscan=0
spin(2)
rows=rm['list'][0]['targets']
assert len(rows)==5 and all(r.get('reply') for r in rows),(rows,v.d['sent'])
assert all(0<=r['first155']<=r['elapsed155'] for r in rows if r.get('web'))
print('PASS 5 participants simulated replies via direct + git pump')
ch.input.insert('1.0','second')
ch.send_now()
spin(1)
rows={r['agent']:r for r in rm['list'][-1]['targets']}
assert rows['Claude']['failure'] and rows['GPT']['reply'] and rows['Gemini']['reply']
click(ch.w,'이 AI만 재질문')
spin(1)
assert calls.count('Claude')==3 and calls.count('GPT')==2 and calls.count('Gemini')==2
assert not errors
print('PASS isolated failure')
root.destroy()
