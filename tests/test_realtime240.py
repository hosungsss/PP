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


def test_search_fields_casefold_and_recency():
    import workbench
    msgs=[dict(task='한글',at=f'{i:03d}',image={'name':'사진.png'},
               targets=[dict(agent='Claude',reply='Straße'),dict(agent='GPT',reply=None)]) for i in range(110)]
    rooms=[dict(name='연구',list=msgs[::2]),dict(name='연구',list=msgs[1::2])]
    for query in ('한글','연구','연구 STRASSE','연구 한글 gpt 사진','PNG','claude'):
        assert [m for _,m in workbench.find(rooms,query)]==msgs[::-1][:100]
    assert not workbench.find(rooms,'누락')


def test_generated_request_id_screening(monkeypatch):
    import secure
    import pytest
    flagged='12345678-1234-4567-8abc-abcdefabcdef'
    normal='abcdefab-abcd-4abc-8abc-abcdefabcdef'
    assert secure.valid(flagged)
    with pytest.raises(ValueError,match='SENSITIVE'):secure.screen('relay_read '+flagged)
    monkeypatch.setattr(secure.uuid,'uuid4',Mock(side_effect=[flagged,normal]))
    assert secure.new_id()==normal
    with pytest.raises(ValueError,match='SENSITIVE'):secure.screen(flagged)


def test_native_modal_focus():
    from desktop import safe_focus
    window=Mock()
    window.focus_displayof.side_effect=KeyError('__tk__messagebox')
    window.focus_get.side_effect=KeyError('__tk__messagebox')
    assert safe_focus(window,True) is None and safe_focus(window) is None
