import workbench as wb

def record(i):
    return dict(task='로그인 오류',targets=[dict(agent='GPT',reply=f'해결 {i}'),dict(agent='Claude',reply='답변')])

def test_related():
    room=dict(list=[record(i) for i in range(10)])
    rows=wb.related(room,'인증 버그','GPT')
    assert len(rows)==5 and rows[0][4]=='해결 9' and all(r[2]=='GPT' for r in rows)

def test_reset():
    room=dict(list=[record(0)],memory_start=1)
    assert not wb.related(room,'로그인')

def test_trial():
    m=record(1)
    m['targets'][0]['trial154']='X'
    assert not wb.related(dict(list=[m]),'로그인','GPT')

def test_crosscheck():
    m=record(2)
    m['targets'][0]['reply']='처리 시간 10초'
    m['targets'][1]['reply']='시간 20초'
    text=wb.synthesis(m)
    assert '10초' in text and '20초' in text and '주제 │ 시간' in text
    m['targets'].pop()
    assert wb.synthesis(m)==''
