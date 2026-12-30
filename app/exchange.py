import os,sys
if sys.platform=="darwin":
    # Finder-launched MCP clients may lack Homebrew in PATH.
    paths=list(filter(None,os.environ.get("PATH","").split(os.pathsep)))
    os.environ["PATH"]=os.pathsep.join(dict.fromkeys(paths+["/usr/bin","/bin","/opt/homebrew/bin","/usr/local/bin"]))
import json,re,subprocess
from pathlib import Path
from secure import require,dump,valid

from base64 import b64encode,b64decode
DRIVE_CONFIG=Path.home()/'.ppalli080'/'drive-account.conf'

class LinkError(ValueError):pass

def binary(name):
    if sys.platform=='darwin':
        import shutil
        path=shutil.which(name)
        if not path:raise LinkError('설치 및 진단에서 '+name+' 설치를 확인하세요.')
        return path
    return str(Path(__file__).resolve().with_name(name+'.exe'))

def gh_api(endpoint,payload=None,missing=False):
    args=['gh','api','--hostname','github.com',endpoint]
    if payload is not None:args+=['--method','PUT','--input','-']
    try:
        return json.loads(cmd(*args,data=dump(payload) if payload is not None else None))
    except subprocess.CalledProcessError as exc:
        err=exc.stderr or b''
        if missing and b'HTTP 404' in err:return []
        if b'HTTP 403' in err:raise LinkError('GitHub 접근 권한이나 요청 한도를 확인하세요.') from None
        if b'HTTP 409' in err or b'HTTP 422' in err:raise LinkError('기록 충돌 또는 브랜치 보호 설정을 확인하세요. 기존 파일은 덮어쓰지 않습니다.') from None
        raise LinkError('GitHub 로그인과 저장소 주소, 접근 권한을 확인하세요.') from None
    except Exception:raise LinkError('GitHub에 연결하지 못했습니다. 네트워크와 계정 인증을 확인하세요.') from None

def remote_repo(repo):
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,104}',repo) and repo.split('/')[1] not in ('.','..'))
    info=gh_api('repos/'+repo)
    if info.get('full_name','').lower()!=repo.lower() or not isinstance(info.get('id'),int):
        raise LinkError('저장소 이름 또는 소유자가 변경되었습니다.')
    if info.get('private') is not True or info.get('visibility')!='private':
        raise LinkError('공개 저장소는 사용할 수 없습니다. 비공개 저장소를 선택하세요.')
    if info.get('archived') or info.get('disabled') or info.get('permissions',{}).get('push') is not True:
        raise LinkError('쓰기가 가능한 비공개 저장소가 필요합니다.')
    return info

def cmd(*args,data=None):
    if args[0] in ('gh','rclone'):args=(binary(args[0]),*args[1:])

    return subprocess.run(args,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=25,check=True).stdout

def git_spec(root,repo):
    require(re.fullmatch(r'[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+',repo) and repo.split('/')[1] not in ('.','..'))
    return dict(type='Git',root=str(Path(root).resolve(strict=True)),repo=repo)

def drive_spec(remote,folder):
    require(re.fullmatch('[A-Za-z0-9_][A-Za-z0-9_-]*',remote) and re.fullmatch('[A-Za-z0-9_-]{10,150}',folder))
    return dict(type='Drive',remote=remote,folder=folder)

