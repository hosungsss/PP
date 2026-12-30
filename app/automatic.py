"""Durable outbox and optional, user-selected stdio providers."""
import mailbox9
import hashlib, json, os, threading, time
from pathlib import Path
from filelock import FileLock
import procs
import procs as subprocess
from secure import Vault, SigningKey, PrivateKey, enc, require, new_id, unpack, envelope, digest, dump, timestamp, review_reply, handled
from exchange import Exchange, LinkError
LOCAL=('피클','뮤즈')

JOB_LIMIT=300      # 한 작업(업로드, CLI 응답, 회신 조회)이 상대 잠금을 쥘 수 있는 최대 초
MAX_DELAY=60       # 정상 재시도 대기는 5~20초다. 이보다 먼 예약은 시계가 되돌아간 것으로 본다

class KeyedLocks:
    """Per-peer busy locks: several peers run at the same time, one peer never runs two jobs.

    Acquiring never waits, and a group of keys is taken all at once or not at all, so no cycle of jobs
    waiting for each other can form. A lock is only released by its own job. A job that hangs is stopped
    through its Token; the lock is never taken away while the job could still be writing."""
    def __init__(self):self._held={};self._lock=threading.Lock()
    def acquire(self,key,token=None):return self.acquire_all((key,),token)
    def acquire_all(self,keys,token=None):
        keys=set(keys)
        with self._lock:
            if not keys or any(k in self._held for k in keys):return False
            self._held.update(dict.fromkeys(keys,token));return True
    def release(self,key):
        with self._lock:self._held.pop(key,None)
    def cancel(self,key=None):
        """Ask one job, or every job, to stop. Returns the number of jobs that were told."""
        with self._lock:tokens={id(t):t for k,t in self._held.items() if t is not None and key in (None,k)}
        for t in tokens.values():t.cancel()
        return len(tokens)
    def busy(self,key=None):
        with self._lock:return bool(self._held) if key is None else key in self._held
    def keys(self):
        with self._lock:return set(self._held)
    def __len__(self):
        with self._lock:return len(self._held)

