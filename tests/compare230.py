import time,statistics,workbench as wb
room=dict(list=[dict(task='로그인 지연 대처 방법',targets=[dict(agent='GPT',reply=f'인증 응답 시간 확인 {i}')]) for i in range(10000)])
start=time.perf_counter()
idx=wb.index230(room) if hasattr(wb,'index230') else None
print('index_ms',round((time.perf_counter()-start)*1000,2))
times=[]
for i in range(21):
    start=time.perf_counter()
    hits=wb.rank230(idx,'로그인 속도') if idx else wb.related(room,'로그인 속도')
    assert hits[0][1]==9999
    times.append((time.perf_counter()-start)*1000)
print('median_ms',round(statistics.median(times[1:]),2))
for word in ['로그인을','인증이','지연을','관련없음']:
    print(word,len(wb.related(room,word)))
