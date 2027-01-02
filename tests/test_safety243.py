from types import SimpleNamespace
from unittest.mock import patch
import sqlite3
import pytest
import storage
import webchat


def test_retry_after_partial_write(tmp_path,device_store):
    path=tmp_path/'Owner.vault'
    v=storage.open_owner(path)
    h=dict(data=[dict(name='room',list=[dict(task=str(i),targets=[dict(reply=str(i))]) for i in range(131)])])
    v.put_history(h)
    h['data'][0]['list'][64]['targets'][0]['reply']='retry'
    h['data'][0]['list'].append(dict(task='last',targets=[]))
    with patch.object(v,'_flush_used',side_effect=sqlite3.OperationalError('full')):
        with pytest.raises(sqlite3.OperationalError):
            v.put_history(h)
    assert not v.conn.in_transaction
    assert v.conn.execute('SELECT count(*) FROM message').fetchone()==(131,)
    v.put_history(h)
    v.close()
    v=storage.open_owner(path)
    assert v.d['history']==h
    v.close()


def test_low_space(tmp_path):
    ch=SimpleNamespace(app=SimpleNamespace(v=SimpleNamespace(path=tmp_path/'Owner.db')),w=None)
    with patch('shutil.disk_usage',return_value=SimpleNamespace(free=1024)),patch('tkinter.messagebox.showwarning') as warn:
        assert not webchat.space_ok(ch)
        warn.assert_called_once()


def test_orphan_rejected(tmp_path,device_store):
    path=tmp_path/'Owner.vault'
    v=storage.open_owner(path)
    v.put_history(dict(data=[dict(name='room',list=[dict(task='x',targets=[])])]))
    v.conn.execute('PRAGMA foreign_keys=OFF')
    v.conn.execute('DELETE FROM room')
    db=v.path
    v.close()
    with pytest.raises((ValueError,storage.StorageError)):
        storage.Store.open(db)


def test_interrupted_log(tmp_path):
    import json
    import soak210
    log=tmp_path/'heartbeat.jsonl'
    first=dict(status='RUNNING',at=1,elapsed=0,target=72)
    last=dict(status='PASS',at=73,elapsed=72,target=72)
    log.write_text(json.dumps(first)+'\n'+json.dumps(last))
    assert soak210.check(log)=='INTERRUPTED'
    log.write_text('{')
    assert soak210.check(log)=='INVALID'
