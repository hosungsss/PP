"""Run in a graphical test environment. Append-only, per-run heartbeat log."""
from pathlib import Path
import json,os,subprocess,sys,time,uuid

def check(path):
    try:return _status(path)
    except (OSError,ValueError,KeyError,TypeError):return "INVALID"

def _status(path):
    entries=[json.loads(line) for line in path.read_text().splitlines()]
    if not entries:return 'EMPTY'
    last=entries[-1]
    if any(a['status']!='RUNNING' or not 0<=b['at']-a['at']<=45 or b['target']!=a['target'] or b['elapsed']<a['elapsed'] for a,b in zip(entries,entries[1:])):return 'INTERRUPTED'
    if last['status']=='PASS' and (last['elapsed']<last['target'] or entries[0]['status']!='RUNNING'):return 'INVALID'
    if last['status']=='RUNNING' and time.time()-last['at']>45:return 'STALE'
    return last['status']

def run(seconds,path):
    if not 0<seconds<=259200:raise ValueError('duration')
    pulse=path.with_suffix('.pulse')
    start=time.monotonic()
    with path.open('x',encoding='utf8') as log:
        def emit(status):
            log.write(json.dumps(dict(status=status,at=time.time(),elapsed=round(time.monotonic()-start,2),target=seconds))+'\n')
            log.flush()
            os.fsync(log.fileno())
        emit('RUNNING')
        with subprocess.Popen([sys.executable,'-B','-s','-X','utf8',str(Path(__file__).with_name('soak200.py')),str(seconds),str(pulse)]) as proc:
            try:
                while proc.poll() is None:
                    if time.monotonic()-start>seconds+90:raise TimeoutError
                    try:proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        if time.monotonic()-start>45 and (not pulse.exists() or time.time()-pulse.stat().st_mtime>45):
                            raise TimeoutError('UI heartbeat missing')
                        emit('RUNNING')
                if proc.returncode or time.monotonic()-start<seconds:raise RuntimeError('incomplete')
            except BaseException:
                if proc.poll() is None:proc.kill()
                emit('FAILED')
                raise
        pulse.unlink(missing_ok=True)
        emit('PASS')

if __name__=='__main__':
    if sys.argv[1]=='check':
        result=check(Path(sys.argv[2]))
        print(result)
        sys.exit(0 if result=='PASS' else 1)
    else:
        dest=Path('soak-'+uuid.uuid4().hex+'.jsonl')
        print(dest.resolve(),flush=True)
        run(int(sys.argv[1]),dest)
