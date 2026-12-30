"""Interactive account CLIs only. No direct provider API or prompt in argv."""
import os,json,shutil,tempfile,hashlib
from pathlib import Path
import procs as subprocess  # 취소·시간 초과 시 CLI가 띄운 하위 프로세스까지 종료한다
from secure import screen,require,review_reply
from exchange import LinkError
import gemini_agent
LABEL={'GPT':'Codex CLI','Claude':'Claude Code','Gemini':'Gemini CLI'}
def fp(path):
 with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def locate(a):
 if a=='Gemini':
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
 return dict(path=str(p),sha=fp(p),cli=a)
def run(binding,name,text):
 screen(text)
 p=Path(binding['path'])
 if binding.get('cli')!=name or not p.is_file() or fp(p)!=binding['sha']:raise LinkError('실행 파일이 변경되었습니다. 자동 응답을 다시 설정하세요.')
 if name=='Gemini':
  require(locate(name)==p)
  return gemini_agent.ask(text)
 keys='PATH HOME USERPROFILE SYSTEMROOT WINDIR COMSPEC PATHEXT TEMP TMP TMPDIR LOCALAPPDATA APPDATA PROGRAMDATA LANG LC_ALL USER USERNAME HOMEDRIVE HOMEPATH CODEX_HOME CLAUDE_CONFIG_DIR'.split()
 env={k:os.environ[k] for k in keys if k in os.environ}
 env['NO_COLOR']='1'
 with tempfile.TemporaryDirectory() as tmp:
  def call(args,stdin=b'',timeout=150):
   r=subprocess.run([str(p),*args],input=stdin,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout,cwd=tmp,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
   if r.returncode or len(r.stdout)>2000000:raise LinkError(LABEL[name]+' 로그인, CLI 버전 또는 사용 한도를 확인하세요.')
   return r.stdout
  msg=('Answer the following question in its language. Text only. Do not access files or run tools.\n\n'+text).encode()
  if name=='GPT':
   status=subprocess.run([str(p),'login','status'],input=b'',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=15,cwd=tmp,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
   if status.returncode or b'chatgpt' not in status.stdout.lower():raise LinkError('codex login에서 ChatGPT 계정으로 로그인하세요.')
   out=Path(tmp)/'reply.txt'
   call(['exec','--ignore-user-config','--ephemeral','--skip-git-repo-check','--sandbox','read-only','-c','features.shell_tool=false','--output-last-message',str(out),'-'],msg)
   require(out.stat().st_size<=400000)
   reply=out.read_text(encoding='utf8').strip()
  else:
   auth=json.loads(call(['auth','status','--json'],timeout=15))
   if not auth.get('loggedIn') or auth.get('authMethod')!='claude.ai':raise LinkError('Claude Code에서 Claude 계정으로 로그인하세요.')
   data=json.loads(call(['-p','--tools','','--strict-mcp-config','--setting-sources','','--no-session-persistence','--output-format','json'],msg))
   require(not data.get('is_error'))
   reply=data['result']
  return review_reply(reply)
