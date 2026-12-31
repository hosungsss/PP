"""Official browser handoffs only. No session scraping or password entry."""
import json, subprocess, tempfile, threading
from pathlib import Path
from exchange import LinkError

_lock=threading.Lock()
_active=set()
_failed=set()
_google=False

def status(name):
    with _lock:
        if name in _active:return 'pending','브라우저 인증 진행 중'
        if name in _failed:return 'err','웹 인증 미완료 · 기본 브라우저 확인 후 다시 로그인'
        if name=='Gemini' and _google:return 'ok','Google 인증 완료'
    return None

def rpc(proc,number,method,params):
    data=dict(jsonrpc='2.0',id=number,method=method,params=params)
    proc.stdin.write(json.dumps(data).encode()+b'\n')
    proc.stdin.flush()
    for _ in range(100):
        line=proc.stdout.readline(262145)
        if not line or len(line)>262144:break
        if not line.lstrip().startswith(b'{'):continue
        msg=json.loads(line)
        if msg.get('id')!=number or 'method' in msg:continue
        if 'error' in msg or 'result' not in msg:break
        return msg['result']
    raise LinkError('Google 브라우저 인증을 확인하지 못했습니다.')

def google(proc):
    hello=rpc(proc,1,'initialize',dict(protocolVersion=1,clientCapabilities={}))
    if not any(a.get('id')=='oauth-personal' for a in hello.get('authMethods',[])):
        raise LinkError('이 버전에서 Google 계정 인증을 제공하지 않습니다.')
    rpc(proc,2,'authenticate',dict(methodId='oauth-personal'))

def handoff(name,args,env):
    import gemini_agent
    with tempfile.TemporaryDirectory() as temp:
        with subprocess.Popen(args,cwd=temp,env=env,
                stdin=subprocess.PIPE if name=='Gemini' else subprocess.DEVNULL,
                stdout=subprocess.PIPE if name=='Gemini' else subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            timer=threading.Timer(175,proc.kill)
            timer.start()
            try:
                if name=='Gemini':
                    google(proc)
                    config=gemini_agent.CONFIG
                    if not config.exists():
                        config.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                        with config.open('x',encoding='utf8') as f:
                            json.dump({'security':{'auth':{'selectedType':'oauth-personal'}}},f)
                    if gemini_agent.state()!='configured':raise LinkError('전용 Google 프로필 설정 확인 필요')
                elif proc.wait()!=0:raise LinkError('웹 로그인 실패')
            finally:
                timer.cancel()
                if proc.poll() is None:proc.kill()

def start(name,env):
    import sessions,gemini_agent,fast156
    fast156.invalidate(name)
    current=fast156.agy() if name=='Gemini' else None
    if current:args=[str(current),'login']
    elif name=='Gemini':
        if not gemini_agent.CLI.is_file():raise LinkError('설치 및 진단에서 Gemini CLI를 설치하세요.')
        if gemini_agent.CONFIG.exists() and gemini_agent.state()!='configured':
            raise LinkError('기존 전용 Google 프로필 설정을 확인하세요.')
        args,env=gemini_agent.context()
        args=args+['--acp']
    else:
        args=[str(Path(sessions.locate(name)))]+(['login'] if name=='GPT' else ['auth','login'])
    with _lock:
        if name in _active:return '이미 브라우저 인증이 진행 중입니다.'
        _active.add(name)
        _failed.discard(name)
    def work():
        global _google
        success=False
        try:
            handoff('Antigravity' if current else name,args,env)
            success=True
        except Exception:pass
        finally:
            with _lock:
                _active.discard(name)
                if not success:_failed.add(name)
                if name=='Gemini':_google=success and not current
    threading.Thread(target=work,daemon=True).start()
    return '기본 브라우저에서 '+{'GPT':'ChatGPT','Claude':'Claude','Gemini':'Google'}[name]+' 인증을 완료하세요.'
