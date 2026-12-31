import io,json,sys,threading
from types import SimpleNamespace
import pytest
import browser155,gemini_agent,login_center
from exchange import LinkError


def test_google_browser_handshake(tmp_path,monkeypatch):
    script="""import sys,json
a=json.loads(input())
assert a['method']=='initialize'
print(json.dumps({'result':{'authMethods':[{'id':'oauth-personal'}]},'id':1}),flush=True)
b=json.loads(input())
assert b['method']=='authenticate' and b['params']=={'methodId':'oauth-personal'}
print(json.dumps({'result':{},'id':2}),flush=True)
"""
    monkeypatch.setattr(gemini_agent,'CONFIG',tmp_path/'profile/settings.json')
    monkeypatch.setattr(gemini_agent,'state',lambda:'configured')
    browser155.handoff('Gemini',[sys.executable,'-c',script],login_center.env())
    assert json.loads(gemini_agent.CONFIG.read_text())['security']['auth']['selectedType']=='oauth-personal'


@pytest.mark.parametrize('reply',[{'result':{'authMethods':[{'id':'api-key'}]}},{'error':{'code':1}}])
def test_reject_unsupported_auth(reply):
    proc=SimpleNamespace(stdin=io.BytesIO(),stdout=io.BytesIO(json.dumps(dict(reply,id=1)).encode()))
    with pytest.raises(LinkError):browser155.google(proc)
    assert b'authenticate' not in proc.stdin.getvalue()


@pytest.mark.parametrize('name,cmd',[('Claude',['auth','login']),('GPT',['login'])])
def test_no_duplicate_handoff(monkeypatch,name,cmd):
    import sessions
    seen=[]
    hold=threading.Event()
    started=threading.Event()
    def run(n,args,env):
        seen.append(args[1:])
        started.set()
        hold.wait(2)
    monkeypatch.setattr(sessions,'locate',lambda name:'/fake')
    monkeypatch.setattr(browser155,'handoff',run)
    monkeypatch.setenv('OPENAI_API_KEY','dummy')
    assert 'OPENAI_API_KEY' not in login_center.env()
    login_center.start(name)
    assert started.wait(1)
    login_center.start(name)
    assert login_center.check(name)[0]=='pending'
    hold.set()
    import time
    deadline=time.monotonic()+2
    while browser155.pending(name) and time.monotonic()<deadline:time.sleep(.005)
    assert not browser155.pending(name)
    assert seen==[cmd]
