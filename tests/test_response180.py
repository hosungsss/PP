import sys,os,json
from types import SimpleNamespace as Obj
import pytest
import monitor,live153
from exchange import LinkError

def test_probe_isolation(monkeypatch):
    monkeypatch.setattr(monitor.components,'NAMES',[])
    def broken():raise OSError('private')
    monkeypatch.setattr(monitor.login_center.fast156,'agy',broken)
    monkeypatch.setattr(monitor.login_center,'check',lambda n:('ok',n))
    result=monitor.check(None)
    assert result['login']['GPT']=='GPT' and 'private' not in str(result)

def test_timeout(monkeypatch,tmp_path):
    monkeypatch.setattr(live153,'TIMEOUT',.15,raising=False)
    with pytest.raises(LinkError,match='시간 초과'):
        live153.run([sys.executable,'-c','import time; time.sleep(.6)'],b'',tmp_path,os.environ.copy(),'GPT',print)

def test_limits():
    with pytest.raises(ValueError):
        live153.events([json.dumps(dict(type='result',result='a'*50001)).encode()],'Claude',print)

def test_metrics():
    rows=[dict(id=str(i),agent='GPT',web=True,reply='ok',time=f'2026-01-01T00:00:0{i}+00:00',first170=i,elapsed155=2*i) for i in range(1,5)]
    rows.append(dict(id='off',web=True,agent='GPT'))
    r=monitor.stats(Obj(v=Obj(d={'sent':{}}),rooms=[dict(list=[dict(targets=rows)])]))['GPT']
    assert r['completedP95']==8 and r['tailP50']==2 and r['interrupted']==1
    assert r['successPct']==80

def test_parallel_probes(monkeypatch):
    import threading
    barrier=threading.Barrier(3,timeout=3)
    def check(name):
        if name in monitor.NAMES[:3]:barrier.wait()
        if name=='Claude':raise OSError
        return 'ok',name
    monkeypatch.setattr(monitor.components,'NAMES',[])
    monkeypatch.setattr(monitor.login_center.fast156,'agy',lambda:None)
    monkeypatch.setattr(monitor.login_center,'check',check)
    r=monitor.check(None)['login']
    assert r['GPT']=='GPT' and r['Gemini']=='Gemini' and r['Claude']=='인증 상태 확인 실패'
