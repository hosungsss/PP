from types import SimpleNamespace as Obj
from unittest.mock import Mock
import hashlib
import pytest
import webchat,mailbox9,login_center as lc,updater,workbench

@pytest.mark.parametrize('blocked',[True,False])
def test_atomic_mail(monkeypatch,blocked):
    v=Obj(d=dict(sent={'old':{}}))
    def reserve(v,m,r,**kwargs):
        if r['id']=='b':
            if blocked:r['blocked']=True
            else:raise OSError()
        else:v.d['sent'][r['id']]={}
    monkeypatch.setattr(mailbox9,'reserve',reserve)
    assert not webchat.reserve_group(v,[dict(id='a'),dict(id='b')],'question')
    assert v.d['sent']=={'old':{}}

def test_colliding_ids(monkeypatch):
    stub=Mock()
    monkeypatch.setattr(mailbox9,'reserve',stub)
    v=Obj(d=dict(sent={'old':{}}))
    for ids in [['old'],['a','a']]:
        assert not webchat.reserve_group(v,[dict(id=i) for i in ids],'q')
    stub.assert_not_called()

def test_auth_overlap(monkeypatch):
    monkeypatch.setattr(lc.browser155,'status',lambda n:None)
    monkeypatch.setattr(lc.browser155,'pending',lambda n:True)
    monkeypatch.setattr(lc.fast156,'agy',lambda:'fake')
    monkeypatch.setattr(lc.fast156,'command',Mock(return_value=Obj(returncode=0)))
    assert lc.probe170('Gemini')[0]=='pending'

def test_login_oserror(monkeypatch):
    monkeypatch.setattr(lc,'_check',Mock(side_effect=OSError('private')))
    status,note=lc.probe170('Gemini')
    assert status=='err' and 'private' not in note

def test_cache_snapshot():
    d=dict(list=[],cut230={'GPT':1})
    before=workbench.stamp230(d)
    d['cut230']['GPT']=3
    assert before!=workbench.stamp230(d)

def test_link_rejected(tmp_path):
    original=tmp_path/'real'
    original.write_bytes(b'test')
    link=tmp_path/'link'
    try:link.symlink_to(original)
    except OSError:pytest.skip('symlink unavailable')
    a=dict(size=4,digest='sha256:'+hashlib.sha256(b'test').hexdigest())
    updater.verify(original,a)
    with pytest.raises(ValueError):updater.verify(link,a)
