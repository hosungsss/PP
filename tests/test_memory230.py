import workbench as wb

def test_agent_cut():
    room=dict(list=[dict(task='로그인이',targets=[dict(agent=n,reply='인증') for n in ('GPT','Claude')])],cut230={'GPT':1})
    idx=wb.index230(room)
    assert not wb.rank230(idx,'인증','GPT')
    assert wb.rank230(idx,'로그인을')[0][2]=='Claude'
    assert wb.index230(room,lambda:True)==([],{})

def test_links():
    assert wb.evidence230('https://example.org https://example.org')==1
    assert wb.evidence230('근거 미확인')==0

def test_relevance():
    room=dict(list=[dict(task='로그인 에러',targets=[dict(agent='GPT',reply='인증')]),dict(task='로그인',targets=[dict(agent='Claude',reply='기타 자료')])])
    assert wb.related(room,'로그인 오류')[0][2]=='GPT'
