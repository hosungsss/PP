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
