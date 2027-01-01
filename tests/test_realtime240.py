from types import SimpleNamespace
from unittest.mock import Mock
import realtime240 as rt


def test_coalesce_and_remove(monkeypatch):
    app=SimpleNamespace(previews={'x':''},active190={'x':('GPT',10)})
    monkeypatch.setattr(rt.time,'monotonic',lambda:10.125)
    label=Mock()
    row={}
    rt.watch(app,'x',label,row)
    for n in range(1000):app.previews['x']=str(n)
    rt.flush(app)
    rt.flush(app)
    label.config.assert_called_once_with(text='999')
    assert row=={'paint240':.125}
    label.winfo_exists.return_value=False
    rt.flush(app)
    assert not app.visible240


def test_independent_streams():
    app=SimpleNamespace(previews={'a':'first','b':'second'})
    a,b=Mock(),Mock()
    rt.watch(app,'a',a,{})
    rt.watch(app,'b',b,{})
    app.previews.pop('a')
    app.previews['b']='next'
    rt.flush(app)
    assert list(app.visible240)==['b']
    a.config.assert_called_once_with(text='first')
    b.config.assert_called_with(text='next')


def test_polling():
    assert [rt.interval(s,3) for s in (0,29,30)]==[3,3,6]
    assert rt.interval(90,6)==10
    sent={'x':dict(state='기록 완료'),'y':dict(state='전송 취소'),'z':dict(state='만료')}
    assert rt.waiting(sent,{})
    assert not rt.waiting(sent,{'x':True})
