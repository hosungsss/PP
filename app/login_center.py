"""Login handoff. No browser cookie, auth token or password is read by the UI."""
from pathlib import Path
import time,os,json,sys,shutil,subprocess,threading,queue,tempfile
import tkinter as tk
from tkinter import messagebox as mb
import sessions,gemini_agent,browser155,fast156
from exchange import LinkError,Exchange
BASE=Path(__file__).resolve().parent
WEB={'피클':'https://www.pickle.com/','뮤즈':'https://ai.meta.com/muse/'}
INSTALL={'GPT':'https://developers.openai.com/codex/cli/','Claude':'https://code.claude.com/docs/en/setup','Gemini':'https://nodejs.org/'}
NAMES={'피클':'Pickle','뮤즈':'Meta Muse','Gemini':'Google 계정','Claude':'Claude Code','GPT':'Codex CLI'}
BUTTON={'피클':'피클 열기','뮤즈':'뮤즈 열기','Gemini':'Google 로그인','Claude':'Claude 로그인','GPT':'ChatGPT 로그인'}
COLORS={"pending":"#346a94",'ok':'#08775c','wait':'#936014','err':'#bc3549','info':'#586880'}
def env():
 keys='PATH HOME USERPROFILE SYSTEMROOT WINDIR COMSPEC PATHEXT TEMP TMP TMPDIR LOCALAPPDATA APPDATA PROGRAMDATA LANG LC_ALL USER USERNAME HOMEDRIVE HOMEPATH DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS CODEX_HOME CLAUDE_CONFIG_DIR'.split()
 return {k:os.environ[k] for k in keys if k in os.environ}
_lock170=threading.Lock()
_health170={}
def health():
 with _lock170:return {n:dict(v) for n,v in _health170.items()}

def check(a):
 before=browser155.generation(a)
 result=probe170(a)
 if before!=browser155.generation(a):
  return ('pending','브라우저 인증 진행 중') if browser155.pending(a) else ('info','인증 상태 변경 · 다시 확인하세요.')
 if a in ('GPT','Gemini','Claude'):
  with _lock170:
   h=_health170.setdefault(a,dict(checks=0,verified=0,interruptions=0,recovered=0,state='new'))
   code=result[0]
   if code!='pending':
    h['checks']+=1
    if code=='ok':
     h['verified']+=1
     h['lastVerified']=int(time.time())
     if h['state']=='lost':h['recovered']+=1
     h['state']='ok'
    elif h['state']=='ok':
     h['interruptions']+=1
     h['state']='lost'
 return result

def probe170(a):
 try:return _check(a)
 except subprocess.TimeoutExpired:return 'err','인증 확인 시간 초과 · 네트워크 및 CLI를 확인하세요.'
 except FileNotFoundError:return 'wait','CLI 설치 필요'
 except PermissionError:return 'err','로그인 도구 실행 권한을 확인하세요.'
 except OSError:return 'err','로그인 도구를 실행하지 못했습니다.'
 except (json.JSONDecodeError,UnicodeError):return 'err','로그인 상태 응답 형식 오류 · CLI 버전을 확인하세요.'


