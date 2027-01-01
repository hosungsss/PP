"""Measure warm ranking allocations separately from the corpus and index."""
import tracemalloc,time,statistics
import workbench as wb
room=dict(list=[dict(task='로그인 오류',targets=[dict(agent=n,reply='로그인 응답') for n in ('GPT','Claude')]) for _ in range(10000)])
t=time.perf_counter()
idx=wb.index230(room)
print('index_ms',round((time.perf_counter()-t)*1000,2))
durations=[]
for _ in range(11):
    start=time.perf_counter()
    rows=wb.rank230(idx,'인증')
    durations.append(1000*(time.perf_counter()-start))
tracemalloc.start()
assert wb.rank230(idx,'인증')==rows and len(rows)==5
print('median_ms',round(statistics.median(durations[1:]),2),'peak_bytes',tracemalloc.get_traced_memory()[1])
