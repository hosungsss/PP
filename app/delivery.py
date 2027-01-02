"""Delivery invariants shared by the Tk thread and the read-only scanner."""
def active(rec,now):
    return bool(rec and 0<=now-rec["at"] and not rec['state'].endswith(('취소','만료')) and now-rec['at']<86400)

def accept(data,snapshot,item,now):
    uid=item['id']
    rec=data['sent'].get(uid)
    before=snapshot['sent'].get(uid)
    if (uid in data['used'] or not before or not active(rec,now)
            or data['route']!=snapshot['route'] or rec.get('stage')=='post'
            or rec['peer']!=item['agent'] or rec.get('hash')!=before.get('hash')
            or bool(rec.get('plain'))!=bool(item.get('plain'))):
        return False
    if 'uploaded251' in rec:rec['responseSec251']=max(0,now-rec['uploaded251'])
    item['received']=now
    data['used'][uid]=item
    rec.update(stage=None,state='회신 도착',due=0)
    rec.pop('packet',None)
    return True

def batch(ids,cursor,size=5000):
    if not ids:return [],0
    pos=cursor%len(ids)
    n=min(len(ids),size)
    return (ids[pos:pos+n]+ids[:max(0,pos+n-len(ids))]),(pos+n)%len(ids)

def health(data,now):
    waiting=[r for uid,r in data['sent'].items() if uid not in data['used'] and active(r,now)]
    stopped=sum(r.get('stage')=='failed' or '중단' in r['state'] for r in waiting)
    lag=sum(now-r['at']>=300 and r['state']=='기록 완료' for r in waiting)
    retry=sum(r['state']=='재시도 대기' for r in waiting)
    return f'미완료 {len(waiting)} · 회신 5분 이상 대기 {lag} · 재시도 {retry} · 실패/중단 {stopped}'


def recover_inflight(data):
    """A crashed adapter may already have received its question. Poll only."""
    count=0
    for uid,rec in data['sent'].items():
        if uid not in data['used'] and rec.get('stage')=='adapter' and rec.get('state')=='답변 처리 중':
            rec.update(stage=None,state='자동 응답 중단 · 이전 실행 결과 확인 필요',due=0)
            count+=1
    return count