def _check(a):
 state=browser155.status(a)
 if state and state[0]=='pending':return state
 if a=='Gemini':
  if current:=fast156.agy():
   result=fast156.command(current,['login','--status'],env())
   if browser155.pending(a):return 'pending','브라우저 인증 진행 중'
   if result.returncode==0:
    browser155.verified(a)
    return 'ok','Antigravity · Google 인증 확인'
   if state and state[0]=='err':return state
   if result.returncode!=1:return 'err','Google 인증 상태 조회 실패 · Antigravity CLI 버전 확인'
   return 'wait','Google 로그인 필요'
  if state and state[0]=='err':return state
  if not shutil.which('node') or not gemini_agent.CLI.is_file():return 'wait','Antigravity CLI 설치 필요'
  if state and state[0]=='ok' and gemini_agent.state()=='configured':return state
  state=gemini_agent.state()
  if state=='configured':
   cache=gemini_agent.PROFILE/'.gemini'/'oauth_creds.json'
   if cache.is_file() and cache.stat().st_size:return 'info','Google 인증 기록 · 만료 여부 미확인'
   return 'wait','Google 로그인 필요'
  return 'wait',{'install':'Gemini CLI 설치 필요','config':'전용 프로필 설정 확인'}.get(state,'Google 로그인 필요')
 if a in WEB:return 'info','외부 앱에서 로그인 확인'
 try:p=sessions.locate(a)
 except LinkError:return 'wait',NAMES[a]+' 설치 필요'
 args=['login','status'] if a=='GPT' else ['auth','status','--json']
 with tempfile.TemporaryDirectory() as tmp:
  proc=subprocess.run([str(p),*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT if a=='GPT' else subprocess.DEVNULL,timeout=9,env=env(),cwd=tmp,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 if state and state[0]=='ok':state=None
 if proc.returncode:return state or ('wait','로그인 또는 CLI 확인 필요')
 if a=='GPT':ok=b'chatgpt' in proc.stdout.lower() and b'not logged' not in proc.stdout.lower()
 else:
  data=json.loads(proc.stdout)
  if not isinstance(data,dict):return 'err','로그인 상태 응답 형식 오류'
  expires=data.get('expiresAt')
  if type(expires) in (int,float) and expires>0:
   remaining=(expires/1000 if expires>1e12 else expires)-time.time()
   if remaining<=0:return 'wait','인증 만료 · 다시 로그인하세요.'
   if remaining<=300 and data.get('loggedIn') is True and data.get('authMethod')=='claude.ai':
    return 'ok','인증 만료 임박 · 5분 이내 재확인'
  ok=data.get('loggedIn') is True and data.get('authMethod')=='claude.ai'
 if ok:
  browser155.verified(a)
  return 'ok','계정 로그인 확인'
 return state or ('wait','구독 계정으로 로그인 필요')
def open_site(url):
 if sys.platform=='darwin':subprocess.Popen(['/usr/bin/open',url])
 elif sys.platform.startswith('linux'):subprocess.Popen(['xdg-open',url])
 else:os.startfile(url)
def personal_google():
 if fast156.agy():return True
 if gemini_agent.CLI.is_file() and mb.askyesno('Google 계정','기존 기업용 Gemini CLI로 연결할까요? 개인 계정은 아니요를 선택해 Antigravity 설치 안내를 여세요.'):return True
 fast156.google_help()
 return False

def start(a):
 if a in WEB:
  open_site(WEB[a])
  return '공식 사이트에서 앱을 열고 계정과 GitHub 예약을 확인하세요.'
 return browser155.start(a,env())
def manual_google(parent):
 if not fast156.agy():
  fast156.google_help()
  return 'Antigravity CLI를 설치한 뒤 다시 시도하세요.'
 if sys.platform!='win32':
  mb.showinfo('Google 수동 인증','터미널에서 agy login --no-browser 를 실행하세요. 인증 코드는 CLI에만 입력하고 완료 후 다시 연결하세요.',parent=parent)
  return '터미널 인증 후 새로고침하세요.'
 if browser155.pending('Gemini'):return '진행 중인 인증이 종료된 뒤 수동 인증을 시작하세요.'
 if not mb.askyesno('Google 수동 인증','열리는 공식 CLI의 주소를 브라우저에서 열고 인증 코드는 해당 CLI에만 입력하세요. 진행할까요?',parent=parent):return '수동 인증 취소'
 return browser155.start('Gemini',env(),manual=True)

def show(app):
 from desktop import frame,label,button,popup,GOLD,GRAY
 if app.dialog and app.dialog.winfo_exists():app.dialog.destroy()
 w=app.dialog=popup(app.root,'통합 로그인 센터','628x664')
 w.minsize(594,630)
 app.note=tk.StringVar(value='로그인 후 연결 설정을 눌러 자동 전달 방식을 선택하세요.')
 def close():w.destroy();app.dialog=None
 w.protocol('WM_DELETE_WINDOW',close)
 top=frame(w);top.pack(fill='x',padx=23,pady=(18,4))
 label(top,'통합 로그인 센터',22,True).pack(side='left')
 import components
 button(top,'왕복 시험 · 보고서',lambda:__import__('monitor').show(app),size=12).pack(side='right',padx=3)
 button(top,'설치 및 진단',lambda:components.show(app),GOLD).pack(side='right',padx=8)
 clock=label(top,'상태 확인 중',11,fg=GRAY);clock.pack(side='right')
 label(w,'계정은 각 서비스에서 인증합니다. 빨리빨리에 API 키를 입력하지 마세요.',13,fg=GRAY).pack(anchor='w',padx=23,pady=(0,12))
 result=queue.Queue();states={};rows={};running=set();due={}
 def worker(a,route):
  try:
   if a=='repo':
    if not route:r=('wait','저장소 미설정')
    else:Exchange(route).verify();r=('ok','비공개 GitHub 확인')
   else:r=check(a)
  except Exception:r=('err','인증 또는 연결 확인 실패')
  result.put((a,r))
 def launch(a):
  if app.installing:return app.note.set("설치 및 진단이 완료된 뒤 로그인하세요.")
  if a not in WEB:
   if a!='Gemini':
    try:path=str(sessions.locate(a))
    except LinkError:
     if mb.askyesno('설치 필요',NAMES[a]+' 설치 안내 페이지를 열까요?',parent=w):open_site(INSTALL[a])
     return
   elif not personal_google():return app.note.set('Antigravity CLI 설치 후 Google 로그인을 다시 누르세요.')
   else:path='Google · Antigravity CLI' if fast156.agy() else '기업용 Gemini CLI · Google 계정 인증'
   if not mb.askyesno('계정 로그인',path+'\n공식 로그인 절차를 시작할까요?',parent=w):return
  try:app.note.set(start(a));due[a]=0
  except LinkError as e:app.note.set(str(e))
  except Exception:app.note.set('로그인 창을 열 수 없습니다. 설치와 실행 권한을 확인하세요.')
 def refresh():
  for k in (*NAMES,'repo'):due[k]=0
 for a in NAMES:
  frame(w,'#e6ebf1',height=1).pack(fill='x',padx=22)
  line=frame(w);line.pack(fill='x',padx=22,pady=9)
  label(line,'',image=app.images[a]).pack(side='left',padx=(0,11))
  button(line,'연결 설정',lambda x=a:app.config('AI 연결',x),'#eff2f7',size=12).pack(side='right')
  button(line,BUTTON[a],lambda x=a:launch(x),GOLD if a=='Gemini' else '#f0f4fc',size=12).pack(side='right',padx=6)
  box=frame(line);box.pack(side='left',fill='x',expand=True)
  label(box,a+'  ·  '+NAMES[a],14,True).pack(anchor='w')
  s=label(box,'확인 중',12,fg=GRAY);s.pack(anchor='w')
  detail=label(box,'',11,fg=GRAY);detail.pack(anchor='w')
  rows[a]=(s,detail)
 bottom=frame(w,'#f5f7fa');bottom.pack(fill='x',padx=20,pady=6)
 button(bottom,'교환 폴더',app.config,'#e6ebf3',size=12).pack(side='right',padx=9,pady=8)
 button(bottom,'Google 수동 인증',lambda:app.note.set(manual_google(w)),size=12).pack(side='right',padx=3)
 button(bottom,'새로고침',refresh,'#e6ebf3',size=12).pack(side='right')
 repo=label(bottom,'',12,True);repo.pack(side='left',padx=10)
 label(w,'피클·뮤즈는 외부 앱 로그인과 별도 예약이 필요합니다. 회신 시각은 계정 인증을 보장하지 않습니다.',12,fg=GRAY,wraplength=540,justify='left').pack(anchor='w',padx=23,pady=5)
 label(w,'',12,fg='#116b65',textvariable=app.note,wraplength=555).pack(pady=4)
 def tick():
  while not result.empty():
   a,r=result.get();running.discard(a);states[a]=r
   if r[0]=='pending':due[a]=time.monotonic()+.7
   clock.config(text=time.strftime('%H:%M:%S')+' 기준')
  now=time.monotonic()
  for a in (*NAMES,'repo'):
   route=app.v.d['route']
   if a=='repo' and route and route['type']!='GitHub':states[a]=('info','Google Drive 설정됨')
   elif a not in running and now>=due.get(a,0):
    running.add(a);due[a]=now+(60 if a=='repo' else 10)
    threading.Thread(target=worker,args=(a,route),daemon=True).start()
   color,msg=states.get(a,('info','확인 중'))
   if a=='repo':
    repo.config(text=msg,fg=COLORS[color]);continue
   line,detail=rows[a];line.config(text='●  '+msg,fg=COLORS[color])
   stamp=app.h.get('receipt',{}).get(a)
   mode='GitHub 평문' if app.mail.get(a) else ('자동 응답 설정' if app.prefs.get(a) and a in app.adapters else '자동 기록' if app.prefs.get(a) else '자동 전달 꺼짐')
   detail.config(text=mode+'   ·   '+('최근 회신 '+stamp if stamp else '회신 기록 없음'))
  w.after(500,tick)
 tick()
