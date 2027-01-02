import sys,os,tempfile,types
mode=os.environ.get('PP_QA_MODE','git')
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
def dbl(a):
 w=next(w for w in app.body.winfo_children() if getattr(w,'agent',None)==a)
 for i in range(2):
  w.event_generate('<ButtonPress-1>',x=2,y=3,time=100+i*70)
  if w.winfo_exists():w.event_generate('<ButtonRelease-1>',x=2,y=3,time=120+i*70)
  root.update()
dbl('피클');dbl('뮤즈');dbl('피클')
assert len(app.windows)==2
ch=app.direct('피클');ch.input.insert('1.0','테스트 질문');ch.send();root.update()
app.config('AI 연결','Gemini');root.update()
app.dialog.destroy();app.dialog=None
import exchange,approval,links,json,base64
def find(w,cls):
 out=[]
 for c in w.winfo_children():
  if isinstance(c,cls):out.append(c)
  out.extend(find(c,cls))
 return out
def click(w,name):
 b=next(x for x in find(w,tk.Button) if x['text']==name)
 b.invoke();root.update()
def wait():
 until=time.monotonic()+8
 while app.busy and time.monotonic()<until:root.update();time.sleep(.02)
 assert not app.busy
 assert not errors,errors
def shot(w,name):
 from capture232 import capture
 w.lift();root.update();capture(w,home/(name+'.png'))
shot(root,'friends')
assert all(b['image'] for b in app.nav.values())
app.nav['친구'].event_generate('<Enter>');root.update();time.sleep(.4);root.update();assert app.nav['친구'].tip
app.nav['친구'].event_generate('<Leave>');root.update();assert not app.nav['친구'].tip
print('PASS hover tooltips and icons')
app.config()
root.update()
for title in ['자동 전달','알림','AI 연결','교환 폴더']:
 click(app.dialog,title)
 assert next(w for w in find(app.dialog,tk.Button) if w['text']==title)['image']
app.dialog.destroy();app.dialog=None
for i,name in enumerate(['친구','채팅','고정'],1):
 root.focus_force();root.update();root.event_generate('<Control-KeyPress-'+str(i)+'>')
 root.update()
 assert app.tab==name
 assert app.nav[name].selected and sum(b.selected for b in app.nav.values())==1
app.switch('친구');root.update()
print('PASS settings tab switching and selected navigation')
print('PASS double click, separate windows, no duplicate')
for a in ('피클','뮤즈'):
 ch=app.direct(a)
 ch.input.insert('1.0','안녕하세요. 오늘 일정 알려주세요.');ch.send();root.update()
 click(ch.w,'회신 입력')
 pop=find(ch.w,tk.Toplevel)[0]
 find(pop,tk.Text)[0].insert('1.0','테스트 답변');click(pop,'회신 저장')
 assert ch.d['list'][-1]['reply'] if 'reply' in ch.d['list'][-1] else any(r.get('reply') for m in ch.d['list'] for r in m['targets'])
 shot(ch.w,'chat')
