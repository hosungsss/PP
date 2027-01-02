from types import SimpleNamespace
from unittest.mock import Mock
import json
import pytest
from cryptography.exceptions import InvalidTag
import view241,storage,secure,recovery241


@pytest.mark.parametrize('n',[0,1,15,16,17,32,33,1000])
def test_bounds(n):
    rows=[{} for _ in range(n)]
    pos,end=view241.bounds(rows,None)
    seen=set()
    while True:
        assert end-pos<=16
        seen.update(range(pos,end))
        if not pos:break
        pos,end=view241.bounds(rows,rows[max(0,pos-16)])
    assert seen==set(range(n))
    while end<n:
        pos,end=view241.bounds(rows,rows[end])
    assert end==n
    assert view241.bounds(rows,{})==view241.bounds(rows,None)


def test_markdown():
    assert list(view241.styles('# head\n```\n# plain\n```\n|a|b|\n> q\n<script>'))==[
        (1,'heading'),(2,'code'),(3,'code'),(4,'code'),(5,'table'),(6,'quote')]


@pytest.mark.parametrize('legacy',[True,False])
def test_snapshot(tmp_path,legacy,device_store):
    path=tmp_path/'Owner.vault'
    v=secure.Vault(path,new='Owner') if legacy else storage.open_owner(path)
    h=dict(data=[dict(name='QA',created='2026',list=[dict(task='private-message',targets=[])])])
    if legacy:
        v.d['history']=h
        v.event('save')
    else:v.put_history(h)
    app=SimpleNamespace(v=v,save=Mock())
    first=recovery241.snapshot(app)
    second=recovery241.snapshot(app)
    assert first!=second and b'private-message' not in first.read_bytes()
    assert recovery241.read_history(v,first)==h['data']
    obj=json.loads(first.read_bytes())
    bad=bytearray(secure.dec(obj['blob']))
    bad[-1]^=1
    obj['blob']=secure.enc(bad)
    first.write_bytes(secure.dump(obj))
    with pytest.raises(InvalidTag):recovery241.read_history(v,first)
    other=secure.Vault(tmp_path/'Other.vault',new='Owner')
    with pytest.raises(ValueError):recovery241.read_history(other,second)
    assert recovery241.read_history(v,second)==h['data']
    if not legacy:v.close()


def test_checkpoint_failure(tmp_path,device_store,monkeypatch):
    v=storage.open_owner(tmp_path/'Owner.vault')
    monkeypatch.setattr(v,'backup_bytes',lambda:b'bad')
    with pytest.raises(ValueError):recovery241.snapshot(SimpleNamespace(v=v,save=Mock()))
    assert not list((tmp_path/'update-backups').iterdir())
    v.close()
