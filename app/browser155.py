"""Official browser handoffs only. No session scraping or password entry."""
import json, subprocess, tempfile, threading, time
from pathlib import Path
from exchange import LinkError

_lock=threading.Lock()
_active=set()
_epoch={}

def generation(name):
    with _lock:return _epoch.get(name,0)

_failed=set()
_google=False
_until=0
_errors={}
_sending={}
_stamp=None

def legacy_stamp():
    import gemini_agent
    try:
        p=gemini_agent.PROFILE/'.gemini'/'oauth_creds.json'
        s=p.stat()
        if s.st_size and p.is_file():return (s.st_ino,s.st_size,s.st_mtime_ns)
    except OSError:pass
    return None

def reserve(name):
    with _lock:
        if name in _active:return False
        _sending[name]=_sending.get(name,0)+1
        return True

def release(name):
    with _lock:
        _sending[name]-=1
        if not _sending[name]:del _sending[name]


def status(name):
    with _lock:
        if name in _active:return 'pending','브라우저 인증 진행 중'
        if name in _failed:return 'err',_errors.get(name,'웹 인증 미완료 · 다시 로그인')
        if name=='Gemini' and _google and _stamp and _stamp==legacy_stamp() and time.monotonic()<_until:return 'ok','Google 인증 완료'
    return None

def verified(name):
    with _lock:
        if name not in _active:
            _failed.discard(name)
            _errors.pop(name,None)


def pending(name):
    with _lock:return name in _active


def forget_legacy():
    global _google
    with _lock:_google=False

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
            expired=threading.Event()
            def expire():
                expired.set()
                proc.kill()
            timer=threading.Timer(175,expire)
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
            except Exception:
                if expired.is_set():raise subprocess.TimeoutExpired('login',175) from None
                raise
            finally:
                timer.cancel()
                if proc.poll() is None:proc.kill()

def manual_google(args,env):
    # The official CLI owns the console. Never read the URL or the code.
    with tempfile.TemporaryDirectory() as temp:
        with subprocess.Popen(args,cwd=temp,env=env,creationflags=subprocess.CREATE_NEW_CONSOLE) as proc:
            try:
                if proc.wait(timeout=300):raise LinkError('Google 수동 인증 미완료')
            except subprocess.TimeoutExpired:
                proc.kill()
                raise


def start(name,env,manual=False):
    import sessions,gemini_agent,fast156
    fast156.invalidate(name)
    current=fast156.agy() if name=='Gemini' else None
    if manual and (not current or not hasattr(subprocess,'CREATE_NEW_CONSOLE')):
        raise LinkError('터미널에서 agy login --no-browser 실행 후 새로고침하세요.')
    if current:args=[str(current),'login']+(['--no-browser'] if manual else [])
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
        if _sending.get(name):raise LinkError('답변이 끝난 후 계정을 변경하세요.')
        _active.add(name)
        _epoch[name]=_epoch.get(name,0)+1
        _failed.discard(name)
        _errors.pop(name,None)
    def work():
        global _google,_until,_stamp
        success=False
        reason='웹 인증 미완료 · 기본 브라우저 확인'
        try:
            if manual:manual_google(args,env)
            else:handoff('Antigravity' if current else name,args,env)
            success=True
        except FileNotFoundError:reason='로그인 도구 없음 · 설치 경로를 확인하세요.'
        except PermissionError:reason='실행 권한 없음 · 설치 경로를 확인하세요.'
        except subprocess.TimeoutExpired:reason='인증 시간 만료 · 다시 시도하세요.'
        except LinkError as e:reason=str(e)
        except Exception:reason='로그인 도구 실행 오류 · 설치 및 진단을 확인하세요.'
        finally:
            with _lock:
                _active.discard(name)
                _epoch[name]=_epoch.get(name,0)+1
                if not success:
                    _failed.add(name)
                    _errors[name]=reason
                if name=='Gemini':
                    _google=bool(success and not current)
                    _stamp=legacy_stamp() if _google else None
                    _until=time.monotonic()+3600 if _google else 0
    try:threading.Thread(target=work,daemon=True).start()
    except RuntimeError:
        with _lock:
            _active.discard(name)
            _epoch[name]+=1
        raise LinkError('인증 작업을 시작하지 못했습니다. 다시 시도하세요.') from None
    if manual:return '별도 Google CLI 창에서 인증 후 새로고침하세요.'
    return '기본 브라우저에서 '+{'GPT':'ChatGPT','Claude':'Claude','Gemini':'Google'}[name]+' 인증을 완료하세요.'
