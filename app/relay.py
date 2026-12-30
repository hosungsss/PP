import subprocess, sys, json, time
from pathlib import Path
from secure import require, screen, envelope, unpack, dump, digest, timestamp, valid, name_ok, warn_block
from exchange import LinkError
import context,procs,quarantine

def dispatch(v,e,path,x):
    d=v.d
    require(d['name']=='Owner')
    if path=='/status':
        return dict(history=d['history'],peers=list(d['peers']),route=d['route'] if e else None,offline=bool(d['route'] and not e),sent=d['sent'],used=d['used'])
    if path=='/audit':
        return d['audit'][-100:]
    if path=='/history':
        require(isinstance(x,dict) and isinstance(x.get('data'),list) and len(x['data'])>0)
        if hasattr(v,'put_history'):
            # SQLite WAL 저장소: 바뀐 방·메시지·대상 행만 증분 기록한다 (전체 재작성·7.5MB 상한 없음).
            v.put_history(x)
        else:
            require(len(dump(x))<=7500000)
            d['history']=x
        v.event('history_saved')
        return True
    if path=='/screen':
        screen(x['text'])
        v.event('manual_copy_allowed')
        return True
    if path=='/backup':
        v.event('encrypted_backup')
        return v.backup_dict() if hasattr(v,'backup_dict') else json.loads(v.path.read_bytes())
    require(e and e.spec==d['route'])
    if path=='/send':
        require(set(x) in ({'id','task','agent'},{'id','task','agent','context'}) and valid(x['id']) and name_ok(x['agent']))
        uid=x['id']
        require(uid not in d['sent'] and uid not in d['used'],'REPLAY')
        packet=envelope(v,x['agent'],uid,context.prompt(x['task'],x.get('context')))
        d['sent'][uid]=dict(peer=x['agent'],hash=digest(packet),at=timestamp(),state='확인 필요')
        v.event('dispatch_reserved',uid)
        e.write('inbox',packet)
        d['sent'][uid]['state']='기록 완료'
        v.event('dispatch_written',uid)
        return True
    require(path=='/scan')
    ids=x['ids']
    require(isinstance(ids,list) and len(ids)<=5000 and all(valid(u) for u in ids))
    pending={u for u in ids if u in d['sent'] and u not in d['used']}
    if pending:
        at={u:d['sent'][u]['at'] for u in pending if isinstance(d['sent'].get(u),dict) and isinstance(d['sent'][u].get('at'),int)}
        found=e.pending_replies(pending,at)
        deferred=d.setdefault('scan_deferred',{})
        for key in list(deferred):
            if key not in pending:del deferred[key]
        now=timestamp()
        quarantine.keep(d,d['sent'].keys()-d['used'].keys())
        ready=[u for u in found if quarantine.due(d,u,now)]
        for uid in sorted(ready,key=lambda u:(deferred.get(u,0),u))[:20]:
            s=d['sent'][uid]
            try:
                require(timestamp()-s['at']<86400)
                msg=unpack(v,e.read('outbox',uid),uid,s['peer'],s['hash'])
                rec=dict(id=uid,agent=s['peer'],reply=str(msg),version=1)
                warn=warn_block(getattr(msg,'flags',None))
                if warn:rec['warn']=warn
                d['used'][uid]=rec
                quarantine.clear(d,uid)
                v.event('verified_reply',uid)
            except procs.Cancelled:break  # 이미 검증한 회신은 돌려준다
            except LinkError:
                deferred[uid]=deferred.get(uid,0)+1
                v.event('reply_unreachable',uid)
            except Exception as err:
                quarantine.hold(d,uid,quarantine.reason(err),now)
                deferred[uid]=deferred.get(uid,0)+1
                v.event('reply_denied',uid)
    return [d['used'][u] for u in ids if u in d['used'] and d['used'][u]]

class GeminiWorker:
    def __init__(self,v):
        self.v=v
        self.child=None
        self.uid=None
        self.started=0

    def stop(self):
        if self.child:
            if self.child.poll() is None:
                self.child.kill()
                self.child.wait(timeout=5)
            self.v.event('gemini_job_interrupted',self.uid)
            self.child=None
            self.uid=None

    def status(self):
        from gemini_agent import state
        if self.child:
            if time.monotonic()-self.started>220:
                self.stop()
                return dict(result='timeout',setup=state())
            code=self.child.poll()
            if code is not None:
                result={0:'written',2:'cancelled',4:'discarded'}.get(code,'failed')
                self.v.event('gemini_job_'+result,self.uid)
                self.child=None
                self.uid=None
                return dict(result=result,setup=state())
        return dict(result='running' if self.child else 'idle',setup=state())

    def start(self,x):
        from gemini_agent import state
        require(set(x)=={'id'} and valid(x['id']) and self.child is None)
        uid=x['id']
        d=self.v.d
        rec=d['sent'][uid]
        require(d['name']=='Owner' and d['route'] and 'Gemini' in d['peers'])
        require(rec['peer']=='Gemini' and rec['state']=='기록 완료' and uid not in d['used'])
        require(0<=timestamp()-rec['at']<86400 and state()=='configured')
        self.child=subprocess.Popen([sys.executable,'-X','utf8',str(Path(__file__).with_name('gemini_agent.py')),uid],
                          stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.started=time.monotonic()
        self.uid=uid
        self.v.event('gemini_job_start',uid)
        return {'result':'running'}