def fingerprint(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def invoke(binding,name,uid,task):
    if binding.get('cli'):
        import sessions
        return sessions.run(binding,name,task)
    path=Path(binding['path'])
    require(name in LOCAL and path.is_absolute() and (path.suffix.lower()=='.exe' if os.name=='nt' else path.is_file() and os.access(path,os.X_OK)) and fingerprint(path)==binding['sha'])
    result=subprocess.run([str(path)],cwd=path.parent,env={k:v for k,v in os.environ.items() if k.upper() in 'PATH SYSTEMROOT WINDIR TEMP TMP HOME USERPROFILE APPDATA LOCALAPPDATA PROGRAMDATA USERNAME LANG'.split()},input=dump(dict(version=1,agent=name,request_id=uid,question=task))+b'\n',
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=120,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    require(len(result.stdout)<=400000)
    obj=json.loads(result.stdout)
    require(obj['agent']==name and obj['request_id']==uid)
    # 회신은 유실시키지 않는다: 고위험 비밀은 가리고 이메일·전화번호·지시 문구는 경고만 붙여 보존한다.
    return review_reply(obj['answer'])

def put(e,side,pkt,check,sharded=False):
    uid=pkt['id'];at=None
    if sharded:
        h=pkt.get('packet',{}).get('h',{}) if isinstance(pkt.get('packet'),dict) else {}
        at=h.get('at') if isinstance(h,dict) else None
    if check:
        if e.remote:
            from exchange import gh_api
            exists=bool(gh_api(e.base+side+'/'+uid+'.json',missing=True)) or (sharded and e.exists(side,uid,at=at))
        else:exists=uid in e.names(side)
        if exists:
            require(digest(e.read(side,uid,at=at))==digest(pkt),'CONFLICT')
            return
    e.write(side,pkt,sharded=sharded)

def answer(folder,spec,name,uid,binding,expected):
    path=folder/(name+'.vault')
    with FileLock(str(path)+'.lock',timeout=1):
        a=Vault(path)
        try:_answer(a,spec,name,uid,binding,expected)
        finally:a.close()

def _answer(a,spec,name,uid,binding,expected):
    require(a.d['name']==name and a.d['route']==spec)
    e=Exchange(spec)
    q=e.read('inbox',uid)
    require(digest(q)==expected)
    saved=a.d['used'].get(uid)
    if not saved:
        task=unpack(a,q,uid,'Owner')
        a.d['used'][uid]={'started':True}
        handled(a,q)
        a.event('adapter_started',uid)
        try:result=invoke(binding,name,uid,task)
        except Exception as err:
            raise LinkError(str(err) if isinstance(err,LinkError) else '응답 확인 실패 · 로그인과 사용량 확인 후 새 요청을 보내세요.') from None
        saved={'packet':envelope(a,'Owner',uid,result,expected)}
        a.d['used'][uid]=saved
        a.event('adapter_answer_saved',uid)
    if saved.get('written'):return
    if 'packet' not in saved:raise LinkError('자동 응답을 확인하지 못했습니다. 중복 호출을 막기 위해 중단했습니다.')
    check=saved.get('attempted',False)
    saved['attempted']=True
    a.event('adapter_write_reserved',uid)
    put(e,'outbox',saved['packet'],check)
    a.d['used'][uid]={'written':True}
    a.event('adapter_written',uid)

def diagnose(spec):
    def temporary(name):
        a=object.__new__(Vault)
        a.d=dict(name=name,sign=enc(bytes(SigningKey.generate())),box=enc(bytes(PrivateKey.generate())),used={},peers={})
        return a
    owner,peer=temporary('Owner'),temporary('QA')
    owner.d['peers']['QA']=peer.public()
    peer.d['peers']['Owner']=owner.public()
    e=Exchange(spec)
    uid=new_id()
    packet=envelope(owner,'QA',uid,'QA ping')
    e.write('inbox',packet)
    require(unpack(peer,e.read('inbox',uid),uid,'Owner')=='QA ping')
    response=envelope(peer,'Owner',uid,'QA pong',digest(packet))
    e.write('outbox',response)
    require(uid in e.pending_replies({uid}))
    require(unpack(owner,e.read('outbox',uid),uid,'QA',digest(packet))=='QA pong')
    return uid

class Auto:
    def init_auto(self):
        self.prefs=self.h.setdefault('delivery',{})
        self.mail=self.h.setdefault('github_readable',{})
        self.adapters=self.h.setdefault('providers',{})
        self.locks=getattr(self,'locks',None) or KeyedLocks()
        self.max_concurrent=getattr(self,'max_concurrent',4)
        self.nextscan=time.monotonic()+4
        self.delay=5
        self.tray=None
        if os.name=='nt':
            from rabbit_tray import Tray
            self.tray=Tray()
            self.root.protocol('WM_DELETE_WINDOW',self.hide)
        self.root.after(700,self.pump)
    def hide(self):
        if not self.tray or not self.tray.ready:self.root.iconify();return
        self.save()
        for ch in self.windows.values():ch.w.withdraw()
        self.root.withdraw()
    def repaint(self):
        for w in list(self.windows.values()):
            if w.w.winfo_exists():w.render()
        self.refresh()
    def status_for(self,name):
        d=self.v.d
        latest=max((rec for uid,rec in d['sent'].items() if rec['peer']==name and uid not in d['used'] and rec.get('stage')),key=lambda rec:rec['at'],default=None)
        if self.mail.get(name):return 'GitHub 평문 · '+(latest['state'] if latest else '예약 전달 설정')
        if name not in d['peers']:return '키 미등록 · 수동 전달'
        state='자동 기록' if self.prefs.get(name) else '개별 승인'
        if name in LOCAL:state+=' · '+('어댑터 지정' if name in self.adapters else '응답 연결 필요')
        elif name in self.adapters:state+=' · 로그인 CLI 지정'
        else:state+=' · 클라이언트 승인 필요'
        recent=self.h.get('receipt',{}).get(name)
        if latest:return state.split(' · ')[0]+' · '+latest['state']
        return state+(' · 회신 '+recent if recent else '')
    def reserve(self,m,r,*,auto_post=False):
        d=self.v.d
        uid,name=r['id'],r['agent']
        if uid in d['sent'] or uid in d['used'] or not d['route'] or name not in d['peers']:return
        import context
        try:p=envelope(self.v,name,uid,context.prompt(m['task'],m.get('context')))
        except ValueError:
            r['blocked']=True
            return
        d['sent'][uid]=dict(peer=name,hash=digest(p),at=timestamp(),state='전송 대기',packet=p,auto_post=auto_post,stage='post',tries=0,due=timestamp()+5 if auto_post else 0,
            provider=self.adapters.get(name,{}).get('sha') if self.prefs.get(name) else None)
        self.v.event('queued',uid)
    def pump(self):
        self.root.after(700,self.pump)
        if self.tray:
            op=self.tray.action()
            if op:
                self.root.deiconify();self.root.lift()
                for ch in self.windows.values():ch.w.deiconify()
                if op=='quit':return self.quit()
        if getattr(self,'confirming_cancel',False) or self.h.get('paused120') or not self.v.d['route']:return
        d=self.v.d
        now=timestamp()
        active=((r['id'],r) for room in self.rooms for m in room['list'] for r in m['targets']
                if not r.get('reply') and r['id'] in d['sent'] and r['id'] not in d['used'])
        pending=False
        for uid,r in active:
            rec=d['sent'][uid]
            if rec['state'].endswith('취소'):continue
            if rec.get('stage')=='post' and rec.get('auto_post',bool(rec.get('provider'))) and not self.prefs.get(rec['peer']):
                rec.update(stage=None,state='자동 전송 취소')
                rec.pop('packet',None)
                self.save();self.repaint();continue
            if now-rec['at']>=86400:
                if rec['state']!='만료':
                    rec.update(state='만료',stage=None);rec.pop('packet',None);self.save();self.repaint()
                continue
            stage=rec.get('stage')
            if stage!='post':pending=True
            if rec.get('due',0)-now>MAX_DELAY:rec['due']=now
            if stage=='adapter' and not self.prefs.get(rec['peer']) and rec['state']=='답변 처리 중':
                self.locks.cancel(('peer',rec['peer']))  # 사용자가 자동 전달을 끄면 실행 중인 응답도 멈춘다
            if stage not in ('post','adapter') or rec['due']>now:continue
            name=rec['peer']
            key=('peer',name)
            if self.locks.busy(key):continue
            if len(self.locks)>=self.max_concurrent:break
            if rec.get('plain') and not self.mail.get(name):
                rec.update(stage=None,state='평문 전송 취소');rec.pop('packet',None);self.save();self.repaint();continue
            binding=self.adapters.get(name)
            if stage=='adapter' and (not binding or binding['sha']!=rec['provider'] or not self.prefs.get(name)):
                rec.update(state='연결 설정 변경 · 중단',stage=None);self.save();self.repaint();continue
            spec=d['route']
            rec['tries']+=1
            rec['state']='답변 처리 중' if stage=='adapter' else ('재전송 중' if rec['tries']>1 else '전송 중')
            self.v.event('attempt',uid)
            self.repaint()
            def work(rec=rec,stage=stage,uid=uid,name=name,binding=binding,spec=spec):
                try:
                    if rec.get('plain'):mailbox9.post(Exchange(spec),rec,uid)
                    elif stage=='post':put(Exchange(spec),'inbox',rec['packet'],rec['tries']>1)
                    else:answer(self.v.path.parent,spec,name,uid,binding,rec['hash'])
                    return ''
                except procs.Cancelled:return '!작업 취소 또는 시간 초과' if stage=='adapter' else '작업 취소 또는 시간 초과'
                except LinkError as err:
                    if stage=='adapter':return '!'+str(err)
                    return str(err)
                except Exception as err:return str(err) if isinstance(err,LinkError) else '연결 또는 응답 확인 필요'
            def finish(error,rec=rec,r=r,stage=stage,uid=uid):
                if error.startswith('!'):
                    rec.update(state='자동 응답 중단 · '+error[1:],stage=None)
                    self.status.set(error[1:])
                elif error:
                    retry=rec['tries']<4
                    rec.update(state=('재시도 대기' if retry else '실패 · 확인 필요'),due=timestamp()+5*2**(rec['tries']-1))
                    if not retry:rec.update(stage='failed',failed=stage)
                    self.status.set(error)
                else:
                    rec.pop('packet',None)
                    r['sent']=True
                    rec.update(state='기록 완료',tries=0,due=0,stage='adapter' if stage=='post' and rec.get('provider') else None)
                    self.delay=5;self.nextscan=time.monotonic()+(1 if stage=='adapter' else 5)
                self.v.event('sync_result',uid)
                self.repaint()
            self.silent=True
            self.job(work,finish,key=key)
        if pending and time.monotonic()>=self.nextscan:
            self.nextscan=time.monotonic()+self.delay
            self.delay=min(60,self.delay*2)
            self.scan(True)
