from types import SimpleNamespace as Obj
import subprocess
from unittest.mock import Mock
import monitor,login_center,updater
import pytest


def test_latency_window():
    def room(i):
        t=dict(id=str(i),agent='GPT',web=True,reply='done',time=f'2026-12-31T10:{i//60:02}:{i%60:02}+00:00',first170=i,elapsed155=i)
        return dict(list=[dict(targets=[t])])
    app=Obj(rooms=[room(i) for i in reversed(range(101))],v=Obj(d={'sent':{}}))
    r=monitor.stats(app)['GPT']
    assert (r['firstSamples'],r['firstP50'],r['firstP95'],r['seconds'])==(100,50,95,100)


def test_recovery(monkeypatch):
    monkeypatch.setattr(login_center,'_health170',{})
    probe=Mock(side_effect=[(x,'') for x in ['ok','err','wait','pending','ok','ok']])
    monkeypatch.setattr(login_center,'probe170',probe)
    for _ in range(6):login_center.check('GPT')
    h=login_center.health()['GPT']
    assert h['checks']==5 and h['recovered']==h['interruptions']==1


def test_update_retry(monkeypatch):
    fn=Mock(side_effect=[subprocess.TimeoutExpired('gh',1),'ok'])
    monkeypatch.setattr(updater,'_download',fn)
    assert updater.download({})=='ok' and fn.call_count==2
    fn=Mock(side_effect=ValueError('digest'))
    monkeypatch.setattr(updater,'_download',fn)
    with pytest.raises(ValueError):updater.download({})
    assert fn.call_count==1
