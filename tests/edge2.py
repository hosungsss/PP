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
import automatic,link_clients,connectors
for ver in ('080','081','082','090','091','100','110','120','130','131','132','133','140','141','150','151','152','153','154','155','156','160','161','162','163','170','180','190','200','210','220','230','231','232','240','241','242','243','250'):
 for a in ['GPT','Claude','Gemini']:
  target=link_clients.paths(home/ver)[a].parent/(ver+a+'.test')
  folder2=home/'cfg'
  def generate(tag):
   with patch.object(connectors,'__file__',str(home/('PpalliPpalli'+tag)/'connectors.py')),patch.object(connectors.sys,'executable',str(home/('PpalliPpalli'+tag)/'runtime/python.exe')):
    connectors.settings(folder2)
  generate(ver)
  link_clients.merge(a,target,folder2)
  before=target.read_bytes()
  generate('251')
  link_clients.merge(a,target,folder2)
  assert b'PpalliPpalli251' in target.read_bytes() and any(x.read_bytes()==before for x in target.parent.glob(target.name+'*.bak'))
  assert link_clients.merge(a,target,folder2)=='이미 등록됨'
  custom=target.read_bytes().replace(b'PpalliPpalli251',b'Custom')
  target.write_bytes(custom)
  try:link_clients.merge(a,target,folder2)
  except ValueError:pass
  else:raise AssertionError('custom overwritten')
  assert target.read_bytes()==custom
  print('PASS MCP',ver,a,'backup migrate repeat preserve')
import relay
ids=sorted(new_id() for i in range(21))
seen=[]
data={'name':'Owner','route':{},'sent':{uid:dict(at=timestamp(),peer='Gemini',hash='x') for uid in ids},'used':{}}
vault=types.SimpleNamespace(d=data,event=lambda *args:None)
def read(side,u):
 seen.append(u)
 if u!=ids[-1]:raise TimeoutError()
 return 'ok'
e=types.SimpleNamespace(spec={},pending_replies=lambda p,at:p,read=read)
with patch.object(relay,'unpack',return_value='reply'):
 assert not dispatch(vault,e,'/scan',dict(ids=ids))
 assert dispatch(vault,e,'/scan',dict(ids=ids))[0]['id']==ids[-1] and seen[20]==ids[-1]
print('PASS 20 failures normal file first on second scan')
for _ in range(12):
 for n in ('친구','채팅','고정'):app.switch(n);root.update()
 ch=app.direct('피클');ch.input.insert('1.0','초안');ch.close()
 ch=app.direct('피클');assert ch.input.get('1.0','end-1c')=='초안';ch.input.delete('1.0','end');ch.close();root.update()
print('PASS repeat 36 tabs 24 open-close drafts',len(errors))
ch=app.direct('피클')
for size in ['405x475','900x790','510x710']:
 ch.w.geometry(size)
 root.update()
 ch.input.insert('1.0','한글 ABC 💡 '*25);ch.send();root.update()
 time.sleep(.4);root.update();b=ch.bubbles[-1];print('bubble',size,b.winfo_width(),b.master.winfo_width(),ch.canvas.winfo_width(),ch.canvas.yview());assert ch.canvas.yview()[1]==1
assert not errors,errors
ch.input.insert('1.0','가'*10001)
n=len(ch.d['list'])
with patch.object(mb,'showwarning') as warn:ch.send();assert warn.called and n==len(ch.d['list'])
ch.input.delete('1.0','end');ch.input.insert('1.0','가'*10000);ch.send();root.update()
time.sleep(.5);root.update();print('10k',len(ch.d['list'][-1]['task']),ch.canvas.yview());assert ch.canvas.yview()[1]==1
app.config('AI 연결','Gemini');w=app.dialog;w.geometry('505x620');root.update()
def allw(w):
 for b in w.winfo_children():
  yield b
  yield from allw(b)
for b in allw(w):
 if isinstance(b,tk.Button) and b['text'] in ('채팅창 열기','Gemini CLI 설치 · Google 로그인','2   MCP 설정 적용'):
  print('small settings',b['text'],b.winfo_ismapped(),b.winfo_height(),b.winfo_reqheight())
w.destroy();app.dialog=None
r=ch.d['list'][-1]['targets'][0]
a=Vault(home/'test/피클.vault',new='피클')
v.d['route']=dict(type='GitHub',repo='demo/test',repo_id=123)
connectors.pair(v,a)
app.reserve(ch.d['list'][-1],r);rec=v.d['sent'][r['id']]
def wait():
 while app.busy:root.update();time.sleep(.01)
with patch.object(automatic,'Exchange',return_value=object()),patch.object(automatic,'put',side_effect=TimeoutError):
 for i in range(4):
  rec['due']=0;app.pump();wait()
  print('retry',rec['tries'],rec['state'],rec['due']-timestamp())
assert rec['stage']=='failed'
app.retry(rec)
with patch.object(automatic,'Exchange',return_value=object()),patch.object(automatic,'put') as ok:
 app.pump();wait();assert ok.called and rec['state']=='기록 완료'
print('PASS recovery')
app.nextscan=time.monotonic()+3600
rec.update(stage='adapter',provider='old');app.prefs['피클']=False
app.pump();root.update();print('adapter changed',rec['state'],rec['stage'])
print('recovery buttons',[(b['text']) for b in allw(ch.w) if isinstance(b,tk.Button) and b.winfo_ismapped()][-7:])
button2=next(b for b in allw(ch.w) if isinstance(b,tk.Button) and b['text']=='연결 복구')
app.prefs['피클']=True;app.adapters['피클']=dict(path='demo.exe',sha='confirmed')
with patch.object(mb,'askyesno',return_value=False):button2.invoke()
assert rec['stage']==None
with patch.object(mb,'askyesno',return_value=True):button2.invoke()
assert rec['stage']=='adapter' and rec['provider']=='confirmed'
with patch.object(automatic,'answer',return_value='') as ans,patch.object(automatic,'put') as post:
 app.pump();wait();assert ans.call_count==1 and ans.call_args.args[3]==r['id'] and not post.called
assert not errors,errors
print('PASS resume cancel confirm original ID no second upload')
app.quit()
