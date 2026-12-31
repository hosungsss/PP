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
import webchat,sessions,monitor
from unittest.mock import patch
ch=app.direct('GPT')
g=d.room('group',['GPT','Claude'])
app.rooms.insert(0,g)
g['direct154']={'GPT':dict(cli='GPT',path='old-group',sha='old'),'Claude':dict(cli='Claude',path='claude',sha='claude')}
ch.d['web153']=dict(cli='GPT',path='new-direct',sha='new')
with patch.object(webchat.mb,'askyesno',return_value=True),patch.object(webchat,'one') as submit:
 monitor.trial(app,'GPT',ch.w)
 assert submit.call_args.args[3]['path']=='new-direct'
 print('trial direct window',submit.call_args.args[0] is ch,'selected path',submit.call_args.args[3]['path'])
group=app.open(g)
group.once160={'GPT':{'level':'high'},'Claude':{'level':'max'}}
with patch.object(webchat.mb,'askyesno',return_value=True),patch.object(sessions,'run',return_value='success') as run:
 webchat.retry(group,'GPT','repeat')
 spin(.75)
 assert group.once160=={'Claude':{'level':'max'}}
 print('group retry requests',run.call_count,'next overrides left',group.once160)
with patch.object(webchat.mb,'askyesno',return_value=True),patch.object(sessions,'run',side_effect=[sessions.AuthRequired('expired'),'success','success']) as dispatcher:
 ch.input.insert('1.0','same text')
 ch.send_now();spin(.9)
 print('restored',ch.input.get('1.0','end-1c'))
 webchat.retry(ch,'GPT','same text');spin(.9)
 print('after successful retry',ch.d['list'][-1]['targets'][0].get('reply'),'draft',repr(ch.input.get('1.0','end-1c')))
 ch.send_now();spin(.8)
 assert dispatcher.call_count==2 and not ch.input.get('1.0','end-1c')
 print('total worker calls',dispatcher.call_count)
print('callbacks',errors)
assert not errors
assert monitor.stats(app)['GPT']['directCompleted']==3
root.destroy()
