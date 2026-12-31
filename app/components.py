"""Interactive, fixed-package setup. No account secrets in logs."""
import os,sys,shutil,subprocess,tempfile,time,threading,queue
from pathlib import Path
from tkinter import ttk,messagebox as mb
import tkinter as tk
import sessions,gemini_agent,login_center
BASE=Path(__file__).resolve().parent
LINUX=sys.platform.startswith('linux')
MAC=sys.platform=='darwin'
WIN={'Node.js':'OpenJS.NodeJS.LTS','Codex CLI':'OpenAI.Codex','Claude Code':'Anthropic.ClaudeCode'}
BREW={'Node.js':'node@24','Codex CLI':'codex','Claude Code':'claude-code','GitHub CLI':'gh','Google Drive':'rclone'}
NAMES=['Node.js','Codex CLI','Claude Code','Gemini CLI']+(['GitHub CLI','Google Drive'] if MAC or LINUX else [])
def paths():
 if LINUX:extra=[str(Path.home()/'.local/bin')]
 elif MAC:extra=['/opt/homebrew/opt/node@24/bin','/usr/local/opt/node@24/bin','/opt/homebrew/bin','/usr/local/bin',str(Path.home()/'.local/bin')]
 else:
  extra=[str(Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'nodejs'),str(Path.home()/'.local/bin')]
  if 'LOCALAPPDATA' in os.environ:extra.append(str(Path(os.environ['LOCALAPPDATA'])/'Microsoft/WinGet/Links'))
 os.environ['PATH']=os.pathsep.join(dict.fromkeys([x for x in extra if Path(x).is_dir()]+os.environ.get('PATH','').split(os.pathsep)))