print('PASS manual')
from contextlib import ExitStack
with ExitStack() as ctx:
 def replace(obj,n,val):
  return ctx.enter_context(patch.object(obj,n,val,create=True))
 replace(mb,'askyesno',lambda *a,**k:True)
 replace(mb,'showinfo',lambda *a,**k:None)
 replace(mb,'showwarning',lambda *a,**k:None)
 replace(mb,'showerror',lambda *a,**k:errors.append('dialog'))
 replace(sd,'askstring',lambda *a,**k:'검증')
 for name in ('친구','채팅','고정','친구'):click(root,name);assert app.tab==name
 root.geometry('390x510');root.update();assert all(b.winfo_ismapped() for b in app.nav.values());root.geometry('490x834');root.update()
 print('PASS compact and normal layout')
 click(root,'편집');assert app.h['profileName']=='검증'
 click(root,'＋ 추가');assert '검증' in app.agents
 app.query.set('검증');root.update()
 assert sum(hasattr(x,'agent') for x in app.body.winfo_children())==1
 click(root,'☆');assert '검증' in app.stars
 click(root,'★');assert '검증' not in app.stars
 click(root,'×');assert app.query.get()==''
 for key in ('fresh','linked','fav','all'):
  b=next(x for x in app.body.winfo_children() if isinstance(x,tk.Button) and {'fresh':'새 회신','linked':'등록된 AI','fav':'즐겨찾기','all':'친구'}[key] in x['text'])
  old=bool(app.folds.get(key));b.invoke();root.update()
  assert bool(app.folds[key])!=old
  app.fold(key);root.update()
 print('PASS navigation, edit, add, search, star, 4 folds')
 click(root,'새 채팅')
 group=next(x for x in root.winfo_children() if isinstance(x,tk.Toplevel) and x.title().startswith('새 채팅'))
 find(group,ttk.Entry)[0].insert(0,'테스트그룹')
 find(group,tk.Listbox)[0].selection_set(0,1)
 click(group,'대화 시작')
 x=app.windows[id(app.rooms[0])];assert len(x.names)==2
 x.d['classic152']=True
 x.input.insert('1.0','검증');click(x.w,'요청')
 assert len(x.d['list'][0]['targets'])==2
 click(x.w,'질문 복사');assert clip[0]=='검증'
 click(x.w,'검색');x.findtext.insert(0,'검증');x.filter_now();root.update();click(x.w,'검색 결과 1건 · 전체 보기')
 click(x.w,'회신 확인')
 click(x.w,'연결 방법');root.update();assert app.dialog.winfo_exists()
 click(app.dialog,'채팅창 열기')
 ch=app.direct('뮤즈')
 click(ch.w,'♡');assert ch.d['list'][0]['targets'][0]['liked']
 click(ch.w,'♥');click(ch.w,'답변 복사');assert clip[0]=='테스트 답변'
 click(ch.w,'인용');assert '테스트 답변' in ch.input.get('1.0','end')
 index=[0]
 replace(tk.Menu,'tk_popup',lambda menu,*args:menu.invoke(index[0]))
 click(x.w,'☺');assert x.input.get('1.0','end-1c')
 click(x.w,'⋯');assert x.d['pinned']
 click(x.w,'⋯');assert not x.d['pinned']
 index[0]=1;click(x.w,'⋯');assert x.d['name']=='검증'
 index[0]=2;click(x.w,'⋯');assert x.d['sky']=='mint'
 x.d['list']*=61;x.render();root.update();click(x.w,'이전 메시지 보기');assert len(x.marks)<=x.limit and x.page_msg is not None
 index[0]=3;click(x.w,'⋯');assert x.d not in app.rooms
 print('PASS group, request, copy, reply, search, reaction, quote, emoji, history, pin, rename, tone, delete')
 import login_center as lc
 from types import SimpleNamespace
 states={a:('info','외부 앱에서 로그인 확인') for a in lc.WEB}
 states.update(GPT=('wait','Codex CLI 설치 필요'),Claude=('wait','Claude Code 설치 필요'),Gemini=('wait','Google 로그인 필요'))
 with patch.object(lc.fast156,'agy',return_value=home/'agy'),patch.object(lc,'check',side_effect=lambda a:states[a]),patch.object(lc,'start',return_value='열기') as begin,patch.object(lc.shutil,'which',return_value='/test/node'),patch.object(lc.sessions,'locate',return_value=home/'fake.exe'):
  click(root,'연결');w=app.dialog
  time.sleep(.6);root.update()
  assert all(b.winfo_ismapped() for b in find(w,tk.Button))
  shot(w,'center')
  for a in lc.NAMES:
   click(w,lc.BUTTON[a]);assert begin.call_args.args==(a,)
  states['GPT']=('ok','계정 로그인 확인')
  click(w,'새로고침');time.sleep(.6);root.update();time.sleep(.6);root.update()
  assert any('계정 로그인 확인' in l['text'] for l in find(w,tk.Label))
  click(w,'연결 설정');assert not w.winfo_exists()
 print('PASS five login buttons, state refresh, settings')
 with patch.object(lc.sys,'platform','win32'),patch.object(lc.os,'startfile',create=True) as sf,patch.object(lc.sessions,'locate',return_value=home/'cli.exe'),patch.object(lc.subprocess,'Popen') as spawn,patch.object(lc.shutil,'which',return_value='/test/node'):
  for a in lc.WEB:lc.start(a);assert sf.call_args.args[0]==lc.WEB[a]
  with patch.object(lc.browser155,'start',return_value='browser') as handoff:
   for agent in ('GPT','Claude','Gemini'):
    lc.start(agent)
    assert handoff.call_args.args[0]==agent
  with patch.object(lc.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=b'Logged in using ChatGPT')):
   assert lc.check('GPT')[0]=='ok'
  with patch.object(lc.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=b'{"loggedIn":true,"authMethod":"claude.ai"}')):
   assert lc.check('Claude')[0]=='ok'
  with patch.object(lc.subprocess,'run',return_value=SimpleNamespace(returncode=1,stdout=b'not logged in')):
   assert all(lc.check(x)[0]=='wait' for x in ['GPT','Claude'])
  with patch.object(lc.gemini_agent,'state',return_value='configured'),patch.object(lc.gemini_agent,'PROFILE',home/'missing'):assert lc.check('Gemini')[0]=='wait'
 print('PASS login commands, Google setup & relogin, status positive and negative')
 for name in ('설정','연결','알림'):
  click(root,name);assert app.dialog.winfo_exists()
 w=app.dialog
 chk=find(w,tk.Checkbutton)[0];chk.invoke();root.update();chk.invoke();root.update()
 scale=find(w,tk.Scale)[0];scale.set(37);root.update();assert app.sound['level']==37
 click(w,'빨리빨리! 미리듣기');assert sounds
 click(w,'최근 감사 기록')
 out=home/'export.vault'
 replace(filedialog,'asksaveasfilename',lambda **k:str(out))
 click(w,'암호화 백업 저장')
 assert out.is_file() and '테스트'.encode() not in out.read_bytes()
 app.config('AI 연결','Gemini')
 called=[]
 replace(os,'startfile',lambda p:called.append(Path(p).name))
 with patch.object(d.login_center,'show',lambda app:called.append('center')):click(app.dialog,'Gemini CLI 설치 · Google 로그인');assert called==['center']
 print('PASS config, audio controls, preview callback, audit, encrypted backup, Gemini installer callback')
 app.config()
 auth=[]
 replace(d,'login',lambda k:auth.append(k))
 replace(d,'resolve',lambda *args:dict(type='GitHub',repo='test/qa',repo_id=1))
 for url,kind in [('https://github.com/test/qa','GitHub'),('https://drive.google.com/drive/folders/FAKE_FOLDER_123','Google Drive')]:
  app.url.set(url);click(app.dialog,kind+' 로그인 후 저장');wait()
 assert auth==['GitHub','Drive']
 v.d['route']=None
 assert not errors
 print('PASS login controls (mock only)')

