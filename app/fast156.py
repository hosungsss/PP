"""Single-use preflight tickets. No drafts, credentials or model output are cached."""
from pathlib import Path
import json, os, re, shutil, subprocess, tempfile, threading, time
from exchange import LinkError

_lock=threading.Lock()
_tickets={}
_generation={}


def agy():
    p=shutil.which('agy.exe' if os.name=='nt' else 'agy')
    if p and Path(p).is_file():return Path(p).resolve()
    for root in (Path.home()/'.local/bin',Path.home()/'.antigravity/antigravity/bin'):
        p=root/('agy.exe' if os.name=='nt' else 'agy')
        if p.is_file():return p.resolve()
    return None


def command(p,args,env):
    with tempfile.TemporaryDirectory() as tmp:
        return subprocess.run([str(p),*args],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
          stderr=subprocess.DEVNULL,cwd=tmp,env=env,timeout=12,
          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


def google_models(p):
    import login_center
    r=command(p,['models'],login_center.env())
    models=re.findall(r'(?<![\w-])gemini-[a-z0-9][a-z0-9.-]*',r.stdout.decode('utf8','replace').lower())
    candidates=[m.rstrip('.') for m in models if not any(x in m for x in ('orchestrator','image','audio','embedding'))]
    if r.returncode or not candidates:raise LinkError('Antigravity에서 사용 가능한 Gemini 모델을 찾지 못했습니다.')
    return list(dict.fromkeys(candidates))


def google_model(p):
    return min(google_models(p),key=lambda m:('flash' not in m,'low' not in m))


def invalidate(name):
    with _lock:
        _generation[name]=_generation.get(name,0)+1
        _tickets.pop(name,None)


def signature(name,b):
    p=Path(b['path'])
    base=Path(os.getenv('CODEX_HOME',Path.home()/'.codex')) if name=='GPT' else Path(os.getenv('CLAUDE_CONFIG_DIR',Path.home()/'.claude'))
    auth=base/('auth.json' if name=='GPT' else '.credentials.json')
    def stamp(path):
        try:
            s=path.stat()
            return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns
        except OSError:return None
    return (str(p),b['sha'],stamp(p),str(base),stamp(auth),_generation.get(name,0))


def prepare(name,b):
    if name not in ('GPT','Claude') or b.get('cli')!=name:return
    with _lock:
        old=_tickets.get(name)
        if old and time.monotonic()-old['time']<12:return
        ticket=dict(time=time.monotonic(),done=threading.Event(),ok=False)
        _tickets[name]=ticket
    def probe():
        import sessions,login_center
        try:
            sig=signature(name,b)
            if sessions.locate(name)!=Path(b['path']) or sessions.fp(b['path'])!=b['sha']:return
            code,_=login_center.check(name)
            ticket.update(ok=code=='ok' and sig==signature(name,b),sig=sig)
        except Exception:pass
        finally:ticket['done'].set()
    threading.Thread(target=probe,daemon=True).start()


def consume(name,b):
    with _lock:t=_tickets.pop(name,None)
    if not t or not t['done'].wait(.15):return False
    return bool(t['ok'] and time.monotonic()-t['time']<12 and t['sig']==signature(name,b))


def google_run(binding,text,env,tmp,preview):
    import live153
    p=Path(binding['path'])
    if p!=agy() or not re.fullmatch(r'gemini-[a-z0-9.-]+',binding['model156']):
        raise LinkError('Google 웹 로그인을 다시 연결하세요.')
    settings={'toolPermission':'strict','allowNonWorkspaceAccess':False,'agentMode':''}
    args=[str(p),'--model',binding['model156'],'--settings',json.dumps(settings),
          '--disable-slash-commands','--input-format','stream-json','--output-format','stream-json']
    if binding.get('_level','auto')!='auto':args+=['--effort',binding['_level']]
    prefix='Answer in the user language, text only. No tools, files, web or commands. '
    if binding.get('_fast'):prefix+='Lead with a concise answer. '
    msg=json.dumps({'event':'user','message':{'content':prefix+'\n\n'+text}}).encode()+b'\n'
    return live153.run(args,msg,tmp,env,'Antigravity',preview or (lambda _:None))


def warm(ch):
    if not ch.d.get('fast156',True) or ch.app.h.get('paused120'):return
    bindings=ch.d.get('direct154',{})
    if single:=ch.d.get('web153'):bindings={single['cli']:single}
    for name,b in bindings.items():prepare(name,dict(b))


def busy(ch,name):
    return sum(k[:3]==('web',id(ch.d),name) for k in ch.app.locks.keys() if isinstance(k,tuple))


def google_help():
    import login_center
    login_center.open_site('https://antigravity.google/docs/cli/')
