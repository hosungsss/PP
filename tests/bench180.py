"""Compare status checks with identical 50 ms simulated probes."""
from unittest.mock import patch
from statistics import median
import time
import monitor

def probe(name):
    time.sleep(.05)
    return 'ok', name

def run():
    with patch.object(monitor.components,'NAMES',[]),patch.object(monitor.login_center.fast156,'agy',lambda:None),patch.object(monitor.login_center,'check',probe):
        times=[]
        for _ in range(10):
            start=time.perf_counter()
            assert monitor.check(None)['login']==dict(zip(monitor.NAMES,monitor.NAMES))
            times.append(round((time.perf_counter()-start)*1000,2))
        print(times,'median_ms',median(times))

if __name__=='__main__':run()
