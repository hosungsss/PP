"""Measure temporary Python allocations for the chat list timestamp only."""
import tracemalloc,sys,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from desktop import App

def baseline(_,d):
    return max([d.get('created','')]+[m['at'] for m in d['list']]+[r.get('time','') for m in d['list'] for r in m['targets']])

def measure(fn,d):
    samples=[]
    for _ in range(7):
        tracemalloc.start()
        assert fn(None,d)=='2026-12-30T23:00'
        samples.append(tracemalloc.get_traced_memory()[1])
        tracemalloc.stop()
    return statistics.median(samples)

if __name__=='__main__':
    d={'list':[dict(at='2026-12-29',targets=[{},dict(time='2026-12-30T23:00')]) for _ in range(10000)]}
    before,after=measure(baseline,d),measure(App.latest,d)
    print('Peak temporary bytes (median):',before,after)
    assert after<before
