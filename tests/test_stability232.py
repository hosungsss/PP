from types import SimpleNamespace as Obj
from unittest.mock import Mock
import subprocess
import pytest
import browser155,login_center,mailbox9,workbench
from capture232 import capture


def test_no_capture_without_consent(monkeypatch,tmp_path):
    monkeypatch.delenv('PP_CAPTURE',raising=False)
    target=tmp_path/'none.png'
    capture(None,target)
    assert not target.exists()


def test_stale_google_probe(monkeypatch):
    monkeypatch.setattr(browser155,'generation',Mock(side_effect=[4,6]))
    monkeypatch.setattr(browser155,'pending',lambda a:False)
    monkeypatch.setattr(login_center,'probe170',lambda a:('ok','stale'))
    monkeypatch.setattr(login_center,'_health170',{})
    assert login_center.check('Gemini')[0]=='info'
    assert not login_center.health()


def test_auth_thread_failure(monkeypatch):
    import sessions
    monkeypatch.setattr(browser155,'_active',set())
    monkeypatch.setattr(browser155,'_epoch',{})
    monkeypatch.setattr(sessions,'locate',lambda a:'fake')
    monkeypatch.setattr(browser155.threading.Thread,'start',Mock(side_effect=RuntimeError))
    with pytest.raises(browser155.LinkError):browser155.start('GPT',{})
    assert not browser155.pending('GPT')


@pytest.mark.parametrize('exc',[TimeoutError(),subprocess.TimeoutExpired('read',1)])
def test_transient_read(monkeypatch,exc):
    d=dict(sent={'a':dict(at=1)})
    monkeypatch.setattr(mailbox9,'endpoint',lambda *args:'test')
    monkeypatch.setattr(mailbox9,'read',Mock(side_effect=exc))
    assert mailbox9.scan(Obj(),d,['a'])==[]
    assert d['mail_errors']==['a'] and 'invalid_mail' not in d


def test_single_tokenization_per_question(monkeypatch):
    spy=Mock(wraps=workbench.terms230)
    monkeypatch.setattr(workbench,'terms230',spy)
    targets=[dict(agent=n,reply='결과') for n in ('GPT','Gemini','Claude')]
    index=workbench.index230(dict(list=[dict(task='로그인',targets=targets)]))
    assert spy.call_count==4
    assert len(workbench.rank230(index,'인증'))==3
    assert workbench.rank230(index,'')==[]
