"""Durable outbox and optional, user-selected stdio providers."""
import mailbox9
import pp_ops
import hashlib, json, subprocess, os, threading, time
from pathlib import Path
from filelock import FileLock
from secure import Vault, SigningKey, PrivateKey, enc, require, new_id, unpack, envelope, digest, dump, timestamp, review_reply
from exchange import Exchange, LinkError
LOCAL=('피클','뮤즈')

import realtime240

class KeyedLocks:
    """Per-peer / per-room busy locks. Replaces the single global busy flag so several peers can be
    processed at the same time (group rooms) while the same peer never runs two jobs at once."""
    def __init__(self):self._held=set();self._lock=threading.Lock()
    def acquire(self,key):
        with self._lock:
            if key in self._held:return False
            self._held.add(key);return True
    def release(self,key):
        with self._lock:self._held.discard(key)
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
        require(a.d['name']==name and a.d['route']==spec)
        e=Exchange(spec)
        q=e.read('inbox',uid)
        require(digest(q)==expected)
        saved=a.d['used'].get(uid)
        if not saved:
            task=unpack(a,q,uid,'Owner')
            a.d['used'][uid]={'started':True}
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
        return saved['packet']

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
        self.live_counts={}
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
    def reserve(self,m,r,*,auto_post=False,defer=False):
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
        if not defer:self.v.event('queued',uid)

    @pp_ops.measured("pump")
    def pump(self):
        delay=700 if self.tray or (self.v.d['route'] and not self.h.get('paused120')) else 1800
        self.root.after(delay,self.pump)
        if self.tray:
            op=self.tray.action()
            if op:
                self.root.deiconify();self.root.lift()
                for ch in self.windows.values():ch.w.deiconify()
                if op=='quit':return self.quit()
        if getattr(self,'confirming_cancel',False) or self.h.get('paused120') or not self.v.d['route']:return
        d=self.v.d
        now=timestamp()
        if not realtime240.waiting(d['sent'],d['used']):return
        newest=0
        active=((r['id'],r) for room in self.rooms for m in room['list'] for r in m['targets']
                if not r.get('reply') and r['id'] in d['sent'] and r['id'] not in d['used'])
        pending=False
        for uid,r in active:
            rec=d['sent'][uid]
            if self.locks.busy(('peer',rec['peer'])) and rec.get('stage') in ('post','adapter'):continue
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
            if stage!='post':
                pending=True
                newest=max(newest,rec['at'])
            if stage not in ('post','adapter') or rec['due']>now:continue
            name=rec['peer']
            key=('peer',name)
            if self.locks.busy(key):continue
            if sum(not (isinstance(k,tuple) and k[:1]==('web',)) for k in self.locks.keys())>=self.max_concurrent:break
            if rec.get('plain') and not self.mail.get(name):
                rec.update(stage=None,state='평문 전송 취소');rec.pop('packet',None);self.save();self.repaint();continue
            binding=self.adapters.get(name)
            if stage=='adapter' and (not binding or binding['sha']!=rec['provider'] or not self.prefs.get(name)):
                rec.update(state='연결 설정 변경 · 중단',stage=None);self.save();self.repaint();continue
            if stage=='adapter' and 'level160' in r:
                import reason160
                binding=reason160.attach(binding,r)
            if stage=='adapter' and name=='Claude' and binding.get('cli') and self.h.get('stream150'):
                binding=dict(binding,_progress=lambda n,k=uid:self.live_counts.__setitem__(k,n))
            if stage=='adapter' and binding.get('cli') and 'level160' in r:
                import reason160
                ctrl=reason160.Stop()
                self.__dict__.setdefault('stops160',{})[uid]=ctrl
                previews=self.__dict__.setdefault('previews',{})
                previews[uid]=''
                def count(t,k=uid,token=ctrl):
                    if not token.stopped and k in previews:
                        previews[k]=t
                        self.live_counts[k]=len(t)
                count.control=ctrl
                binding=dict(binding,_preview=count)
            spec=d['route']
            begun=time.monotonic()
            if stage=='post':rec['queueSec251']=max(0,now-rec['at'])
            rec['tries']+=1
            rec['state']='답변 처리 중' if stage=='adapter' else ('재전송 중' if rec['tries']>1 else '전송 중')
            self.v.event('attempt',uid)
            self.repaint()
            def work(rec=rec,stage=stage,uid=uid,name=name,binding=binding,spec=spec):
                started=time.monotonic_ns()
                try:
                    if rec.get('plain'):mailbox9.post(Exchange(spec),rec,uid)
                    elif stage=='post':put(Exchange(spec),'inbox',rec['packet'],rec['tries']>1)
                    else:return answer(self.v.path.parent,spec,name,uid,binding,rec['hash']) or ''
                    return ''
                except Exception as err:
                    code=pp_ops.classify(err)
                    pp_ops.emit(stage,code,(time.monotonic_ns()-started)//1000)
                    if stage=='adapter' and isinstance(err,LinkError):
                        return '!'+(pp_ops.HELP[code] if code=='auth' else str(err))
                    if code in ('full','auth'):return '#'+pp_ops.HELP[code]
                    return str(err) if code=='error' and isinstance(err,LinkError) else pp_ops.HELP[code]
            def finish(error,rec=rec,r=r,stage=stage,uid=uid,spec=spec,begun=begun):
                if stage=='post':rec['uploadMs251']=round(1000*(time.monotonic()-begun))
                ctrl=getattr(self,'stops160',{}).pop(uid,None)
                self.live_counts.pop(uid,None)
                getattr(self,'previews',{}).pop(uid,None)
                if ctrl and ctrl.stopped and not isinstance(error,dict):error='!사용자 중지'
                if uid in self.v.d['used'] or rec.get('stage')!=stage:return
                if timestamp()-rec['at']>=86400:
                    rec.update(state='만료',stage=None)
                    rec.pop('packet',None)
                    self.save();self.repaint();return
                if isinstance(error,dict):
                    if stage=='adapter' and spec==self.v.d['route'] and not rec.get('plain'):
                        try:
                            from secure import warn_block
                            msg=unpack(self.v,error,uid,rec['peer'],rec['hash'])
                            item=dict(id=uid,agent=rec['peer'],reply=str(msg),received=timestamp(),version=1)
                            warning=warn_block(msg.flags)
                            if warning:item['warn']=warning
                        except Exception:pass
                        else:
                            self.v.d['used'][uid]=item
                            rec.update(stage=None,state='회신 도착',due=0)
                            self.h.setdefault('receipt',{})[rec['peer']]=time.strftime('%m/%d %H:%M')
                            self.v.event('verified_reply',uid)
                            self.apply_replies()
                            return
                    error=''
                if error.startswith('!'):
                    rec.update(state='자동 응답 중단 · '+error[1:],stage=None)
                    self.status.set(error[1:])
                elif error:
                    retry=stage=='post' and rec['tries']<4 and not error.startswith('#')
                    error=error.removeprefix('#')
                    rec.update(state=('재시도 대기' if retry else '실패 · 확인 필요'),due=timestamp()+5*2**(rec['tries']-1))
                    if not retry:rec.update(stage='failed',failed=stage)
                    self.status.set(error)
                else:
                    rec.pop('packet',None)
                    r['sent']=True
                    if stage=='post':rec['uploaded251']=timestamp()
                    rec.update(state='기록 완료',tries=0,due=0,stage='adapter' if stage=='post' and rec.get('provider') else None)
                    self.delay=3;self.nextscan=min(self.nextscan,time.monotonic()+1)
                self.v.event('sync_result',uid)
                self.repaint()
            self.silent=True
            if not self.job(work,finish,key=key):
                finish('#작업 시작 실패 · 다시 시도하세요.')
        if pending and time.monotonic()>=self.nextscan:
            self.delay=realtime240.interval(now-newest,self.delay)
            self.nextscan=time.monotonic()+self.delay
            self.scan(True)
