"""Local pairing and per-client configuration. Never edits client config files."""
from pathlib import Path
import sys, json
from filelock import FileLock
from secure import Vault, require, digest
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

def pair(owner,agent):
    name=agent.d['name']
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
            print('등록 완료',client)
    folder=root/'client-config'
    settings(folder)
    print('설정 조각 저장 위치',folder)

if __name__=='__main__':
    settings(Path.home()/'.ppalli080'/'client-config')