def call(args,timeout=15,cwd=None):
 p=subprocess.run([str(x) for x in args],cwd=cwd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 if p.returncode:raise RuntimeError('종료 코드 '+str(p.returncode))
 return p.stdout.decode('utf8','replace').strip()
def probe(n):
 paths()
 try:
  if n=='Gemini CLI':
   if not gemini_agent.CLI.is_file():return False,'설치 필요'
   cmd,_=gemini_agent.context()
   if gemini_agent.VERSION not in call(cmd+['--version'],35):return False,'버전 확인 필요'
   return True,gemini_agent.VERSION
  if n=='Node.js':
   v=call(['node','--version'])
   return (int(v.lstrip('v').split('.')[0])>=22 and bool(shutil.which('npm')),v+' · npm '+('확인' if shutil.which('npm') else '없음'))
  if n in ('Codex CLI','Claude Code'):exe=sessions.locate('GPT' if n=='Codex CLI' else 'Claude')
  else:exe=BREW[n]
  return True,call([exe,'--version']).splitlines()[0][:38]
 except Exception:return False,'설치 또는 복구 필요'
def install(n):
 if n=='Gemini CLI':
  if not probe('Node.js')[0]:raise RuntimeError('Node.js와 npm 필요')
  root=BASE/'gemini-runtime'
  with tempfile.TemporaryDirectory(dir=root) as t:
   tmp=Path(t)
   for f in ['package.json','package-lock.json']:shutil.copy2(root/f,tmp/f)
   args=['ci','--ignore-scripts','--no-audit','--no-fund','--prefer-online']
   if MAC or LINUX:cmd=[shutil.which('npm')]
   else:
    npm=Path(shutil.which('node')).parent/'node_modules/npm/bin/npm-cli.js'
    if not npm.is_file():raise RuntimeError('Node.js 기본 npm 필요')
    cmd=[shutil.which('node'),npm]
   call(cmd+args,420,tmp)
   mod=root/'node_modules';old=tmp/'previous'
   if mod.exists():mod.rename(old)
   try:
    (tmp/'node_modules').rename(mod)
    if not probe(n)[0]:raise RuntimeError('Gemini 검증 실패')
   except Exception:
    if mod.exists():mod.rename(tmp/'broken')
    if old.exists():old.rename(mod)
    raise
 elif LINUX:raise RuntimeError('Linux에서는 해당 도구를 별도 설치한 뒤 다시 진단하세요.')
 elif MAC:
  if not shutil.which('brew'):raise RuntimeError('Homebrew 필요')
  call(['brew','install']+(['--cask'] if n in ('Codex CLI','Claude Code') else [])+[BREW[n]],900)
 else:
  if not shutil.which('winget'):raise RuntimeError('Windows 앱 설치 관리자 필요')
  call(['winget','install','--id',WIN[n],'--exact','--source','winget','--accept-source-agreements','--accept-package-agreements','--disable-interactivity'],900)
 paths()
def batch(names,emit):
 for i,n in enumerate(names):
  for attempt in [1,2]:
   emit(n,'설치 중' if attempt==1 else '다시 감지 후 1회 복구 중',i)
   try:
    if not probe(n)[0]:install(n)
    ok,v=probe(n)
    if not ok:raise RuntimeError('설치 후 경로 확인 필요')
    emit(n,'완료 · '+v,i+1);break
   except Exception as ex:
    if attempt==2:emit(n,'미완료 · '+(str(ex) if isinstance(ex,RuntimeError) else type(ex).__name__),i+1)
    else:time.sleep(1)
def show(app):
 from desktop import frame,button,label,popup,GOLD,GRAY
 old=getattr(app,'installer',None)
 if old and old.winfo_exists():old.lift();return
 w=app.installer=popup(app.root,'설치 및 진단','600x650');w.minsize(560,620)
 label(w,'구성 요소 설치 및 진단',21,True).pack(anchor='w',padx=24,pady=(21,5))
 label(w,'개인용 Google은 Antigravity CLI를 사용합니다. Gemini CLI는 기업용입니다.',13,fg=GRAY).pack(anchor='w',padx=24,pady=6)
 button(w,'Google 개인 계정 · Antigravity CLI 공식 설치 안내',login_center.fast156.google_help,size=12).pack()
 box=frame(w);box.pack(fill='x',padx=22)
 values={};labels={};checks={};missing=set()
 for n in NAMES:
  row=frame(box);row.pack(fill='x',pady=4)
  values[n]=tk.BooleanVar(w)
  checks[n]=tk.Checkbutton(row,text='Gemini CLI (기업용 선택)' if n=='Gemini CLI' else n,variable=values[n],bg='white',anchor='w');checks[n].pack(side='left')
  labels[n]=label(row,'확인 중',12);labels[n].pack(side='right')
 status=label(w,'',13,True);status.pack(pady=(12,6))
 bar=ttk.Progressbar(w,mode='determinate');bar.pack(fill='x',padx=24)
 auth=label(w,'',12,fg=GRAY,wraplength=535,justify='left');auth.pack(pady=10)
 q=queue.Queue()
 def run(names):
  if app.installing:return
  if names:
   if LINUX:
    if any(n!='Gemini CLI' for n in names) or not probe('Node.js')[0]:
     return mb.showinfo('Linux 설치','Node.js 22 이상과 npm, gh, rclone, Codex CLI, Claude Code 중 필요한 도구를 먼저 설치하세요. 다시 진단한 후 Gemini CLI만 선택해 설치할 수 있습니다.',parent=w)
   if 'Gemini CLI' in names and checks['Node.js']['state']!='disabled' and 'Node.js' not in names:names.insert(0,'Node.js')
   if not mb.askyesno('선택 항목 설치',', '.join(names)+'\n'+('npm' if LINUX else 'Homebrew 및 npm' if MAC else 'WinGet 및 npm')+'으로 내려받습니다. 설치 시 패키지 및 저장소 약관에 동의하며 시스템 도구가 추가 또는 업데이트될 수 있습니다. 계속할까요?',parent=w):return
  app.installing=True
  for b in controls:b.config(state='disabled')
  for b in checks.values():b.config(state='disabled')
  bar.config(maximum=len(names or NAMES),value=0)
  status.config(text='설치 준비 중' if names else '구성 요소 감지 중')
  def work():
   try:
    if names:batch(names,lambda *x:q.put(('step',x)))
    for i,n in enumerate(NAMES):
     ok,v=probe(n);q.put(('probe',(n,ok,v,None if names else i+1)))
    states=[]
    for a in ('GPT','Claude','Gemini'):
     try:r=login_center.check(a)[1]
     except Exception:r='확인 실패'
     states.append(a+' · '+r)
    q.put(('auth','   /   '.join(states)))
   finally:q.put(('done',None))
  threading.Thread(target=work,daemon=True).start()
 def tick():
  while not q.empty():
   k,x=q.get()
   if k=='step':
    n,t,i=x;labels[n].config(text=t);bar['value']=i;status.config(text=n+'  '+t+' (%d/%d)'%(i,bar['maximum']))
   elif k=='probe':
    n,ok,v,i=x
    if ok:missing.discard(n)
    else:missing.add(n)
    values[n].set(not ok and n!='Gemini CLI')
    if i:bar['value']=i
    if i or ok or not labels[n]['text'].startswith('미완료'):labels[n].config(text=('준비됨 · ' if ok else '')+v)
    labels[n].config(fg='#08775c' if ok else '#ad4939')
   elif k=='auth':auth.config(text=x)
   else:
    app.installing=False
    for b in controls:b.config(state='normal')
    for n,b in checks.items():b.config(state='normal' if n in missing else 'disabled')
    status.config(text='진단 완료 · 미준비 %d개'%len(missing))
  w.after(150,tick)
 def begin():
  names=[n for n in NAMES if values[n].get()]
  if names:run(names)
  else:status.config(text='설치할 항목이 없습니다.')
 controls=[button(w,'선택한 항목 일괄 설치',begin,GOLD),button(w,'다시 진단',lambda:run([]),'#eff2f7'),button(w,'통합 로그인 센터',lambda:(w.destroy(),login_center.show(app)),'#eff2f7')]
 for b in controls:b.pack(fill='x',padx=24,pady=3)
 w.protocol('WM_DELETE_WINDOW',lambda:mb.showinfo('진단 중','현재 작업 완료 후 닫아 주세요.',parent=w) if app.installing else w.destroy())
 tick();run([])
paths()
