from types import SimpleNamespace
from unittest.mock import Mock
import storage,recovery241,health251,delivery
import pytest


def seed(path,unread=False):
    v=storage.open_owner(path)
    msgs=[dict(task=str(i),targets=[dict(agent='GPT',reply='a',id=str(i))]) for i in range(800)]
    if unread:msgs[0]['targets'][0]['unread']=True
    v.put_history(dict(agents=['GPT'],data=[dict(name='room',recipients=['GPT'],list=msgs)]))
    v.close()
    return storage.open_owner(path,paged=True)


def test_page_save_restore(tmp_path,device_store):
    import hashlib
    path=tmp_path/'Owner.vault'
    v=seed(path)
    h=v.d['history']
    r=h['data'][0]
    assert v.remaining(r)==672 and len(r['list'])==128
    assert v.earlier(r)==64 and r['list'][0]['task']=='608'
    r['list'][0]['targets'][0]['reply']='revised'
    r['list'].append(dict(task='800',targets=[]))
    stats=v.put_history(h)
    assert stats['messages']==1 and stats['targets']==1
    app=SimpleNamespace(v=v,busy=False,installing=False,worker=SimpleNamespace(child=None),save=Mock())
    src=recovery241.snapshot(app)
    assert len(recovery241.read_history(v,src)[0]['list'])==801
    recovery241.restore(app,src,hashlib.sha256(src.read_bytes()).digest())
    v.close()
    v=storage.open_owner(path)
    data=v.d['history']['data'][0]['list']
    assert [m['task'] for m in data]==list(map(str,range(801)))
    assert data[608]['targets'][0]['reply']=='revised'
    v.close()


def test_unread(tmp_path,device_store):
    v=seed(tmp_path/'Owner.vault',True)
    assert len(v.d['history']['data'][0]['list'])==800
    v.close()


def test_fail_closed(tmp_path,device_store):
    v=seed(tmp_path/'Owner.vault')
    room=v.d['history']['data'][0]
    v.conn.execute("UPDATE message SET task=x'01' WHERE idx=671")
    with pytest.raises((ValueError,storage.InvalidTag)):v.earlier(room)
    assert v.remaining(room)==672 and len(room['list'])==128
    v.close()


def test_remove_cold(tmp_path,device_store):
    v=seed(tmp_path/'Owner.vault')
    v.put_history(dict(data=[dict(name='other',list=[])]))
    assert v.conn.execute('SELECT count(*) FROM message').fetchone()==(0,)
    if v._fts:assert v.conn.execute('SELECT count(*) FROM msg_fts').fetchone()==(0,)
    v.close()


def test_health(tmp_path):
    v=SimpleNamespace(path=tmp_path/'a')
    for status in ('running','running','closed','running'):
        health251.mark(v,status)
        if status=='closed':assert v.unclean251
    assert not v.unclean251


def test_block_duplicate_provider_execution():
    data=dict(sent={'q':dict(stage='adapter',state='답변 처리 중')},used={})
    assert delivery.recover_inflight(data)==1 and data['sent']['q']['stage'] is None
    assert not delivery.recover_inflight(data)
