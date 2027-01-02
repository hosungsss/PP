import hashlib
import secure,storage,recovery241
from types import SimpleNamespace
from unittest.mock import Mock
import pytest


def test_restore(tmp_path,device_store):
    path=tmp_path/'Owner.vault'
    v=storage.open_owner(path)
    msg=dict(task='original',targets=[dict(id=secure.new_id(),agent='GPT',reply='response')])
    room=dict(name='test',recipients=['GPT'],created='2026',list=[msg],draft='original draft')
    h=dict(agents=['GPT'],data=[room],notes=['saved'],sound={'enabled':False})
    uid=secure.new_id()
    v.d['sent'][uid]=dict(peer='GPT',stage='post',at=secure.timestamp(),state='전송 대기',packet='old')
    v.put_history(h)
    app=SimpleNamespace(v=v,busy=False,installing=False,worker=SimpleNamespace(child=None),save=Mock())
    h['github_readable']={'피클':True,'뮤즈':True}
    room['group_mail']=['피클','뮤즈']
    v.put_history(h)
    src=recovery241.snapshot(app)
    checksum=hashlib.sha256(src.read_bytes()).digest()
    h['github_readable']={}
    room['group_mail']=[]
    room['draft']='new draft'
    h['notes']=[]
    v.put_history(h)
    with pytest.raises(ValueError):recovery241.restore(app,src,b'wrong')
    app.busy=True
    with pytest.raises(ValueError):recovery241.restore(app,src,checksum)
    app.busy=False
    rollback=recovery241.restore(app,src,checksum)
    v.close()
    v=storage.open_owner(path)
    assert recovery241.read_history(v,rollback)[0]['draft']=='new draft'
    assert v.d['history']['data'][0]['draft']=='original draft'
    assert not v.d['history']['github_readable']
    assert not v.d['history']['data'][0].get('group_mail')
    assert v.d['history']['notes']==['saved'] and v.d['history']['paused120']
    assert v.d['history']['data'][0]['list']==[msg]
    assert v.d['sent'][uid]['stage'] is None and 'packet' not in v.d['sent'][uid]
    assert v.d['sent'][uid]['state'].endswith('취소')
    v.close()
