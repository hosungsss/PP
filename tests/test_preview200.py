from unittest.mock import Mock
from types import SimpleNamespace as Obj
import webchat,monitor,login_center,json,time,pytest

def test_continuation(monkeypatch):
    ch=Obj(input=Mock(),names=['GPT'],w=None)
    monkeypatch.setattr(webchat.mb,'showinfo',Mock())
    for val in ['draft','']:
        ch.input.get.return_value=val
        webchat.continue_draft(ch,'GPT','question','partial')
        if val:ch.input.insert.assert_not_called()
    ch.input.insert.assert_called_once()
    assert 'partial' in ch.input.insert.call_args.args[1]

def test_batch(monkeypatch):
    app=Obj(busy=False,installing=False,h={})
    trial=Mock()
    monkeypatch.setattr(monitor,'trial',trial)
    monkeypatch.setattr(monitor.mb,'askyesno',Mock(side_effect=[False,True]))
    monitor.batch(app,Mock())
    trial.assert_not_called()
    monitor.batch(app,Mock())
    assert [c.args[1] for c in trial.call_args_list]==list(monitor.NAMES)

@pytest.mark.parametrize('delta,code',[(-10,'wait'),(120,'ok'),(900,'ok')])
def test_expiry(monkeypatch,delta,code):
    monkeypatch.setattr(login_center.browser155,'status',lambda n:None)
    monkeypatch.setattr(login_center.browser155,'verified',lambda n:None)
    monkeypatch.setattr(login_center.sessions,'locate',lambda n:'fake')
    result=dict(loggedIn=True,authMethod='claude.ai',expiresAt=int(time.time()+delta)*1000)
    monkeypatch.setattr(login_center.subprocess,'run',Mock(return_value=Obj(returncode=0,stdout=json.dumps(result))))
    status,msg=login_center._check('Claude')
    assert status==code and ('임박' in msg)==(delta==120)
