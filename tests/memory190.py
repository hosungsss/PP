import gc,tracemalloc
from types import SimpleNamespace as Obj
import monitor
app=Obj(rooms=[dict(list=[dict(targets=[dict(agent='GPT',id=str(i),web=True,reply='ok',time=str(i),first170=i)]) for i in range(100)])],v=Obj(d={'sent':{}}))
tracemalloc.start()
for j in range(20):
 for _ in range(500):monitor.stats(app)
 gc.collect()
 print((j+1)*500,tracemalloc.get_traced_memory(),flush=True)
