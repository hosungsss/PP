import io,json,sys,threading,time
from types import SimpleNamespace
import pytest
import sessions,reason160 as rr,live153,fast156
from exchange import LinkError


@pytest.mark.parametrize('n',rr.NAMES)
@pytest.mark.parametrize('level',rr.LEVELS)
def test_effort_propagates(monkeypatch,tmp_path,n,level):
    p=tmp_path/'fake'
    p.write_bytes(b'binary')
    b=dict(cli=n,path=str(p),sha=sessions.fp(p))
    model={'GPT':'gpt-demo','Gemini':'gemini-demo','Claude':'opus'}[n]
    if n=='Gemini':b['model156']=model
    ch=SimpleNamespace(d={'reason160':{n:dict(level=level,model=model)}})
    row={'agent':n}
    rr.snapshot(ch,row,b)
    assert row['level160']==level
    def call(*args,**kwargs):
        return SimpleNamespace(returncode=0,stdout=b'Logged in using ChatGPT' if n=='GPT' else b'{"loggedIn":true,"authMethod":"claude.ai"}')
    def run(args,msg,tmp,env,*rest):
        if n=='GPT':
            assert args[args.index('--model')+1]==model
            assert ('model_reasoning_effort="'+level+'"' in args)==(level!='auto')
        if n=='Claude':
            assert env['ANTHROPIC_MODEL']==model
            assert env.get('CLAUDE_CODE_EFFORT_LEVEL','auto')==level
        if n=='Gemini':
            assert args[args.index('--model')+1]==model
            assert (args[args.index('--effort')+1] if '--effort' in args else 'auto')==level
        return 'OK'
    monkeypatch.setattr(fast156,'agy',lambda:p)
    monkeypatch.setattr(fast156,'google_models',lambda p:['gemini-demo'])
    monkeypatch.setattr(fast156,'google_levels',lambda *args:rr.LEVELS)
    monkeypatch.setattr(sessions.subprocess,'run',call)
    monkeypatch.setattr(live153,'run',run)
    assert sessions.run(dict(rr.attach(b,row),_preview=lambda t:None),n,'test')=='OK'


def test_cancel_process(tmp_path):
    stop=rr.Stop()
    def preview(t):pass
    preview.control=stop
    timer=threading.Timer(.3,stop.request)
    start=time.monotonic()
    timer.start()
    try:
        with pytest.raises((LinkError,ValueError)):
            live153.run([sys.executable,'-c','import time;time.sleep(8)'],b'',tmp_path,{},'GPT',preview)
        assert time.monotonic()-start<4 and stop.stopped
    finally:timer.cancel()


def test_unsupported_and_invalid():
    ch=SimpleNamespace(d={'reason160':{'Gemini':dict(model='gemini-demo',level='max')}})
    r=dict(agent='Gemini')
    rr.snapshot(ch,r,{'cli':'Gemini'})
    assert r['level160']=='auto' and not r['model160']
    with pytest.raises(LinkError):rr.attach({},dict(r,model160='--unsafe'))


def test_claude_catalog(monkeypatch):
    data=dict(type='control_response',response=dict(request_id='models160',subtype='success',response=dict(models=[
        dict(value='sonnet',supportedEffortLevels=['low','high']),dict(value='haiku',supportsEffort=False)])))
    def run(*a,**kw):
        assert json.loads(kw['input'])['type']=='control_request'
        return SimpleNamespace(stdout=json.dumps(data).encode())
    monkeypatch.setattr(rr.subprocess,'run',run)
    assert rr.claude_models('fake',{})=={'sonnet':('auto','low','high'),'haiku':('auto',)}


def test_codex_catalog(monkeypatch):
    class P:
        def __enter__(self):
            self.stdin=io.BytesIO()
            self.stdout=io.BytesIO(b'{"id":1,"result":{}}\n{"id":2,"result":{"data":[{"model":"gpt-demo","isDefault":true,"supportedReasoningEfforts":[{"reasoningEffort":"high"}]}]}}\n')
            return self
        def __exit__(self,*a):pass
        def poll(self):return 0
        def kill(self):pass
    monkeypatch.setattr(rr.subprocess,'Popen',lambda *a,**kw:P())
    assert rr.codex_models('fake',{})=={'':('auto','high'),'gpt-demo':('auto','high')}


def test_saved_settings_survive_store_reopen_without_once(device_store,tmp_path):
    import storage
    db=tmp_path/'Owner.store.db'
    store=storage.Store.create(db,new='Owner')
    saved=dict(GPT=dict(model='gpt-demo',level='high'),Claude=dict(model='opus',level='max'))
    room=dict(name='연구',recipients=['GPT','Claude'],created='2026-12-30T01:00:00+00:00',list=[],reason160=saved)
    ch=SimpleNamespace(d=room,once160=dict(GPT=dict(model='gpt-demo',level='low')))
    assert rr.settings(ch)['GPT']['level']=='low'
    store.put_history(dict(data=[room]))
    store.close()
    check=storage.Store.open(db)
    try:
        loaded=check.d['history']['data'][0]
        assert rr.settings(SimpleNamespace(d=loaded))==saved
        assert 'once160' not in loaded
    finally:check.close()