files={}
orig=exchange.cmd
def rc(*a,data=None):
 if a[0]=='git':return orig(*a,data=data)
 if a[0]=='gh':
  assert a[1:4]==('api','--hostname','github.com')
  base='repos/example-user/Drive';path=a[4]
  if path==base:return json.dumps(dict(full_name='example-user/Drive',private=True,visibility='private',id=15,permissions=dict(push=True))).encode()
  assert path.startswith(base+'/contents/RelayExchange04/')
  name=path.split('/contents/')[1]
  if data is not None:
   assert name not in files and 'PUT' in a
   files[name]=base64.b64decode(json.loads(data)['content'])
   return json.dumps(dict(content=dict(path=name))).encode()
  if name.endswith(('.json','.txt')):
   return json.dumps(dict(type='file',encoding='base64',size=len(files[name]),content=base64.b64encode(files[name]).decode())).encode()
  return json.dumps([dict(type='file',name=x.split('/')[-1]) for x in files if x.startswith(name+'/')]).encode()
 if a[1]=='listremotes':return b'demo: drive\n'
 assert a[1:4]==('--drive-root-folder-id','FAKE_FOLDER_123','--drive-skip-shortcuts')
 op,path=a[4:6]
 if op=='mkdir':return b''
 if op=='lsjson':return b'{"IsDir":true}'
 if op=='lsf':return '\n'.join(k.split('/')[-1] for k in files if k.startswith(path+'/')).encode()
 if op=='rcat':files[path]=data;return b''
 if op=='cat':return files[path]
 raise AssertionError(op)
