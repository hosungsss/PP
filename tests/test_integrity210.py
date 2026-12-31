from types import SimpleNamespace as Obj
from unittest.mock import Mock
import monitor,pytest

@pytest.mark.parametrize('order',[True,False])
def test_latest(order):
    def room(n):
        t=dict(agent='GPT',id=str(n),web=True,trial154='OK',reply='OK' if n==1 else 'bad')
        return dict(list=[dict(at=f'2027-01-0{n}T01:00:00+09:00',targets=[t])])
    rooms=[room(1),room(2)]
    if order:rooms.reverse()
    app=Obj(rooms=rooms,v=Obj(d=dict(sent={},used={})))
    assert monitor.stats(app)['GPT']['test']=='불일치'

@pytest.mark.parametrize('switch',[True,False])
def test_no_orphan(monkeypatch,switch):
    d=dict(route=dict(type='GitHub',repo='example/example',repo_id=5),sent={},used={})
    ch=Obj(d=dict(list=[]),render=Mock())
    app=Obj(v=Obj(d=d,event=Mock()),h={'last_test':{'피클':'previous'}},mail={'피클':True},busy=False,installing=False,direct=lambda _:ch,refresh=Mock(),save=Mock(side_effect=None if switch else OSError))
    def approve(*a,**kw):
        if switch:d['route']['repo']='other/repo'
        return True
    monkeypatch.setattr(monitor.mb,'askyesno',approve)
    monkeypatch.setattr(monitor.mb,'showinfo',Mock())
    monkeypatch.setattr(monitor.login_center.browser155,'pending',lambda _:False)
    monitor.trial(app,'피클',None)
    assert not d['sent'] and not ch.d['list'] and app.h['last_test']['피클']=='previous'
    assert app.save.call_count==int(not switch)
