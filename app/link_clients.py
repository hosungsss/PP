"""Opt-in local setup, with conflict detection and backups. No network calls."""
import json,tomllib,os,sys,uuid
from pathlib import Path
from secure import atomic,require
from connectors import CLIENTS,settings

def paths(home):
    if sys.platform=='win32':claude=Path(os.environ['APPDATA'])/'Claude'
    elif sys.platform=='darwin':claude=home/'Library'/'Application Support'/'Claude'
    else:claude=home/'.config'/'Claude'
    return {'GPT':Path(os.environ.get('CODEX_HOME') or home/'.codex')/'config.toml',
            'Gemini':home/'.gemini'/'settings.json','Claude':claude/'claude_desktop_config.json'}

def unique(pairs):
    d=dict(pairs)
    require(len(d)==len(pairs))
    return d

def upgrade(old,new):
    require(isinstance(old,dict))
    for version in ('080','081','082','090','091','100','110','120','130','131','132','133','140','141','150','151','152','153','154','155','156','160','161','162','163','170','180','190','200','210','220','230','231','232','240','241','242','243','250'):
        prior=json.loads(json.dumps(new).replace('PpalliPpalli251','PpalliPpalli'+version))
        if old==prior and old!=new:return
    raise ValueError('기존 사용자 설정 유지')

def merge(name,target,folder):
    require(name in CLIENTS and not target.is_symlink())
    exists=target.exists()
    raw=target.read_bytes() if exists else b''
    txt=raw.decode('utf-8-sig')
    if name=='GPT':
        extra=(folder/'Codex.toml').read_text(encoding='utf8')
        current=tomllib.loads(txt)
        saved=current.get('mcp_servers',{}).get('ppalli080_native_gpt')
        if saved==tomllib.loads(extra)['mcp_servers']['ppalli080_native_gpt']:return '이미 등록됨'
        if saved is None:
            text=txt.rstrip()+'\n\n'+extra
        else:
            new=tomllib.loads(extra)['mcp_servers']['ppalli080_native_gpt']
            upgrade(saved,new)
            import re
            pattern=r'(?ms)^\[mcp_servers\.ppalli080_native_gpt\]\r?\n.*?(?=^\[|\Z)'
            def update(match):
                part=match.group()
                for k in ('command','args'):
                    part=re.sub('(?m)^'+k+r' = [^\r\n]+',lambda _:k+' = '+json.dumps(new[k],ensure_ascii=False),part)
                return part
            text=re.sub(pattern,update,txt)
        current.setdefault('mcp_servers',{})['ppalli080_native_gpt']=tomllib.loads(extra)['mcp_servers']['ppalli080_native_gpt']
        require(tomllib.loads(text)==current)
    else:
        conf=json.loads(txt,object_pairs_hook=unique) if txt.strip() else {}
        item=json.loads((folder/(name+'.json')).read_text(encoding='utf8'))['mcpServers']
        key='ppalli080_native_'+name.lower()
        entries=conf.setdefault('mcpServers',{})
        if entries.get(key)==item[key]:return '이미 등록됨'
        if key in entries:upgrade(entries[key],item[key])
        entries.update(item)
        text=json.dumps(conf,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if exists:
        backup=target.with_name(target.name+'.ppalli080-'+uuid.uuid4().hex+'.bak')
        atomic(backup,raw)
        require(not target.is_symlink() and target.read_bytes()==raw)
        atomic(target,text.encode())
        return '등록 완료 · 백업 '+str(backup)
    with target.open('xb') as f:f.write(text.encode())
    return '등록 완료'

if __name__=='__main__':
    root=Path.home()/'.ppalli080'
    folder=root/'client-config'
    settings(folder)
    print('클라이언트를 종료하고 설정 경로를 확인하세요. 기존 설정 백업에도 비밀 정보가 포함될 수 있습니다.')
    for name,target in paths(Path.home()).items():
        if not (root/(name+'.vault')).is_file():
            print(name,'금고 미등록 · Owner 7번에서 먼저 등록하세요.');continue
        if input(CLIENTS[name]+' · '+str(target)+' 에 추가하려면 YES > ')!='YES':continue
        try:print(merge(name,target,folder))
        except Exception:print('등록 중단 · 기존 항목 충돌, 경로, 형식 또는 권한을 확인하세요. 설정 조각 위치',folder)
