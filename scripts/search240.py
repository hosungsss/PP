"""Synthetic in-memory search benchmark. Run with PYTHONPATH=app."""
import statistics
import time
import workbench

rooms=[dict(name='GPT',list=[dict(at=f'{n:06d}',task=f'연결 질문 {n}',targets=[dict(agent='GPT',reply='정상 응답 '+str(n))]) for n in range(100000)])]
for q,count in [('연결',100),('99999',1),('없음',0)]:
    times=[]
    for _ in range(7):
        start=time.perf_counter()
        result=workbench.find(rooms,q)
        times.append((time.perf_counter()-start)*1000)
        assert len(result)==count
    print(q,count,'median ms',round(statistics.median(times),2),'max ms',round(max(times),2))
