"""Local pairing and per-client configuration. Never edits client config files."""
from pathlib import Path
import sys, json
from filelock import FileLock
from secure import Vault, require, digest
import keys
from exchange import Exchange

CLIENTS={'Gemini':'Gemini CLI','Claude':'Claude Desktop','GPT':'Codex'}
def settings(folder):
    script=str(Path(__file__).resolve().with_name('relay_mcp.py'))
    exe=str(Path(sys.executable).with_name('python.exe') if sys.platform=='win32' else Path(sys.executable).absolute())
    folder.mkdir(parents=True,exist_ok=True)
    for name in CLIENTS:
        args=['-X','utf8',script,name]
        if name=='GPT':
            txt='[mcp_servers.ppalli080_native_gpt]\ncommand = '+json.dumps(exe,ensure_ascii=False)+'\nargs = '+json.dumps(args,ensure_ascii=False)+'\ntool_timeout_sec = 150\n'
            path=folder/'Codex.toml'
        else:
            item=dict(command=exe,args=args)
            if name=='Gemini':item.update(timeout=150000,trust=False)
            txt=json.dumps({'mcpServers':{'ppalli080_native_'+name.lower():item}},ensure_ascii=False,indent=2)
            path=folder/(name+'.json')
        require(not path.is_symlink())
        path.write_text(txt,encoding='utf8')

def reconcile(owner,agent):
    """Bring two local profiles back in step after a key rotation, also one that was interrupted.
    A side is updated only when the key it still holds is one the other side has itself retired."""
    name=agent.d['name']
    for holder,other,label in ((agent,owner,'Owner'),(owner,agent,name)):
        known=holder.d['peers'].get(label)
        if known and known!=other.public() and digest(known) in (other.d.get('retired_fps') or []):
            keys.replace_peer(holder,other.public())

def rotate_all(owner,folder,*,grace=keys.GRACE):
    """Give Owner and every locally registered AI new exchange keys. All profiles are locked first, in a
    fixed order, so either every file is available or nothing is changed. Peers whose key lives on another
    computer block the rotation: they would stop working until the new key is exchanged by hand."""
    names=sorted(owner.d['peers'])
    require(names and all((folder/(n+'.vault')).is_file() for n in names),'REMOTE_PEER')
    locks=[];agents=[]
    try:
        for n in names:
            path=folder/(n+'.vault')
            lock=FileLock(str(path)+'.lock',timeout=5);lock.acquire();locks.append(lock)
            agents.append(Vault(path))
            require(agents[-1].d['name']==n)
        for agent in agents:reconcile(owner,agent)
        owner.d['rotating']=True
        keys.rotate_identity(owner,grace=grace)
        for agent in agents:
            keys.replace_peer(agent,owner.public(),grace=grace)
            keys.rotate_identity(agent,grace=grace)
            keys.replace_peer(owner,agent.public(),grace=grace)
        owner.d.pop('rotating',None)
        owner.event('rotation_finished')
    finally:
        for agent in agents:agent.close()
        for lock in reversed(locks):lock.release()
    return names

def heal(owner,folder):
    """Finish a rotation that stopped half way (power loss, crash). Called once when the app starts."""
    if not owner.d.get('rotating'):return
    for n in sorted(owner.d['peers']):
        path=folder/(n+'.vault')
        if not path.is_file():continue
        with FileLock(str(path)+'.lock',timeout=5):
            agent=Vault(path)
            try:reconcile(owner,agent)
            finally:agent.close()
    owner.d.pop('rotating',None)
    owner.event('rotation_healed')

def pair(owner,agent):
    name=agent.d['name']
    if name not in owner.d['peers'] and digest(agent.public()) in (owner.d.get('revoked') or []):
        keys.rotate_identity(agent,grace=0)  # 해제한 키는 다시 쓰지 않는다
    reconcile(owner,agent)
    require((name in CLIENTS or name in ('피클','뮤즈')) and owner.d['name']=='Owner' and owner.d['route'])
    require(agent.d['route'] in (None,owner.d['route']))
    require(owner.d['peers'].get(name,agent.public())==agent.public())
    require(agent.d['peers'].get('Owner',owner.public())==owner.public())
    agent.d['route']=owner.d['route']
    if 'Owner' not in agent.d['peers']:agent.trust(owner.public())
    if name not in owner.d['peers']:owner.trust(agent.public())
    agent.event('paired_local')
    owner.event('paired_'+name)

def setup(owner,root):
    require(owner.d['name']=='Owner' and owner.d['route'])
    Exchange(owner.d['route'])
    for name,client in CLIENTS.items():
        if input(client+' 연결 등록? YES / Enter 건너뛰기 > ')!='YES':continue
        path=root/(name+'.vault')
        with FileLock(str(path)+'.lock',timeout=0):
            new=not path.exists()
            agent=Vault(path,new=name if new else None)
            require(agent.d['name']==name)
            print(name,'공개키 지문',digest(agent.public()))
            pair(owner,agent)
            agent.close()
            print('등록 완료',client)
    folder=root/'client-config'
    settings(folder)
    print('설정 조각 저장 위치',folder)

if __name__=='__main__':
    settings(Path.home()/'.ppalli080'/'client-config')