class Exchange:
    def __init__(self,spec,readonly=False):
        self.spec=spec
        self.remote=spec['type']=='GitHub'
        if self.remote:
            self.verify()
            self.base='repos/'+spec['repo']+'/contents/RelayExchange04/'
            return
        self.git=spec['type']=='Git'
        if self.git:
            self.root=Path(spec['root'])
            require(git_spec(self.root,spec['repo'])==spec)
            self.base=self.root/'RelayExchange04'
        else:
            expected=drive_spec(spec['remote'],spec['folder'])
            self.config=[]
            if spec.get('dedicated'):
                expected.update(dedicated=True)
                require(spec['remote']=='ppalli' and DRIVE_CONFIG.is_file())
                self.config=['--config',str(DRIVE_CONFIG)]
            require(spec==expected)
            self.base=spec['remote']+':RelayExchange04'
        self.verify()
        if readonly:
            return
        for side in ('inbox','outbox'):
            if self.git:
                self.safe(side).mkdir(parents=True,exist_ok=True)
            else:
                self.rc('mkdir',self.base+'/'+side)

    def rc(self,*args,data=None):
        return cmd('rclone',*self.config,'--drive-root-folder-id',self.spec['folder'],'--drive-skip-shortcuts',*args,data=data)

    def verify(self):
        if self.remote:
            info=remote_repo(self.spec['repo'])
            if info['id']!=self.spec['repo_id']:raise LinkError('등록한 저장소 식별자가 달라졌습니다.')
            return
        if self.git:
            def git(*args):
                return cmd('git','-C',str(self.root),*args).decode().strip()
            require(Path(git('rev-parse','--show-toplevel')).resolve()==self.root and (self.root/'.git').is_dir())
            repo=self.spec['repo']
            urls={prefix+repo+suffix for prefix in ['https://github.com/','git@github.com:','ssh://git@github.com/'] for suffix in ('','.git')}
            require(git('remote')=='origin')
            for args in [('--all','origin'),('--push','--all','origin')]:
                require(git('remote','get-url',*args) in urls)
            info=json.loads(cmd('gh','api','--hostname','github.com','repos/'+repo))
            require(info['full_name']==repo and info['private'] is True and info['visibility']=='private')
        else:
            lines=cmd('rclone',*self.config,'listremotes','--long').decode().splitlines()
            require([self.spec['remote']+':','drive'] in [line.split() for line in lines])
            require(json.loads(self.rc('lsjson',self.spec['remote']+':','--stat'))['IsDir'] is True)

    def safe(self,side):
        require(side in ('inbox','outbox'))
        p=self.base/side
        require(p.resolve()==p and not p.is_symlink() and not p.parent.is_symlink())
        return p

    def pending_replies(self,pending):
        if not self.remote:return self.names('outbox') & pending
        self.verify()
        items=gh_api(self.base+'outbox',missing=True)
        require(isinstance(items,list))
        found={item['name'][:-5] for item in items if item.get('type')=='file' and item['name'].endswith('.json')} & pending
        if len(items)>=1000:
            for uid in pending-found:
                require(valid(uid))
                if gh_api(self.base+'outbox/'+uid+'.json',missing=True):found.add(uid)
                if len(found)>=20:break
        return found

    def names(self,side):
        require(side in ('inbox','outbox'))
        self.verify()
        if self.remote:
            items=gh_api(self.base+side,missing=True)
            require(isinstance(items,list))
            return {x['name'][:-5] for x in items if x.get('type')=='file' and x['name'].endswith('.json') and valid(x['name'][:-5])}
        if self.git:
            names=[f.name for f in self.safe(side).iterdir()]
        else:
            names=self.rc('lsf',self.base+'/'+side,'--files-only').decode().splitlines()
        require(len(names)==len(set(names)))
        return {x[:-5] for x in names if x.endswith('.json') and valid(x[:-5])}

    def write(self,side,x):
        require(side in ('inbox','outbox') and valid(x['id']))
        self.verify()
        raw=dump(x)
        require(len(raw)<=400000)
        name=x['id']+'.json'
        if self.remote:
            response=gh_api(self.base+side+'/'+name,dict(message='PpalliPpalli '+side+' '+x['id'],content=b64encode(raw).decode('ascii')))
            require(response['content']['path']=='RelayExchange04/'+side+'/'+name)
            return
        if self.git:
            with (self.safe(side)/name).open('xb') as f:
                f.write(raw)
        else:
            require(x['id'] not in self.names(side))
            self.rc('rcat',self.base+'/'+side+'/'+name,'--immutable',data=raw)

    def read(self,side,uid):
        require(side in ('inbox','outbox') and valid(uid))
        self.verify()
        name=uid+'.json'
        if self.remote:
            info=gh_api(self.base+side+'/'+name)
            require(info.get('type')=='file' and info.get('encoding')=='base64' and info.get('size',400001)<=400000)
            raw=b64decode(''.join(info['content'].split()),validate=True)
            require(len(raw)<=400000)
            return json.loads(raw)
        if self.git:
            p=self.safe(side)/name
            require(p.resolve()==p and p.is_file() and p.stat().st_nlink==1)
            with p.open('rb') as f:
                raw=f.read(400001)
        else:
            raw=self.rc('cat',self.base+'/'+side+'/'+name,'--count','400001')
        require(len(raw)<=400000)
        return json.loads(raw)
