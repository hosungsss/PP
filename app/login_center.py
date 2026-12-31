"""Login handoff. No browser cookie, auth token or password is read by the UI."""
from pathlib import Path
import time,os,json,sys,shutil,subprocess,threading,queue,tempfile
import tkinter as tk
from tkinter import messagebox as mb
import sessions,gemini_agent
from exchange import LinkError,Exchange
BASE=Path(__file__).resolve().parent
WEB={'피클':'https://www.pickle.com/','뮤즈':'https://ai.meta.com/muse/'}
INSTALL={'GPT':'https://developers.openai.com/codex/cli/','Claude':'https://code.claude.com/docs/en/setup','Gemini':'https://nodejs.org/'}
NAMES={'피클':'Pickle','뮤즈':'Meta Muse','Gemini':'Gemini CLI','Claude':'Claude Code','GPT':'Codex CLI'}
BUTTON={'피클':'피클 열기','뮤즈':'뮤즈 열기','Gemini':'Google 로그인','Claude':'Claude 로그인','GPT':'ChatGPT 로그인'}
COLORS={'ok':'#08775c','wait':'#936014','err':'#bc3549','info':'#586880'}
def env():
 keys='PATH HOME USERPROFILE SYSTEMROOT WINDIR COMSPEC PATHEXT TEMP TMP TMPDIR LOCALAPPDATA APPDATA PROGRAMDATA LANG LC_ALL USER USERNAME HOMEDRIVE HOMEPATH CODEX_HOME CLAUDE_CONFIG_DIR'.split()
 return {k:os.environ[k] for k in keys if k in os.environ}
def check(a):
 if a=='Gemini':
  if not shutil.which('node'):return 'wait','Node.js 설치 필요'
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
 if proc.returncode:return 'wait','로그인 또는 CLI 확인 필요'
 if a=='GPT':ok=b'chatgpt' in proc.stdout.lower() and b'not logged' not in proc.stdout.lower()
 else:
  data=json.loads(proc.stdout)
  ok=data.get('loggedIn') is True and data.get('authMethod')=='claude.ai'
 return ('ok','계정 로그인 확인') if ok else ('wait','구독 계정으로 로그인 필요')
def open_site(url):
 if sys.platform=='darwin':subprocess.Popen(['/usr/bin/open',url])
 elif sys.platform.startswith('linux'):subprocess.Popen(['xdg-open',url])
 else:os.startfile(url)
def start(a):
 if sys.platform.startswith('linux') and a not in WEB:
  terminal=shutil.which('x-terminal-emulator') or shutil.which('xterm')
  if not terminal:raise LinkError('x-terminal-emulator 또는 xterm 설치가 필요합니다.')
  if a=='Gemini':
   if not gemini_agent.CLI.is_file():raise LinkError('설치 및 진단에서 Gemini CLI를 설치하세요.')
   args=[sys.executable,'-B',str(BASE/'gemini_agent.py'),'--login']
  else:args=[str(sessions.locate(a))]+(['login'] if a=='GPT' else ['auth','login'])
  subprocess.Popen([terminal,'-e',*args],cwd=Path.home())
  return '터미널에서 로그인을 완료하세요.'
 if sys.platform=='darwin' and a not in WEB:
  subprocess.Popen(['/usr/bin/open','-a','Terminal',str(BASE/(a+'.command'))])
  return '터미널과 브라우저에서 계정 인증을 완료하세요.'
 if a in WEB:
  open_site(WEB[a])
  return '공식 사이트에서 앱을 열고 계정과 GitHub 예약을 확인하세요.'
 if a=='Gemini':
  if not shutil.which('node') or not shutil.which('npm'):raise LinkError('Node.js와 npm 설치 후 앱을 다시 시작하세요.')
  if not gemini_agent.CLI.is_file():
   os.startfile(str(BASE/'GeminiSetup.cmd'))
  else:
   subprocess.Popen([str(BASE/'runtime'/'python.exe'),'-B','-E','-s','-X','utf8',str(BASE/'gemini_agent.py'),'--login'],env=env(),cwd=BASE,creationflags=getattr(subprocess,'CREATE_NEW_CONSOLE',0))
  return 'Sign in with Google 선택 → 브라우저 인증 → CLI에서 /quit 입력'
 p=sessions.locate(a)
 args=['login'] if a=='GPT' else ['auth','login']
 subprocess.Popen([str(p),*args],env=env(),cwd=Path.home(),creationflags=getattr(subprocess,'CREATE_NEW_CONSOLE',0))
 return '기본 브라우저에서 '+NAMES[a]+' 계정 인증을 마치세요.'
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
   else:
    if not shutil.which('node') or not shutil.which('npm'):
     if mb.askyesno('설치 필요','Node.js 22 또는 24 및 npm이 필요합니다. 설치 페이지를 열까요?',parent=w):open_site(INSTALL[a])
     return
    path='Gemini CLI · 최초 실행 시 npm으로 설치 후 Google 계정 인증'
   if not mb.askyesno('계정 로그인',path+'\n공식 로그인 절차를 시작할까요?',parent=w):return
  try:app.note.set(start(a));due[a]=0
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
 button(bottom,'새로고침',refresh,'#e6ebf3',size=12).pack(side='right')
 repo=label(bottom,'',12,True);repo.pack(side='left',padx=10)
 label(w,'피클·뮤즈는 외부 앱 로그인과 별도 예약이 필요합니다. 회신 시각은 계정 인증을 보장하지 않습니다.',12,fg=GRAY,wraplength=540,justify='left').pack(anchor='w',padx=23,pady=5)
 label(w,'',12,fg='#116b65',textvariable=app.note,wraplength=555).pack(pady=4)
 def tick():
  while not result.empty():
   a,r=result.get();running.discard(a);states[a]=r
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
