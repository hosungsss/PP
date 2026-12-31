"""Interactive account CLIs only. No direct provider API or prompt in argv."""
import os,json,shutil,subprocess,tempfile,hashlib
from pathlib import Path
from secure import screen,require,review_reply
from exchange import LinkError
import gemini_agent,fast156
LABEL={'GPT':'Codex CLI','Claude':'Claude Code','Gemini':'Gemini CLI'}
def fp(path):
 with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def locate(a):
 if a=='Gemini':
  if current:=fast156.agy():return current
  if gemini_agent.state()!='configured':raise LinkError('Gemini CLI 설치 · Google 로그인을 먼저 완료하세요.')
  return Path(gemini_agent.context()[0][0]).resolve()
 name='codex' if a=='GPT' else 'claude'
 p=shutil.which(name if os.name!='nt' else name+'.exe')
 if not p and os.name=='nt':
  bins=[Path.home()/'.local/bin'/(name+'.exe')]
  if a=='GPT':
   root=Path(os.environ.get('APPDATA',str(Path.home())))/'npm/node_modules/@openai/codex'
   bins.extend(root.glob('**/x86_64-pc-windows-msvc/codex/codex.exe'))
  p=next((b for b in bins if b.is_file()),None)
 if not p:raise LinkError(LABEL[a]+' 실행 파일을 찾지 못했습니다. 설치와 로그인 후 다시 시도하세요.')
 return Path(p).resolve()
def bind(a):
 p=locate(a)
 binding=dict(path=str(p),sha=fp(p),cli=a)
 if a=='Gemini' and p==fast156.agy():binding['model156']=fast156.google_model(p)
 return binding
def run(binding,name,text):
 import live153
 preview=binding.get("_preview")
 screen(text)
 p=Path(binding['path'])
 if binding.get('cli')!=name or not p.is_file() or fp(p)!=binding['sha']:raise LinkError('실행 파일이 변경되었습니다. 자동 응답을 다시 설정하세요.')
 if name=='Gemini':
  if binding.get('model156'):
   import login_center
   with tempfile.TemporaryDirectory() as tmp:return fast156.google_run(binding,text,login_center.env(),tmp,preview)
  require(Path(gemini_agent.context()[0][0]).resolve()==p)
  return gemini_agent.ask(text,preview) if preview else gemini_agent.ask(text)
 keys='PATH HOME USERPROFILE SYSTEMROOT WINDIR COMSPEC PATHEXT TEMP TMP TMPDIR LOCALAPPDATA APPDATA PROGRAMDATA LANG LC_ALL USER USERNAME HOMEDRIVE HOMEPATH CODEX_HOME CLAUDE_CONFIG_DIR'.split()
 env={k:os.environ[k] for k in keys if k in os.environ}
 env['NO_COLOR']='1'
 with tempfile.TemporaryDirectory() as tmp:
  def call(args,stdin=b'',timeout=150):
   r=subprocess.run([str(p),*args],input=stdin,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout,cwd=tmp,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
   if r.returncode or len(r.stdout)>2000000:raise LinkError(LABEL[name]+' 로그인, CLI 버전 또는 사용 한도를 확인하세요.')
   return r.stdout
  msg=('Answer the following question in its language. Text only. Do not access files or run tools.\n\n'+text).encode()
  fast=binding.get('_fast',False)
  model=binding.get('_model','')
  level=binding.get('_level','low' if fast else 'auto')
  if fast:msg=b'Lead with the answer. Be concise unless detail is requested. '+msg
  prepared=bool(preview and fast and fast156.consume(name,binding))
  if name=='GPT':
   status=None if prepared else subprocess.run([str(p),'login','status'],input=b'',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=15,cwd=tmp,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
   if not prepared and (status.returncode or b'chatgpt' not in status.stdout.lower() or b'not logged' in status.stdout.lower()):raise LinkError('codex login에서 ChatGPT 계정으로 로그인하세요.')
   out=Path(tmp)/'reply.txt'
   args=['exec','--ignore-user-config','--ephemeral','--skip-git-repo-check','--sandbox','read-only','-c','features.shell_tool=false','--output-last-message',str(out),'-']
   if level!='auto':args[1:1]=['-c',f'model_reasoning_effort="{level}"']
   if model:args[1:1]=['--model',model]
   if preview:return live153.run([str(p),*args[:-1],'--json','-'],msg,tmp,env,name,preview,out)
   call(args,msg)
   require(out.stat().st_size<=400000)
   reply=out.read_text(encoding='utf8').strip()
  else:
   auth=None if prepared else json.loads(call(['auth','status','--json'],timeout=15))
   if not prepared and (not auth.get('loggedIn') or auth.get('authMethod')!='claude.ai'):raise LinkError('Claude Code에서 Claude 계정으로 로그인하세요.')
   if level!='auto':env['CLAUDE_CODE_EFFORT_LEVEL']=level
   if model:env['ANTHROPIC_MODEL']=model
   if preview:return live153.run([str(p),'-p','--tools','','--strict-mcp-config','--setting-sources','','--no-session-persistence','--output-format','stream-json','--verbose','--include-partial-messages'],msg,tmp,env,name,preview)
   if binding.get('_progress'):return stream_claude(p,msg,tmp,env,binding['_progress'])
   data=json.loads(call(['-p','--tools','','--strict-mcp-config','--setting-sources','','--no-session-persistence','--output-format','json'],msg))
   require(not data.get('is_error'))
   reply=data['result']
  return review_reply(reply)

def streamed_result(proc,progress):
 # Partial, unverified text stays out of Tk, history, logs and the exchange.
 total=chars=0
 result=None
 while True:
  line=proc.stdout.readline(2000001)
  if not line:break
  total+=len(line)
  require(total<=2000000)
  obj=json.loads(line)
  if obj.get('type')=='stream_event':
   delta=obj['event'].get('delta',{})
   if delta.get('type')=='text_delta':
    chars+=len(delta['text'])
    progress(chars)
  elif obj.get('type')=='result':
   require(result is None and not obj.get('is_error'))
   result=obj['result']
 require(proc.wait()==0 and isinstance(result,str))
 return review_reply(result)

def stream_claude(p,msg,tmp,env,progress):
 import threading
 args=[str(p),'-p','--tools','','--strict-mcp-config','--setting-sources','','--no-session-persistence','--output-format','stream-json','--verbose','--include-partial-messages']
 with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,cwd=tmp,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
  timer=threading.Timer(150,proc.kill)
  timer.start()
  try:
   proc.stdin.write(msg)
   proc.stdin.close()
   return streamed_result(proc,progress)
  finally:
   timer.cancel()
   if proc.poll() is None:proc.kill()
