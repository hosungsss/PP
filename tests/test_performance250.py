from types import SimpleNamespace
from unittest.mock import Mock,patch
import performance250 as perf
import storage
import webchat


def test_lanes():
    app=SimpleNamespace(h={},done=Mock())
    keys=[('web',i,'Claude' if i==3 else 'GPT',i) for i in range(5)]
    with patch.object(perf.threading,'Thread') as thread:
        for k in keys:perf.enqueue(app,k,Mock(),Mock())
        assert thread.call_count==3
        perf.advance(app,keys[1])
        assert thread.call_count==4
        app.h['paused120']=True
        perf.advance(app,keys[0])
        assert thread.call_count==4 and app.done.put.call_args.args[0][0]==keys[4]


def test_recover_once():
    msg=dict(task='ask',targets=[dict(web=True)])
    room=dict(list=[msg],draft='new')
    assert perf.recover([room])==1 and room['draft']=='new'
    assert perf.recover([room])==0


def test_save_retry_only():
    app=Mock(saving250=False)
    app.save.side_effect=[OSError(),None]
    perf.retry_save(app)
    for _ in range(2):app.root.after.call_args.args[1]()
    assert app.save.call_count==2 and not app.saving250 and not app.job.called


def test_used_request():
    v=SimpleNamespace(d=dict(sent={},used={'duplicate':{}}))
    assert not webchat.reserve_group(v,[dict(id='duplicate')],'x')


def test_saved_search(tmp_path,device_store):
    v=storage.open_owner(tmp_path/'Owner.vault')
    v.put_history(dict(data=[dict(name='방',list=[dict(task='첫 질문',targets=[dict(agent='GPT',reply='검증 성공')]),dict(task='second',targets=[])])]))
    for enabled in (v._fts,False):
        v._fts=enabled
        assert list(perf.saved_rows(v,'검증'))==[('방',0,'첫 질문',[('GPT','검증 성공')])]
        assert not list(perf.saved_rows(v,'없는 질문'))
        assert next(perf.saved_rows(v,''))[1]==1
    v.close()


def test_incremental_draft(tmp_path,device_store):
    import sqlite3
    import pytest
    path=tmp_path/'Owner.vault'
    v=storage.open_owner(path)
    room=dict(name='chat',draft='before',list=[dict(task='original',targets=[])])
    assert not v.put_draft(room,'not saved')
    v.put_history(dict(data=[room]))
    v.conn.execute("CREATE TEMP TRIGGER fail BEFORE UPDATE ON room BEGIN SELECT RAISE(ABORT,'full'); END")
    with pytest.raises(sqlite3.IntegrityError):v.put_draft(room,'failed')
    assert room['draft']=='before'
    v.conn.execute('DROP TRIGGER fail')
    assert v.put_draft(room,'after')
    room['name']='changed'
    assert not v.put_draft(room,'different')
    v.close()
    v=storage.open_owner(path)
    saved=v.d['history']['data'][0]
    assert saved['draft']=='after' and saved['name']=='chat' and saved['list'][0]['task']=='original'
    v.close()
