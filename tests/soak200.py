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
from desktop import tk,App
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
import storage
(home/'test').mkdir();v=storage.open_owner(home/'test/Owner.vault')
root=tk.Tk()
if os.name=='nt':
 import rabbit_tray
 rabbit_tray.Tray=lambda:None
app=App(root,v)
errors=[]
def fail(t,e,tb):
 import traceback
 traceback.print_exception(t,e,tb);errors.append(e)
root.report_callback_exception=fail
root.update()
print('PASS main window',flush=True)
import time
import monitor,sys,tracemalloc,gc
duration=int(sys.argv[1]) if len(sys.argv)>1 else 86400
assert 0<duration<=259200
tracemalloc.start()
ch=app.direct('GPT')
cpu_start=time.process_time()
started=time.monotonic()
i=0
last=time.time()
last_mono=started
checkpoint=False
pulse=Path(sys.argv[2]) if len(sys.argv)>2 else None
while time.monotonic()-started<duration:
 if i%10==0:
  ch.render()
  monitor.stats(app)
  if i%600==0:
   app.save()
   assert v.conn.execute('PRAGMA quick_check').fetchone()==('ok',)
 if i%300==0:
  gc.collect()
  if i:print('CPU seconds',round(time.process_time()-cpu_start,4),flush=True)
  assert not getattr(app,'visible240',None)
  if Path('/proc/self/status').is_file():
   print(next(line for line in Path('/proc/self/status').read_text().splitlines() if line.startswith('VmRSS:')),flush=True)
  print('elapsed_s current_peak_bytes',round(time.monotonic()-started,2),tracemalloc.get_traced_memory(),flush=True)
 root.update()
 current=time.time()
 mono=time.monotonic()
 if not 0<=current-last<=45 or mono-last_mono>45:raise TimeoutError('UI heartbeat interrupted')
 last=current
 last_mono=mono
 if pulse and i%50==0:pulse.touch()
 if not checkpoint and mono-started>=86400:
  checkpoint=True
  print('PASS 24h continuous UI',i,flush=True)
 assert not errors
 i+=1
 time.sleep(.1)
print('PASS',duration,'seconds',i,'ticks',flush=True)
v.close()
root.destroy()
