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
from unittest.mock import patch
from types import SimpleNamespace as Obj
import sessions,browser155 as auth,fast156,login_center as lc,webchat,reason160,live153,gemini_agent as ga
print('code',sessions.__file__)
fake=home/'fake'
fake.write_text('mock')
for name in ['GPT','Claude']:
 def interleave(*a,**k):
  auth._active.add(name)
  return Obj(returncode=0,stdout=b'Logged in using ChatGPT' if name=='GPT' else b'{"loggedIn":true,"authMethod":"claude.ai"}')
 with patch.object(auth,'_active',set()),patch.object(sessions.subprocess,'run',side_effect=interleave),patch.object(live153,'run',return_value='simulated') as worker:
  try:sessions.run(dict(cli=name,path=str(fake),sha=sessions.fp(fake),_preview=lambda x:None),name,'fictional')
  except sessions.AuthRequired:pass
  assert worker.call_count==0
  print('mid-probe login',name,auth.pending(name),'dispatch',worker.call_count)
with patch.object(fast156,'agy',return_value=None),patch.object(auth,'_google',True),patch.object(auth,'_until',time.monotonic()+3500),patch.object(ga,'CLI',fake),patch.object(lc.shutil,'which',return_value=str(fake)):
 ga.CONFIG.parent.mkdir(parents=True,exist_ok=True)
 ga.CONFIG.write_text('{"security":{"auth":{"selectedType":"oauth-personal"}}}')
 cache=ga.CONFIG.parent/'oauth_creds.json'
 cache.write_text('test');cache.unlink()
 assert lc.check('Gemini')[0]!='ok'
 print('legacy after removal',lc.check('Gemini'),cache.exists())
ch=app.direct('Gemini')
spin(.35)
b={'cli':'Gemini','model156':'gemini-old','models162':['gemini-old'],'path':str(fake),'sha':sessions.fp(fake)}
ch.d['web153']=b
ch.d['reason160']={'Gemini':{'model':'gemini-new','level':'high'}}
with patch.object(fast156,'agy',return_value=fake),patch.object(fast156,'google_models',return_value=['gemini-old','gemini-new']),patch.object(fast156,'google_levels',return_value=('auto','high')):
 print('offered',reason160.discover('Gemini',b))
 row={'agent':'Gemini'}
 reason160.snapshot(ch,row,b)
 assert row['model160']=='gemini-new' and row['level160']=='high'
 print('requested gemini-new high, got',row)
fake.write_text('mock updated')
ch.input.insert('1.0','draft keep me')
ch.send_now();spin(1)
assert ch.input.get('1.0','end-1c')=='draft keep me'
print('changed binary',ch.d['list'][-1]['targets'][0].get('failure'),repr(ch.input.get('1.0','end-1c')),ch.d['list'][-1]['task'])
ch.d.pop('web153',None)
with patch.object(lc,'personal_google',return_value=True),patch.object(lc,'check',return_value=('err','인증 확인 시간 초과 · 네트워크 및 CLI를 확인하세요.')),patch.object(lc,'start',return_value='browser') as begin:
 webchat.connect(ch);click(ch.web_window,'Google · Gemini 로그인 후 질문 보내기');spin(1.8)
 assert not begin.called
 print('status error login launches',begin.call_count)
 ch.web_window.destroy()
assert not errors
root.destroy()
