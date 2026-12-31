import copy,io,json,zipfile,hashlib
from types import SimpleNamespace
import pytest
import delivery,storage,docread,sessions,updater,secure

def test_round_robin_and_replays():
    ids=list(range(10001))
    d=dict(route='R',used={},sent={i:dict(peer='GPT',state='기록 완료',at=5,hash=str(i)) for i in ids})
    snap=copy.deepcopy(d)
    cursor=0
    for _ in range(3):
        chunk,cursor=delivery.batch(ids,cursor)
        for i in chunk:
            item=dict(id=i,agent='GPT',reply='ok')
            assert delivery.accept(d,snap,item,10)==(item.get('received')==10)
            assert not delivery.accept(d,snap,dict(item,reply='duplicate'),11)
    assert len(d['used'])==10001 and all(x['reply']=='ok' for x in d['used'].values())

@pytest.mark.parametrize('key,value',[('peer','뮤즈'),('state','전송 취소'),('stage','post'),('hash','changed'),('at',0),('plain',True)])
def test_late(key,value):
    d=dict(route='R',used={},sent={1:dict(peer='GPT',state='기록 완료',at=1,hash='x')})
    snap=copy.deepcopy(d)
    d['sent'][1][key]=value
    assert not delivery.accept(d,snap,dict(id=1,agent='GPT',reply='x'),86400)

def test_xlsx(tmp_path):
    p=tmp_path/'a.xlsx'
    with zipfile.ZipFile(p,'w') as z:
        z.writestr('xl/sharedStrings.xml','<sst xmlns="urn:x"><si><t>테스트</t></si></sst>')
        z.writestr('xl/worksheets/sheet1.xml','<sheet><c r="A1" t="s"><v>0</v></c><c r="B1"><f>hidden</f><v>42</v></c></sheet>')
    result=docread.read(p)
    assert 'A1 테스트' in result and '42' not in result and 'hidden' not in result

def test_stream():
    events=[dict(type='stream_event',event=dict(delta=dict(type='text_delta',text='안녕'))),dict(type='result',result='안녕')]
    proc=SimpleNamespace(wait=lambda:0,stdout=io.BytesIO(b''.join(json.dumps(e).encode()+b'\n' for e in events)))
    counts=[]
    assert sessions.streamed_result(proc,counts.append)=='안녕' and counts==[2]
    with pytest.raises(ValueError):sessions.streamed_result(proc,counts.append)

def test_updates():
    for mac,linux,name in [(False,True,'PpalliPpalli-1.5.1-Linux-x86_64.tar.gz'),(True,False,'PpalliPpalli-1.5.1-macOS.zip'),(False,False,'PpalliPpalli-Setup-1.5.1-x64.exe')]:
        a=dict(id=1,name=name,size=1,digest='sha256:'+'0'*64)
        r=dict(tag_name='v1.5.1',assets=[a])
        assert updater.select(r,mac,linux)==a
        with pytest.raises(ValueError):updater.select(dict(r,prerelease=True),mac,linux)

def test_reopen(tmp_path,clock,device_store):
    path=tmp_path/'store'
    s=storage.Store.create(path,clock=clock)
    h=dict(data=[dict(name='A',created='2026',list=[])])
    for i in range(100):
        uid=secure.new_id()
        h['data'][0]['list'].append(dict(task=str(i),targets=[dict(agent='GPT',id=uid)]))
        s.d['sent'][uid]=dict(peer='GPT',at=clock(),state='전송 대기',stage='post')
        s.put_history(h)
        s.conn.close()
        s=storage.Store.open(path,clock=clock)
        h=s.d['history']
        assert set(s.d['sent'])=={m['targets'][0]['id'] for m in h['data'][0]['list']}
    assert len(s.d['sent'])==100
    s.close()

def test_disconnect_after_write():
    import automatic
    class Mail:
        remote=False
        def __init__(self):
            self.files={}
            self.count=0
        def names(self,side):return self.files.keys()
        def read(self,side,uid,at=None):return self.files[uid]
        def write(self,side,pkt,sharded=False):
            self.files[pkt['id']]=pkt
            self.count+=1
            raise ConnectionError('ack lost')
    m=Mail()
    for i in range(100):
        pkt=dict(id=secure.new_id(),msg=i)
        with pytest.raises(ConnectionError):automatic.put(m,'inbox',pkt,False)
        automatic.put(m,'inbox',pkt,True)
        with pytest.raises(ValueError):automatic.put(m,'inbox',dict(pkt,msg='conflict'),True)
    assert m.count==len(m.files)==100

def test_history_excerpt():
    import context
    text=context.digest_note([dict(task='x'+str(i),targets=[]) for i in range(51)])
    assert len(text.splitlines())==50 and text.endswith('x50')

def test_process_exit(tmp_path):
    import subprocess,sys
    from pathlib import Path
    script="""
import sys,os
sys.path.insert(0,sys.argv[1])
import secure,storage
secure.device=lambda *args:bytes(32)
s=storage.Store.create(sys.argv[2])
uid=secure.new_id()
h=dict(data=[dict(name='room',list=[dict(task='first',targets=[dict(id=uid,agent='GPT')])])])
s.d['sent'][uid]=dict(at=secure.timestamp(),peer='GPT',stage='post',state='전송 대기')
s.put_history(h)
h['data'][0]['list'].append(dict(task='second',targets=[]))
s._flush_sent=lambda c:os._exit(42)
s.put_history(h)
"""
    path=tmp_path/'crash.db'
    assert subprocess.run([sys.executable,'-c',script,str(Path(storage.__file__).parent),str(path)]).returncode==42
    from unittest.mock import patch
    with patch.object(secure,'device',return_value=bytes(32)):
        s=storage.Store.open(path)
        msgs=s.d['history']['data'][0]['list']
        assert len(msgs)==1 and msgs[0]['targets'][0]['id'] in s.d['sent']
        s.close()
