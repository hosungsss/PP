import json
from types import SimpleNamespace
import pytest
import fast156,live153,sessions,login_center
from exchange import LinkError


@pytest.mark.parametrize('change',['normal','binary','expired','login','credentials'])
def test_preflight_consumed_once(tmp_path,monkeypatch,change):
    p=tmp_path/'codex'
    p.write_bytes(b'fake')
    monkeypatch.setenv('CODEX_HOME',str(tmp_path))
    monkeypatch.setattr(sessions,'locate',lambda n:p)
    monkeypatch.setattr(login_center,'check',lambda n:('ok','authenticated'))
    fast156.invalidate('GPT')
    binding=sessions.bind('GPT')
    fast156.prepare('GPT',binding)
    ticket=fast156._tickets['GPT']
    assert ticket['done'].wait(1)
    if change=='binary':p.write_bytes(b'new binary')
    if change=='expired':ticket['time']-=16
    if change=='login':fast156.invalidate('GPT')
    if change=='credentials':(tmp_path/'auth.json').write_text('changed')
    assert fast156.consume('GPT',binding)==(change=='normal')
    assert not fast156.consume('GPT',binding)


def test_google_stream():
    data=[{'event':'step_update','step_update':{'step_type':'user_input','text_delta':'private'}},
          {'event':'step_update','step_update':{'step_type':'agent_response','text_delta':'정상 응답'}},
          {'event':'result','result':{'status':'SUCCESS','response':'정상 응답'}}]
    seen=[]
    assert live153.events([json.dumps(i).encode() for i in data],'Antigravity',seen.append)=='정상 응답'
    assert seen==['정상']


def test_google_selection_and_transport(monkeypatch,tmp_path):
    p=tmp_path/'agy'
    p.write_bytes(b'fake')
    monkeypatch.setattr(fast156,'agy',lambda:p)
    monkeypatch.setattr(fast156,'command',lambda *a:SimpleNamespace(stdout=b'other-model gemini-test-pro gemini-test-flash',returncode=0))
    b=sessions.bind('Gemini')
    assert b['model156']=='gemini-test-flash'
    def launch(args,msg,tmp,env,name,fn):
        assert name=='Antigravity'
        assert 'user message' not in str(args)
        assert json.loads(args[args.index('--settings')+1])['toolPermission']=='strict'
        assert json.loads(msg)['message']['content'].endswith('user message')
        return 'ok'
    monkeypatch.setattr(live153,'run',launch)
    assert sessions.run(b,'Gemini','user message')=='ok'
    p.write_bytes(b'changed')
    with pytest.raises(LinkError):sessions.run(b,'Gemini','user message')


def test_no_unrelated_models(monkeypatch):
    monkeypatch.setattr(fast156,'command',lambda *a:SimpleNamespace(stdout=b'other-model',returncode=0))
    with pytest.raises(LinkError):fast156.google_model('agy')
