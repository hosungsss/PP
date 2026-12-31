import json
from types import SimpleNamespace as Obj
from unittest.mock import Mock
import pytest
import browser155 as auth, login_center as lc, sessions, webchat, fast156, reason160 as rr


@pytest.mark.parametrize("agent",["GPT","Claude"])
def test_refresh_after_cancel(monkeypatch,agent):
    monkeypatch.setattr(auth,'_failed',{agent})
    monkeypatch.setattr(sessions,'locate',lambda n:'/test')
    status=b'Logged in using ChatGPT' if agent=='GPT' else b'{"loggedIn":true,"authMethod":"claude.ai"}'
    run=Mock(return_value=Obj(returncode=0,stdout=status))
    monkeypatch.setattr(lc.subprocess,'run',run)
    assert lc.check(agent)[0]=='ok' and auth.status(agent) is None
    run.assert_called_once()


@pytest.mark.parametrize("agent",rr.NAMES)
def test_no_retry_or_trial_during_login(monkeypatch,agent):
    monkeypatch.setattr(auth,'_active',{agent})
    alert=Mock()
    monkeypatch.setattr(webchat.mb,'showinfo',alert)
    ch=Obj(app=Obj(),w=None)
    webchat.retry(ch,agent,'message')
    webchat.one(ch,agent,'message',{},'test')
    assert alert.call_count==2
    with pytest.raises(sessions.AuthRequired):sessions.run({},agent,'text')


@pytest.mark.parametrize('data,levels',[
    ({'availableLevels':['low','high']},('auto','low','high')),
    ({'effort':{'supported_effort_levels':['medium','max']}},('auto','medium','max')),
    ({'response':'Available levels: low, medium, high'},('auto','low','medium','high')),
    ({'adjustable':False,'available':['max']},('auto',)),
    ({'current':'high'},('auto',))])
def test_effort(monkeypatch,data,levels):
    run=Mock(return_value=Obj(returncode=0,stdout=json.dumps(data).encode()))
    monkeypatch.setattr(fast156,'command',run)
    assert fast156.google_levels('agy','gemini-demo',{})==levels
    assert run.call_args.args[1]==['--model','gemini-demo','-p','/effort','--output-format','json']


def test_reconnect_drops_retired_model():
    ch=Obj(d={'reason160':{'Gemini':{'model':'gemini-old'},'Claude':{'level':'high'}}},
           once160={'Gemini':{'model':'gemini-old'}})
    rr.reconcile(ch,dict(cli='Gemini',model156='gemini-current',models162=['gemini-current']))
    assert ch.d['reason160']=={'Claude':{'level':'high'}} and not ch.once160


@pytest.mark.parametrize('reason',['expired','retired','unsupported'])
def test_block_before_prompt(monkeypatch,reason):
    import live153
    p=fast156.Path('/fake')
    monkeypatch.setattr(fast156,'agy',lambda:p)
    monkeypatch.setattr(fast156,'command',lambda *a:Obj(returncode=int(reason=='expired')))
    monkeypatch.setattr(fast156,'google_models',lambda p:[] if reason=='retired' else ['gemini-demo'])
    monkeypatch.setattr(fast156,'google_levels',lambda *a:('auto','low'))
    run=Mock()
    monkeypatch.setattr(live153,'run',run)
    with pytest.raises(sessions.AuthRequired):
        fast156.google_run(dict(path=str(p),model156='gemini-demo',_level='max'),'prompt',{},'.',None)
    run.assert_not_called()


def test_manual_console_no_redirection(monkeypatch):
    monkeypatch.setattr(auth.subprocess,'CREATE_NEW_CONSOLE',16,raising=False)
    proc=Mock()
    proc.wait.return_value=0
    from unittest.mock import MagicMock
    launch=MagicMock()
    launch.return_value.__enter__.return_value=proc
    monkeypatch.setattr(auth.subprocess,'Popen',launch)
    auth.manual_google(['agy','login','--no-browser'],{})
    assert set(launch.call_args.kwargs)=={'cwd','env','creationflags'}
    assert launch.call_args.kwargs['creationflags']==16
