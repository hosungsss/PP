import pp_ops
import os,sys
if sys.platform=="darwin":
    # Finder-launched MCP clients may lack Homebrew in PATH.
    paths=list(filter(None,os.environ.get("PATH","").split(os.pathsep)))
    os.environ["PATH"]=os.pathsep.join(dict.fromkeys(paths+["/usr/bin","/bin","/opt/homebrew/bin","/usr/local/bin"]))
import datetime,json,re,subprocess,time
from pathlib import Path
from secure import require,dump,valid

from base64 import b64encode,b64decode
DRIVE_CONFIG=Path.home()/'.ppalli080'/'drive-account.conf'

class LinkError(ValueError):pass

# verify() 결과 캐시. 같은 저장소를 짧은 시간 안에 반복 조회할 때 gh api 서브프로세스를 다시 부르지 않는다.
# 실패, 쓰기·읽기 오류, 저장소 식별자 변경 시 즉시 무효화한다.
VERIFY_TTL=60
_VERIFY={}
SHARD_DAY=re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')

def _monotonic():
    return time.monotonic()

def _verify_key(spec):
    return (spec.get('type'),spec.get('repo'),spec.get('repo_id'),spec.get('root'),
            spec.get('remote'),spec.get('folder'),bool(spec.get('dedicated')))

def invalidate(spec=None):
    """Drop cached verify() results. No argument clears the whole cache."""
    if spec is None:_VERIFY.clear();return
    _VERIFY.pop(_verify_key(spec),None)

def date_shard(ts=None):
    """UTC date bucket (YYYY-MM-DD) used for sharded exchange files."""
    dt=datetime.datetime.fromtimestamp(time.time() if ts is None else ts,datetime.timezone.utc)
    return dt.strftime('%Y-%m-%d')

def adjacent_shards(ts):
    """Request day and the next day: a reply written inside the 24h window can land in either shard."""
    day=datetime.datetime.fromtimestamp(ts,datetime.timezone.utc).date()
    return [(day+datetime.timedelta(days=k)).strftime('%Y-%m-%d') for k in (0,1)]

