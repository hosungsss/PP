import json
import pytest
import live153
from exchange import LinkError


def feed(name,events):
    seen=[]
    result=live153.events([json.dumps(e).encode() for e in events],name,seen.append)
    return seen,result


def test_claude_partial():
    seen,result=feed('Claude',[dict(type='stream_event',event=dict(delta=dict(type='text_delta',text='첫 문장 다음'))),dict(type='result',result='첫 문장 다음 문장')])
    assert seen==['첫 문장'] and result=='첫 문장 다음 문장'


def test_gemini_stream():
    seen,result=feed('Gemini',[dict(type='message',role='user',content='omit'),dict(type='message',role='assistant',content='첫 답'),dict(type='message',role='assistant',content='변'),dict(type='result',status='success')])
    assert seen==['첫'] and result=='첫 답변'


def test_gpt_message():
    seen,result=feed('GPT',[dict(type='item.completed',item=dict(type='agent_message',text='hello there'))])
    assert seen==['hello'] and result is None


@pytest.mark.parametrize('kind',['error','tool_use','tool_result','turn.failed'])
def test_reject_event(kind):
    with pytest.raises(LinkError):
        feed('Gemini',[dict(type=kind)])


def test_no_unfinished_token():
    seen,_=feed('Gemini',[dict(type='message',role='assistant',content='답변 password=secret')])
    assert seen==['답변']


def test_recovered_gpt_stream():
    lines=[b'CLI initialized\n',b'{"type":"error","message":"Reconnecting... 1/5"}',
           b'{"type":"item.completed","item":{"type":"agent_message","text":"ready"}}',
           b'{"type":"turn.completed"}']
    assert live153.events(lines,'GPT',lambda _:None)=='ready'


def test_google_settings_alone_do_not_authorize(monkeypatch,tmp_path):
    import login_center as lc
    monkeypatch.setattr(lc.shutil,'which',lambda _: 'node')
    monkeypatch.setattr(lc.gemini_agent,'PROFILE',tmp_path)
    monkeypatch.setattr(lc.gemini_agent,'CLI',tmp_path/'gemini.js')
    lc.gemini_agent.CLI.touch()
    monkeypatch.setattr(lc.gemini_agent,'state',lambda:'configured')
    assert lc.check('Gemini')[0]=='wait'
    (tmp_path/'.gemini').mkdir()
    (tmp_path/'.gemini/oauth_creds.json').write_text('dummy')
    assert lc.check('Gemini')[0]=='info'


@pytest.mark.parametrize('name',['GPT','Claude','Gemini'])
def test_live_subprocess_round_trip(tmp_path,name):
    import os,sys
    events={
        'GPT':[dict(type='item.completed',item=dict(type='agent_message',text='hello world')),dict(type='turn.completed')],
        'Claude':[dict(type='stream_event',event=dict(delta=dict(type='text_delta',text='hello world'))),dict(type='result',result='hello world')],
        'Gemini':[dict(type='message',role='assistant',content='hello world'),dict(type='result',status='success')]
    }
    script="import sys; assert sys.stdin.buffer.read()==b'question';print('startup');print("+repr('\n'.join(json.dumps(e) for e in events[name]))+")"
    seen=[]
    result=live153.run([sys.executable,'-c',script],b'question',tmp_path,os.environ.copy(),name,seen.append,tmp_path/'absent' if name=='GPT' else None)
    assert seen==['hello'] and result=='hello world'
