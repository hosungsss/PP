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
import premium
ch=app.direct('GPT')
items=ch.d['list']
for n in range(67):
 items.append(dict(task=str(n),at=d.now(),targets=[dict(id=secure.new_id(),agent='GPT',reply='answer')]))
ch.render()
spin(.12)
assert ch.marks[-1][0] is items[-1] and not ch.clock_id
seen=set()
for step in range(5):
 assert len(ch.marks)<=16
 seen.update(int(m['task']) for m,b in ch.marks)
 if step<4:
  click(ch.w,'이전 메시지 보기')
  spin(.1)
assert seen==set(range(67))
for step in range(4):
 click(ch.w,'다음 메시지 보기')
 spin(.1)
assert ch.marks[-1][0] is items[-1]
ch.reset_search()
spin(.2)
ch.canvas.yview_moveto(0)
ch.canvas.event_generate('<MouseWheel>',delta=120)
spin(.25)
assert ch.page_start==43 and len(ch.marks)==16,ch.page_start
assert 0<ch.canvas.yview()[0]<1,ch.canvas.yview()
ch.canvas.yview_moveto(1)
ch.canvas.event_generate('<MouseWheel>',delta=-120)
spin(.25)
assert ch.page_start==51 and len(ch.marks)==16,ch.page_start
assert not errors
# Simulate input during the layout pause. One queued move must be applied.
ch.canvas.yview_moveto(0)
ch.frozen=True
ch.slide(-1)
assert ch.pending_edge==-1
ch.settle()
spin(.55)
assert ch.page_start==43 and ch.pending_edge is None
print('PASS bidirectional wheel, preserved anchor and bounded rows')
text='# 제목\n```\n1+1\n```\n|a|b|'
premium.reader(ch,text)
spin(.1)
box=next(x for x in widgets(ch.w) if isinstance(x,tk.Text) and x is not ch.input and x.get('1.0','end-1c')==text)
assert box.tag_ranges('code') and box.tag_ranges('table') and box.tag_ranges('heading')
assert not errors
print('PASS bounded history, navigation, idle timer and Markdown')
root.destroy()
