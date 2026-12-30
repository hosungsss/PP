"""One request per local Gemini CLI worker. No keys, prompts or answers in process arguments."""
from pathlib import Path
import json, os, shutil, sys, tempfile
import procs as subprocess  # 취소·시간 초과 시 CLI가 띄운 하위 프로세스까지 종료한다
from secure import require,screen,valid,digest,unpack, timestamp,review_reply
from approval import process

BASE=Path(__file__).resolve().parent
CLI=BASE/'gemini-runtime/node_modules/@google/gemini-cli/bundle/gemini.js'
PROFILE=Path.home()/'.ppalli080'/'gemini-login'
CONFIG=PROFILE/'.gemini'/'settings.json'
VERSION='0.74.1'
POLICY='[[rule]]\ntoolName = "*"\ndecision = "deny"\npriority = 999\n'

def state():
    if not shutil.which('node') or not CLI.is_file():return 'install'
    try:
        data=json.loads(CONFIG.read_text(encoding='utf-8-sig'))
        if data['security']['auth']['selectedType']!='oauth-personal':return 'login'
        if data.get('hooks') or data.get('mcpServers'):return 'config'
        return 'configured'
    except Exception:return 'login'

def context():
    node=shutil.which('node')
    require(node and CLI.is_file())
    pkg=json.loads((CLI.parent.parent/'package.json').read_bytes())
    require(pkg['name']=='@google/gemini-cli' and pkg['version']==VERSION)
    PROFILE.mkdir(parents=True,exist_ok=True,mode=0o700)
    require(PROFILE.resolve()==PROFILE and not PROFILE.is_symlink())
    allowed='PATH HOME USERPROFILE SYSTEMROOT WINDIR COMSPEC PATHEXT TEMP TMP TMPDIR LOCALAPPDATA APPDATA PROGRAMDATA LANG LC_ALL TERM DISPLAY WAYLAND_DISPLAY XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS USER USERNAME SHELL'.split()
    env={k:os.environ[k] for k in allowed if k in os.environ}
    env.update(GEMINI_CLI_HOME=str(PROFILE),NO_COLOR='1')
    return [node,str(CLI)],env

def setup(mode):
    cmd,env=context()
    if mode=='--check':
        for flag in ['--version','--help']:
            out=subprocess.check_output(cmd+[flag],env=env,cwd=PROFILE,timeout=45).decode()
            require(VERSION in out if flag=='--version' else all(k in out for k in ('--admin-policy','--output-format','--prompt','--allowed-mcp-server-names')))
        print('CLI',VERSION,'OK |',state())
        return
    require(mode=='--login')
    print('Google 계정으로 로그인한 뒤 /quit 로 종료하세요. 이 창에서 질문을 입력할 필요는 없습니다.',flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(cmd,cwd=tmp,env=env,check=True,start_new_session=False)  # 대화형 로그인은 현재 터미널을 쓴다

def ask(text):
    screen(text)
    require(len(text)<=10000 and state()=='configured')
    cmd,env=context()
    with tempfile.TemporaryDirectory() as tmp:
        policy=Path(tmp)/'relay-deny.toml'
        policy.write_text(POLICY,encoding='utf8')
        args=cmd+['--admin-policy',str(policy),'--allowed-mcp-server-names','relay_none',
                  '--output-format','json','--prompt','Answer only the preceding user text. No tools, file access or commands. Answer in the language of the question.']
        proc=subprocess.run(args,cwd=tmp,env=env,input=text.encode('utf8'),
                            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=100,check=True)
        require(len(proc.stdout)<=2000000)
        output=json.loads(proc.stdout)
        require(not output.get('error') and output.get('stats',{}).get('tools',{}).get('totalCalls',0)==0)
        answer=output['response']
        return review_reply(answer)

def execute(v,e,uid,confirm):
    require(v.d['name']=='Gemini' and valid(uid) and e.spec==v.d['route'])
    require(uid not in v.d.get('gemini_attempts',{}) and uid not in v.d['used'],'REPLAY')
    require(state()=='configured')
    def disclosure(title,task):
        return confirm('Google Gemini에 질문 전송 · 사용량 또는 비용 발생 가능',task)
    opened=process(v,e,'read',uid,None,disclosure)
    if opened['status']!='approved':return opened
    # Reserve before invoking the provider. Never retry uncertain calls automatically.
    x=e.read('inbox',uid)
    require(digest(x)==v.d['granted'][uid])
    task=unpack(v,x,uid,'Owner')
    v.d.setdefault('gemini_attempts',{})[uid]=timestamp()
    v.event('gemini_call_approved',uid)
    try:
        answer=ask(task)
        result=process(v,e,'reply',uid,answer,confirm)
        if result['status']=='cancelled':result={'status':'discarded'}
        v.event('gemini_'+result['status'],uid)
        return result
    except Exception:
        v.event('gemini_failed',uid)
        raise

if __name__=='__main__':
    if sys.argv[1] in ('--check','--login'):
        setup(sys.argv[1])
    else:
        from approval import gui
        try:
            uid=sys.argv[1]
            require(valid(uid))
            result=gui('Gemini','direct',uid,None)
            sys.exit({'written':0,'cancelled':2,'discarded':4}.get(result['status'],3))
        except Exception:sys.exit(3)
