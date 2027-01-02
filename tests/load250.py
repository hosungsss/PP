"""Offline synthetic encrypted store benchmark. Run from app with PYTHONPATH=."""
import os
import time
import tempfile
from pathlib import Path
from unittest.mock import patch
import storage
import secure

def run(count=100000):
    with tempfile.TemporaryDirectory() as tmp,patch.object(secure,'device',return_value=os.urandom(32)):
        path=Path(tmp)/'Owner.vault'
        v=storage.open_owner(path)
        messages=[dict(task=f'질문 {i}',targets=[dict(agent='GPT',id=secure.new_id(),reply='합성 답변')]) for i in range(count)]
        messages[-1]['targets'][0]['reply']='고유표식'
        start=time.perf_counter()
        v.put_history(dict(data=[dict(name='부하 시험',list=messages)]))
        v.close()
        del messages,v
        print('write',count,time.perf_counter()-start,flush=True)
        start=time.perf_counter()
        v=storage.open_owner(path)
        print('open',time.perf_counter()-start,'FTS',v._fts,flush=True)
        start=time.perf_counter()
        assert v.put_draft(v.d['history']['data'][0],'초안')
        print('draft ms',round((time.perf_counter()-start)*1000,3))
        for q in ('고유표식','질문','없음'):
            start=time.perf_counter()
            hits=v.search(q)
            print(q,len(hits),'ms',round((time.perf_counter()-start)*1000,3),flush=True)
            assert len(hits)=={'고유표식':1,'질문':50,'없음':0}[q]
        v.close()

if __name__=='__main__':run()