def binary(name):
    if os.name!='nt':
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
        if any(x in err.lower() for x in (b'storage quota',b'mailbox full',b'http 507')):raise LinkError('교환 폴더 용량 초과') from None
        if any(x in err.lower() for x in (b'no such host',b'connection refused',b'network is unreachable',b'timed out')):raise LinkError('네트워크 연결 실패') from None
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
        self._shards={'inbox':set(),'outbox':set()}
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


    @pp_ops.measured("verify")
    def verify(self):
        """TTL-cached connection check. Failures invalidate the cache immediately."""
        key=_verify_key(self.spec)
        now=_monotonic()
        hit=_VERIFY.get(key)
        if hit is not None and now-hit<VERIFY_TTL:return
        try:
            self._verify()
        except Exception:
            _VERIFY.pop(key,None)
            raise
        _VERIFY[key]=_monotonic()

    def _verify(self):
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

    def shard_path(self,side,uid,day):
        require(side in ('inbox','outbox') and valid(uid) and isinstance(day,str) and SHARD_DAY.fullmatch(day))
        return self.base+side+'/'+day+'/'+uid+'.json'

    def _candidate_days(self,side,at=None):
        days=set(self._shards.get(side) or ())
        if isinstance(at,int) and not isinstance(at,bool):days.update(adjacent_shards(at))
        return sorted(days)

    def _read_remote(self,path):
        info=gh_api(path,missing=True)
        if info==[]:return None
        require(isinstance(info,dict) and info.get('type')=='file' and info.get('encoding')=='base64' and info.get('size',400001)<=400000)
        raw=b64decode(''.join(info['content'].split()),validate=True)
        require(len(raw)<=400000)
        return json.loads(raw)

    def pending_replies(self,pending,at=None):
        if not self.remote:return self.names('outbox') & pending
        self.verify()
        try:
            items=gh_api(self.base+'outbox',missing=True)
        except LinkError:
            invalidate(self.spec);raise
        require(isinstance(items,list))
        found={item['name'][:-5] for item in items if item.get('type')=='file' and item['name'].endswith('.json')} & pending
        shard_days={x['name'] for x in items if x.get('type')=='dir' and SHARD_DAY.fullmatch(x['name'])}
        shard_days.update(self._shards.get('outbox') or ())
        for uid,ts in (at or {}).items():
            if uid in pending and isinstance(ts,int) and not isinstance(ts,bool):shard_days.update(adjacent_shards(ts))
        recent={day for uid,ts in (at or {}).items() if uid in pending and isinstance(ts,int) and not isinstance(ts,bool) for day in adjacent_shards(ts)}
        for day in sorted(shard_days,key=lambda day:(day not in recent,day)):
            if found>=pending:break
            try:
                sub=gh_api(self.base+'outbox/'+day,missing=True)
            except LinkError:
                invalidate(self.spec);raise
            if not isinstance(sub,list):continue
            self._shards['outbox'].add(day)
            found.update({x['name'][:-5] for x in sub if x.get('type')=='file' and x['name'].endswith('.json')} & pending)
        if len(items)>=1000:
            # Contents API 목록은 1,000개에서 잘린다. 대기 중인 ID만 직접 조회한다: 평면 경로 → 요청 날짜 샤드.
            for uid in sorted(pending-found):
                if not valid(uid):continue
                try:
                    hit=gh_api(self.base+'outbox/'+uid+'.json',missing=True)
                    if not hit and at and isinstance(at.get(uid),int) and not isinstance(at.get(uid),bool):
                        for day in adjacent_shards(at[uid]):
                            hit=gh_api(self.base+'outbox/'+day+'/'+uid+'.json',missing=True)
                            if hit:
                                self._shards['outbox'].add(day);break
                except LinkError:
                    invalidate(self.spec);raise
                if hit:found.add(uid)
                if len(found)>=20:break
        return found

    def names(self,side,days=None):
        """List every request/reply ID in a side. Reads the legacy flat folder and date-shard folders
        (RelayExchange04/<side>/YYYY-MM-DD/) so the 1,000-entry Contents API cap is not hit per day."""
        require(side in ('inbox','outbox'))
        self.verify()
        if self.remote:
            try:
                items=gh_api(self.base+side,missing=True)
            except LinkError:
                invalidate(self.spec);raise
            require(isinstance(items,list))
            out={x['name'][:-5] for x in items if x.get('type')=='file' and x['name'].endswith('.json') and valid(x['name'][:-5])}
            shard_days={x['name'] for x in items if x.get('type')=='dir' and SHARD_DAY.fullmatch(x['name'])}
            shard_days.update(d for d in (days or ()) if isinstance(d,str) and SHARD_DAY.fullmatch(d))
            shard_days.update(self._shards.get(side) or ())
            for day in sorted(shard_days):
                try:
                    sub=gh_api(self.base+side+'/'+day,missing=True)
                except LinkError:
                    invalidate(self.spec);raise
                if not isinstance(sub,list):continue
                self._shards[side].add(day)
                out.update(x['name'][:-5] for x in sub if x.get('type')=='file' and x['name'].endswith('.json') and valid(x['name'][:-5]))
            return out
        if self.git:
            base=self.safe(side)
            names=[]
            for f in base.iterdir():
                if f.is_file():names.append(f.name)
                elif f.is_dir() and SHARD_DAY.fullmatch(f.name) and not f.is_symlink():
                    names.extend(x.name for x in f.iterdir() if x.is_file())
            require(len(names)==len(set(names)))
            return {x[:-5] for x in names if x.endswith('.json') and valid(x[:-5])}
        names=[line.rsplit('/',1)[-1] for line in self.rc('lsf',self.base+'/'+side,'--files-only').decode().splitlines()]
        require(len(names)==len(set(names)))
        return {x[:-5] for x in names if x.endswith('.json') and valid(x[:-5])}

    def exists(self,side,uid,at=None):
        require(side in ('inbox','outbox') and valid(uid))
        self.verify()
        name=uid+'.json'
        if self.remote:
            try:
                if gh_api(self.base+side+'/'+name,missing=True):return True
                for day in self._candidate_days(side,at):
                    if gh_api(self.shard_path(side,uid,day),missing=True):
                        self._shards[side].add(day)
                        return True
            except LinkError:
                invalidate(self.spec);raise
            return False
        if self.git:
            base=self.safe(side)
            if (base/name).is_file():return True
            return any((base/day/name).is_file() for day in self._candidate_days(side,at))
        return uid in self.names(side)

    def write(self,side,x,sharded=False,day=None):
        require(side in ('inbox','outbox') and valid(x['id']))
        self.verify()
        raw=dump(x)
        require(len(raw)<=400000)
        name=x['id']+'.json'
        try:
            if sharded:
                if day is None:
                    at=None
                    pkt=x.get('packet')
                    if isinstance(pkt,dict) and isinstance(pkt.get('h'),dict) and isinstance(pkt['h'].get('at'),int):at=pkt['h']['at']
                    day=date_shard(at)
                require(isinstance(day,str) and SHARD_DAY.fullmatch(day))
                if self.remote:
                    response=gh_api(self.shard_path(side,x['id'],day),dict(message='PpalliPpalli '+side+' '+x['id'],content=b64encode(raw).decode('ascii')))
                    require(response['content']['path']=='RelayExchange04/'+side+'/'+day+'/'+name)
                    self._shards[side].add(day)
                    return
                if self.git:
                    folder=self.safe(side)/day
                    folder.mkdir(exist_ok=True)
                    require(folder.resolve()==folder and not folder.is_symlink())
                    with (folder/name).open('xb') as f:f.write(raw)
                    self._shards[side].add(day)
                    return
                self.rc('rcat',self.base+'/'+side+'/'+day+'/'+name,'--immutable',data=raw)
                self._shards[side].add(day)
                return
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
        except LinkError:
            invalidate(self.spec);raise

    def read(self,side,uid,at=None):
        require(side in ('inbox','outbox') and valid(uid))
        self.verify()
        name=uid+'.json'
        days=self._candidate_days(side,at)
        if self.remote:
            try:
                data=self._read_remote(self.base+side+'/'+name)
                if data is not None:return data
                for day in days:
                    data=self._read_remote(self.shard_path(side,uid,day))
                    if data is not None:
                        self._shards[side].add(day)
                        return data
            except LinkError:
                invalidate(self.spec);raise
            raise LinkError('요청 또는 회신 파일을 찾지 못했습니다.')
        if self.git:
            for p in [self.safe(side)/name]+[self.safe(side)/day/name for day in days]:
                if not p.exists():continue
                require(p.resolve()==p and p.is_file() and p.stat().st_nlink==1)
                with p.open('rb') as f:
                    raw=f.read(400001)
                require(len(raw)<=400000)
                return json.loads(raw)
            raise LinkError('요청 또는 회신 파일을 찾지 못했습니다.')
        for path in [self.base+'/'+side+'/'+name]+[self.base+'/'+side+'/'+day+'/'+name for day in days]:
            try:
                raw=self.rc('cat',path,'--count','400001')
            except Exception:
                continue
            require(len(raw)<=400000)
            return json.loads(raw)
        raise LinkError('요청 또는 회신 파일을 찾지 못했습니다.')
