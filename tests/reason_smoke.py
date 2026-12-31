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
import reason160 as rr
from tkinter import ttk
rm=d.room('Trial',list(rr.NAMES))
rm['direct154']={n:dict(cli=n,path='test',sha='x') for n in rr.NAMES}
rm['direct154']['Gemini']['model156']='gemini-trial'
app.rooms.append(rm)
ch=app.open(rm)
rr.discover=lambda n,b:{'':rr.LEVELS,'gemini-trial':rr.LEVELS} if n=='Gemini' else dict({'gpt-demo':('auto','low','high')}) if n=='GPT' else {}
calls={}
def run(b,n,t):
 calls[n,t]=b['_level']
 time.sleep(.45)
 return 'response '+n
d.sessions.run=run
def set_profile(p,once):
 click(ch.w,'추론 설정')
 spin(.3)
 w=ch.reason_window
 combo=[x for x in widgets(w) if isinstance(x,ttk.Combobox)]
 assert len(combo)==7
 combo[0].set(p)
 combo[0].event_generate('<<ComboboxSelected>>')
 spin(.1)
 if not once:
  combo[1].set('gpt-demo')
  combo[1].event_generate('<<ComboboxSelected>>')
  spin(.1)
  assert combo[2].get()=='높음'
 click(w,'다음 질문 한 번만 적용' if once else '이 방에 저장')
set_profile('교차 검증',False)
assert rm['reason160']['Claude']['level']=='max'
set_profile('초고속',True)
ch.send_now()
assert ch.once160
ch.input.insert('1.0','one')
ch.send_now()
assert ch.once160 is None
click(ch.w,'응답 중지')
spin(.9)
rows=rm['list'][-1]['targets']
assert sum(bool(r.get('reply')) for r in rows)==2 and rows[0]['failure']=='사용자 중지',rows
ch.input.insert('1.0','two')
ch.send_now()
spin(.9)
assert [calls[n,'one'] for n in rr.NAMES]==['low']*3
assert [calls[n,'two'] for n in rr.NAMES]==['high','max','high']
assert rm['list'][-1]['targets'][0]['model160']=='gpt-demo'
assert not errors
print('PASS model list, level bounds, persistent and single-use presets, independent stop')
root.destroy()
