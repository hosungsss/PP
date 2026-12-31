import pytest
import browser155 as auth
import monitor
from types import SimpleNamespace as Obj
from exchange import LinkError

@pytest.mark.parametrize('name',['Claude','GPT','Gemini'])
def test_block_switch(monkeypatch,name):
    import sessions,fast156
    monkeypatch.setattr(sessions,'locate',lambda n:'/mock')
    monkeypatch.setattr(fast156,'agy',lambda:'/mock')
    for _ in range(100):
        assert auth.reserve(name)
        try:
            with pytest.raises(LinkError,match='답변이 끝난'):auth.start(name,{})
        finally:auth.release(name)
    assert not auth.pending(name)

def test_metrics():
    items=[dict(web=True,agent='GPT',id=str(i),reply='ok',connect163=i) for i in [1,3]]
    items.append(dict(web=True,agent='GPT',id='4',failure='인증 필요'))
    app=Obj(v=Obj(d={'sent':{}}),rooms=[dict(list=[dict(targets=items)])])
    row=monitor.stats(app)['GPT']
    assert (row['successPct'],row['connectFirstMeanSec'],row['failureTypes'])==(66.7,2,{'인증':1})
