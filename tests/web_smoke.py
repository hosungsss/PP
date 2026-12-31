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
import quick
quick.login_center.check=lambda name:('ok','ready')
quick.sessions.bind=lambda name:dict(cli=name,path='test',sha='a'*64)
calls=[]
def run(binding,name,text):
 calls.append((name,text))
 binding['_preview']('중간 답변')
 time.sleep(.8)
 return '완료 답변'
quick.sessions.run=run
ch=app.direct('GPT')
spin(.2)
ch.input.insert('1.0','test')
def login():
 ch.send_now()
 click(ch.web_window,'ChatGPT 로그인 후 질문 보내기')
login()
ch.web_window.destroy()
spin(.4)
assert not calls
login()
ch.input.insert('end',' change')
spin(.4)
assert not calls
ch.web_window.destroy()
login()
spin(.65)
assert any(x['text']=='중간 답변' for x in widgets(ch.w) if isinstance(x,tk.Label))
assert '중간 답변' not in str(ch.d)
spin(1)
assert ch.d['list'][-1]['targets'][0]['reply']=='완료 답변'
ch.input.insert('1.0','two')
ch.send_now()
spin(1.4)
assert calls==[('GPT','test change'),('GPT','two')] and not v.d['sent']
import components
installed=[]
opened=[]
components.LINUX=False
components.batch=lambda tools,emit:installed.extend(tools)
components.probe=lambda n:(True,'ok')
d.mb.askyesno=lambda *a,**kw:True
quick.login_center.start=lambda n:opened.append(n) or 'web'
def status(n):
 if not installed:return 'wait','Claude Code 설치 필요'
 if not opened:return 'wait','로그인 필요'
 return 'ok','ready'
quick.login_center.check=status
ch=app.direct('Claude')
spin(.2)
ch.input.insert('1.0','browser')
ch.send_now()
click(ch.web_window,'Claude 로그인 후 질문 보내기')
spin(5)
assert installed==['Claude Code'] and opened==['Claude']
assert calls[-1]==('Claude','browser') and len(calls)==3
ch=app.direct('GPT')
modes=[]
def staggered(b,n,t):
 modes.append(b['_fast'])
 if t=='slow':time.sleep(1.4)
 return 'answer '+t
quick.sessions.run=staggered
ch.input.insert('1.0','slow')
ch.send_now()
spin(.1)
click(ch.w,'속도 우선')
ch.input.insert('1.0','short')
ch.send_now()
spin(.5)
assert ch.d['list'][-1]['targets'][0]['reply']=='answer short'
assert 'reply' not in ch.d['list'][-2]['targets'][0]
spin(1.25)
assert ch.d['list'][-2]['targets'][0]['reply']=='answer slow'
assert modes==[True,False]
print('PASS out-of-order completion, room speed toggle')
assert not errors
print('PASS targeted install, login polling, exactly once')
print('PASS web direct, cancel, draft guard, live preview, final, second Enter')
root.destroy()