for bad in ['http://github.com/a/b','https://github.com.evil.example/a/b','https://evil@github.com/a/b','https://github.com/a/b/tree/main','https://drive.google.com/file/d/example','https://github.com/a/..','https://github.com/a/b%2Fc']:
 try:links.parse_url(bad)
 except LinkError:pass
 else:raise AssertionError(bad)
for bad in [dict(private=False),dict(permissions={'push':False}),dict(archived=True)]:
 info=json.loads(rc('gh','api','--hostname','github.com','repos/example-user/Drive'));info.update(bad)
 with patch('exchange.gh_api',return_value=info):
  try:links.resolve('https://github.com/example-user/Drive')
  except LinkError:pass
  else:raise AssertionError(bad)
print('PASS denied 10')
with patch('links.cmd',side_effect=rc),patch('exchange.cmd',side_effect=rc),patch('desktop.mb.askyesno',return_value=True),patch('desktop.mb.showerror',side_effect=lambda *a,**kw:errors.append(a)),patch.object(Path,'home',return_value=home):
 app.config();root.update()
 assert len([x for x in find(app.dialog,ttk.Entry) if x.winfo_ismapped()])==1
 for link,kind in [('https://drive.google.com/drive/u/0/folders/FAKE_FOLDER_123?usp=sharing','Drive'),('https://github.com/example-user/Drive','GitHub')]:
  root.clipboard_clear();root.clipboard_append(link)
  click(app.dialog,'붙여넣기')
  assert app.url.get()==link
  click(app.dialog,'링크 확인 및 저장');wait()
  assert v.d['route']['type']==kind
  shot(app.dialog,kind)
 print('PASS URL')
 if mode=='drive':
  app.url.set('https://drive.google.com/drive/folders/FAKE_FOLDER_123')
  click(app.dialog,'링크 확인 및 저장');wait()
 print('PASS path',v.d['route']['type'])
 for a in connectors.CLIENTS:
  app.config('AI 연결',a);root.update()
  click(app.dialog,'1   '+connectors.CLIENTS[a]+' 키 등록')
  click(app.dialog,'2   MCP 설정 적용')
  assert link_clients.paths(home)[a].exists()
  ch=app.direct(a);ch.input.insert('1.0','질문 01');ch.send();root.update()
  click(ch.w,'교환 기록');app.pump();wait()
  r=ch.d['list'][-1]['targets'][0];uid=r['id']
  assert v.d['sent'][uid]['state']=='기록 완료'
  click(ch.w,'MCP 지시문 복사');assert uid in clip[0]
  if a=='Gemini':
   with patch('desktop.gemini_agent.state',return_value='configured'),patch.object(app.worker,'start') as job:
    click(ch.w,'Gemini 실행');job.assert_called_once_with(dict(id=uid))
  agent=Vault(home/'test'/(a+'.vault'))
  e=Exchange(v.d['route'])
  assert approval.process(agent,e,'read',uid,None,lambda *_:True)['status']=='approved'
  assert approval.process(agent,e,'reply',uid,'응답 02',lambda *_:True)['status']=='written'
  wait();click(ch.w,'회신 확인');wait()
  assert r.get('reply')=='응답 02',(a,app.status.get(),r,v.d['sent'][uid]['state'])
  print('PASS',a,'pair, MCP settings, request and signed reply (simulated)')
 assert not errors,errors
 assert all('질문 01'.encode() not in raw for raw in files.values())
 import automatic
 app.config('자동 전달')
 click(app.dialog,'저장소 왕복 진단');wait()
 assert app.note.get().startswith('저장소 왕복 성공')
 print('PASS diagnostic two writes and verified reads')
 for a in automatic.LOCAL:
  app.config('AI 연결',a)
  click(app.dialog,'1   '+a+' 키 등록')
  exe=home/(a+'.exe')
  exe.write_text("""#!/usr/bin/env python3
import json,sys
x=json.load(sys.stdin)
assert x['question'].rstrip().endswith('검증용 테스트')
print(json.dumps(dict(agent=x['agent'],request_id=x['request_id'],answer=x['agent']+' QA 성공')))
""")
  exe.chmod(0o700)
  with patch('desktop.filedialog.askopenfilename',return_value=str(exe)):
   click(app.dialog,'2   연결 프로그램 지정')
  app.config('자동 전달')
  b=next(b for b in find(app.dialog,tk.Button) if b['text'].startswith('○  '+a))
  b.invoke();assert app.prefs[a]
  ch=app.direct(a)
  ch.input.delete('1.0','end');ch.input.insert('1.0','검증용 테스트');ch.send()
  r=ch.d['list'][-1]['targets'][0];rec=v.d['sent'][r['id']]
  assert rec['stage']=='post' and rec['due']>=rec['at']+5
  rec['due']=0
  assert Vault(v.path).d['sent'][r['id']]['packet']['id']==r['id']
  def drive_once():
   app.pump();wait()
  if a=='피클':
   original=automatic.put
   def lost(*args):
    original(*args)
    raise TimeoutError()
   with patch('automatic.put',side_effect=lost):drive_once()
   assert rec['state']=='재시도 대기'
   rec['due']=0
  drive_once()
  if rec['stage']=='adapter':drive_once()
  assert rec['state'] in ('기록 완료','회신 도착') and rec['stage'] is None,rec['state']
  app.nextscan=0;drive_once()
  assert r.get('reply')==a+' QA 성공',r
  assert sum(k.endswith(r['id']+'.json') for k in files)==2
  exe.write_bytes(b'changed')
  try:automatic.invoke(app.adapters[a],a,r['id'],'test')
  except ValueError:pass
  else:raise AssertionError('modified adapter')
  ch.input.insert('1.0','password=abcd');ch.send()
  assert ch.d['list'][-1]['targets'][0]['blocked']
  print('PASS',a,'test adapter, encrypted queue, auto reply, file change, sensitive rejection')
 assert not errors,errors
 for a in ['GPT','Claude','Gemini']:
  exe=home/(a+'-qa.exe')
  exe.write_text("""#!/usr/bin/env python3
import sys,json,os,pathlib
args=sys.argv[1:]
assert 'OPENAI_API_KEY' not in os.environ
if args==['login','status']:print('Logged in using ChatGPT');sys.exit()
if args[:2]==['auth','status']:print(json.dumps(dict(loggedIn=True,authMethod='claude.ai')));sys.exit()
s=sys.stdin.read()
assert '자동 확인' in s and '자동 확인' not in str(args)
if 'exec' in args:
 assert '--ignore-user-config' in args and 'read-only' in args
 pathlib.Path(args[args.index('--output-last-message')+1]).write_text('GPT OK',encoding='utf8')
elif '-p' in args:
 assert args[args.index('--tools')+1]=='' and '--strict-mcp-config' in args
 print(json.dumps(dict(type='result',is_error=False,result='Claude OK')))
else:
 assert '--admin-policy' in args
 print(json.dumps(dict(type='message',role='assistant',content='Gemini OK')))
 print(json.dumps(dict(type='result',status='success')))
""")
  exe.chmod(0o700)
  with patch('browser155._google',True),patch('browser155._stamp',(1,)),patch('browser155.legacy_stamp',return_value=(1,)),patch('browser155._until',time.monotonic()+30),patch('sessions.locate',return_value=exe),patch('gemini_agent.context',return_value=([str(exe)],dict(PATH=os.environ['PATH']))),patch('gemini_agent.state',return_value='configured'):
   app.config('AI 연결',a);root.update()
   click(app.dialog,'로그인 CLI 자동 응답 켜기')
   assert app.prefs[a]
   ch=app.direct(a)
   ch.input.delete('1.0','end');ch.input.insert('1.0','자동 확인');ch.input.focus_force();root.update();ch.input.event_generate('<Return>');root.update()
   r=ch.d['list'][-1]['targets'][0]
   v.d["sent"][r["id"]]["due"]=0
   for i in range(5):
    if r.get('reply'):break
    app.nextscan=0;app.pump();wait()
   assert r.get('reply')==a+' OK',(a,r,v.d['sent'].get(r['id']))
   assert r['id'] not in getattr(app,'previews',{})
   assert sum(k.endswith(r['id']+'.json') for k in files)==2
   assert not any('자동 확인'.encode() in raw for raw in files.values())
   print('PASS Enter auto response via simulated CLI',a)
 original_prefs=app.prefs.copy();app.prefs.update(피클=False,뮤즈=False)
 for agent in automatic.LOCAL:
  app.config('AI 연결',agent);root.update()
  assert not app.mail.get(agent)
  with patch('desktop.mb.askyesno',return_value=False):
   click(app.dialog,'GitHub 평문 교환 켜기')
   assert not app.mail.get(agent)
  click(app.dialog,'GitHub 평문 교환 켜기')
  if mode=='drive':
   assert not app.mail.get(agent);print('PASS reject Drive',agent);continue
  assert app.mail[agent] and not app.prefs[agent]
  click(app.dialog,'예약 작업 지시문 복사')
  assert mailbox9.folder(agent) in clip[0]
  ch=app.direct(agent);ch.input.delete('1.0','end');ch.input.insert('1.0','자동 회신 테스트');ch.send()
  r=ch.d['list'][-1]['targets'][0];uid=r['id']
  v.d['sent'][uid]['due']=0
  app.pump();wait()
  path=mailbox9.folder(agent)+uid+'.txt'
  raw=files[path]
  assert raw.endswith(b'ANSWER\n') and '자동 회신 테스트'.encode() in raw
  files[path]=raw.replace(b'ID: ',b'ID: xyz')+b'fake'
  app.scan();wait();assert not r.get('reply')
  files[path]=raw+(agent+' 확인').encode()
  app.scan();wait()
  assert r['reply']==agent+' 확인' and '미인증' in r['source']
  app.scan(True);wait()
  assert len([p for p in files if uid in p])==1
  ch.input.insert('1.0','password=abcd');ch.send();assert ch.d['list'][-1]['targets'][0]['blocked']
  g=room('group',['피클','뮤즈']);app.rooms.append(g);win=app.open(g);win.input.insert('1.0','group');win.send()
  assert not any(v.d['sent'].get(x['id'],{}).get('plain') for x in g['list'][0]['targets'])
  win.close()
  click(app.dialog,'GitHub 평문 교환 끄기')
  assert not app.mail.get(agent)
  print('PASS readable consent, instructions, tamper, reply, dedup, sensitive, group, disable',agent)
 app.prefs.update(original_prefs);app.save()
app.last=time.monotonic()-305
app.tick()
assert Vault(v.path).d['history']['delivery']['피클']
assert root.winfo_exists();app.quit();print('PASS idle stays active and restore')
fresh="""
import sys,os,json
from pathlib import Path
sys.path.insert(0,'.')
import desktop,secure
keys=json.load(sys.stdin)
secure.device=lambda h,create=False:bytes.fromhex(keys[h['account']])
v=secure.Vault(Path(sys.argv[1]))
root2=desktop.tk.Tk()
restarted=desktop.App(root2,v);root2.update()
assert restarted.prefs['뮤즈'] and restarted.prefs['피클']
assert restarted.h['receipt']['뮤즈']
assert restarted.status_for('피클').startswith('자동 기록')
restarted.quit()
print('PASS fresh process restart with paired profiles and signed reply timestamps')
"""
subprocess.run([sys.executable,'-I','-B','-c',fresh,str(v.path)],input=json.dumps({k:v.hex() for k,v in store.items()}).encode(),check=True)
