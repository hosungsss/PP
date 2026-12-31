import time,tracemalloc
import workbench
workbench.related(dict(list=[]),"인증")
for count in [1000,10000]:
    room=dict(list=[dict(task='로그인 지연 대처 방법',targets=[dict(agent='GPT',reply=f'인증 응답 시간 확인 {i}')]) for i in range(count)])
    tracemalloc.start()
    started=time.perf_counter()
    hits=workbench.related(room,'로그인 속도')
    duration=time.perf_counter()-started
    peak=tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert len(hits)==5 and hits[0][1]==count-1
    print(count,round(duration,4),peak)
