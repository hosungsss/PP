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
import time,subprocess
def spin(sec=.35):
 until=time.monotonic()+sec
 while time.monotonic()<until:root.update();time.sleep(.012)
 assert not errors
ch=app.direct('GPT');ch.w.geometry('500x650+90+70')
spin()
def buttons(w):
 for b in w.winfo_children():
  if isinstance(b,tk.Button):yield b
  yield from buttons(b)
def click(name):
 next(b for b in buttons(ch.w) if b['text']==name).invoke();spin()
premium.toggle(app);spin();assert root.night
print('PASS night')
r=dict(agent='GPT',id=new_id(),reply='첫 문장입니다. '+'설명입니다. '*155)
ch.d['list'].append(dict(task='질문',at=now(),targets=[r]))
ch.render();spin()
click('펼치기');assert r['id'] in ch.expanded
b=ch.bubbles[-1];b.tag_add('sel','1.0','1.3')
assert b.master.winfo_height()>100 and b.winfo_width()>50
with patch.object(ch,'copy') as copier:
 b.event_generate('<<Copy>>');root.update();copier.assert_called_once_with('첫 문')
click('접기');assert not ch.expanded
print('PASS fold and selection')
assert root.drops
print('PASS DND registered')
premium.preview(ch,'rabbit.png');spin()
pop=next(x for x in ch.w.winfo_children() if isinstance(x,tk.Toplevel) and hasattr(x,'photo'));assert pop.photo.width()>0;pop.destroy()
assert not v.d['sent']
print('PASS image local only')
ch.close();ch=app.direct('GPT');spin()
assert ch.w.winfo_width()==500 and ch.w.winfo_height()==650
premium.toggle(app);spin();assert not root.night
print('PASS geometry and day')
root.destroy()
