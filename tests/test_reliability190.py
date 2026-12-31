from types import SimpleNamespace as Obj
import pytest
import time
import webchat,monitor,login_center

@pytest.mark.parametrize('state,active',[('기록 완료',True),('자동 전송 취소',False)])
def test_cross_room(state,active):
    t=dict(agent='피클',id='x')
    app=Obj(rooms=[dict(list=[]),dict(list=[dict(task='질문',targets=[t])])],v=Obj(d=dict(sent={'x':dict(state=state,at=time.time())},used={})))
    assert webchat.inflight(app,' 질문 ',{'피클'}) is active
    assert not webchat.inflight(app,'질문',{'뮤즈'})
    app.v.d['used']['x']=True
    assert not webchat.inflight(app,'질문',{'피클'})
    app.previews={'x':''}
    assert webchat.inflight(app,'질문',{'피클'})

def test_stale_and_active(monkeypatch):
    monkeypatch.setattr(login_center,'health',lambda:{'GPT':dict(state='ok',lastVerified=time.time()-301)})
    app=Obj(v=Obj(d=dict(sent={})),active190={'x':('GPT',time.monotonic()-12)})
    r=monitor.stats(app)
    assert r['GPT']['recheck'] and r['GPT']['activeSec']>=12
    assert not r['Claude']['recheck'] and r['Claude']['activeSec'] is None

def test_resume_scan_without_new_request():
    import automatic
    from unittest.mock import Mock
    app=automatic.Auto()
    app.root=Mock()
    app.tray=None
    app.h={}
    rec=dict(peer='뮤즈',state='기록 완료',at=automatic.timestamp(),stage=None)
    app.v=Obj(d=dict(route={'type':'GitHub'},sent={'uid':rec},used={}))
    app.rooms=[dict(list=[dict(targets=[dict(id='uid')])])]
    app.locks=automatic.KeyedLocks()
    app.delay=10
    app.job=Mock()
    def scan(silent):
        assert silent
        if len(hits)==2:app.v.d['used']['uid']={'reply':'ok'}
        hits.append('uid')
    hits=[]
    app.scan=scan
    for _ in range(5):
        app.nextscan=0
        app.pump()
        assert app.delay<=10
    assert hits==['uid']*3 and list(app.v.d['sent'])==['uid']
    app.job.assert_not_called()
