import time,statistics
from types import SimpleNamespace as Obj
import monitor
rows=[dict(targets=[dict(agent=monitor.NAMES[i%3],web=True,id=str(i),reply='ok',elapsed155=1,time='2026-12-31T11:30:00+09:00')]) for i in range(10000)]
app=Obj(v=Obj(d=dict(sent={})),rooms=[dict(list=rows)])
times=[]
for i in range(32):
 start=time.perf_counter()
 result=monitor.stats(app)
 times.append(1000*(time.perf_counter()-start))
 assert sum(r['directSuccess'] for r in result.values())==len(rows)
print(round(statistics.median(times[2:]),3))
