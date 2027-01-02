"""Offline SQLite stress test using the production encrypted incremental writer."""
import time
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
import storage


def run(total=1000000):
    with tempfile.TemporaryDirectory() as folder,patch('secure.device',return_value=os.urandom(32)):
        path=Path(folder)/'Owner.vault'
        v=storage.open_owner(path,paged=True)
        room=dict(name='부하 시험',list=[])
        h=dict(data=[room])
        start=time.perf_counter()
        for base in range(0,total,5000):
            room['list'].extend(dict(task=f'질문 {i}',at='2027-01-02T00:00:00+00:00',
                                    targets=[dict(agent='GPT',id=str(i),reply='응답')]) for i in range(base,base+5000))
            v.put_history(h)
            v.trim_saved(room)
            assert len(room['list'])==128 and v.remaining(room)==base+5000-128
            if (base+5000)%100000==0:
                print(base+5000,'elapsed',round(time.perf_counter()-start,3),flush=True)
                v.close()
                opened=time.perf_counter()
                v=storage.open_owner(path,paged=True)
                h=v.d['history']
                room=h['data'][0]
                print('open',round(time.perf_counter()-opened,3),'resident',len(room['list']),flush=True)
                if Path('/proc/self/status').exists():
                    print(next(s for s in Path('/proc/self/status').read_text().splitlines() if s.startswith('VmRSS')),flush=True)
        assert v.earlier(room)==64 and room['list'][0]['task']==f'질문 {total-192}'
        room['list'][-1]['targets'][0]['reply']='수정'
        result=v.put_history(h)
        assert result['targets']==1 and not result['messages']
        assert v.conn.execute('SELECT count(*) FROM message').fetchone()==(total,)
        assert v.conn.execute('PRAGMA integrity_check').fetchone()==('ok',)
        assert v.earlier(room,1)==1
        from performance250 import saved_rows
        assert next(saved_rows(v,'질문 0'))[1]==0
        print('PASS',total,'rows, oldest search, paging, incremental reply, integrity',flush=True)
        v.close()

if __name__=='__main__':run()
