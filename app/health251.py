"""Local, content-free lifecycle and timing diagnostics."""
from pathlib import Path
import json
import time
import platform
import sqlite3
from secure import atomic


def mark(v,event):
    path=Path(v.path).parent/'session251.json'
    try:
        prior={}
        if path.is_file() and not path.is_symlink() and path.stat().st_size<4096:
            try:prior=json.loads(path.read_bytes())
            except ValueError:pass
        if event=='running':
            v.unclean251=isinstance(prior,dict) and prior.get('event') in ('running','failed')
        atomic(path,json.dumps(dict(event=event,at=int(time.time()))).encode())
    except OSError:pass


def summary(app):
    v=app.v
    report=dict(version='2.5.1',system=platform.system(),sqlite=sqlite3.sqlite_version,
                unclean=getattr(v,'unclean251',None),rooms=len(app.rooms),
                loaded=sum(len(r['list']) for r in app.rooms),
                deferred=sum(getattr(v,'remaining',lambda r:0)(r) for r in app.rooms),
                errors=getattr(app,'errors251',{}),timings={})
    for a in ('피클','뮤즈','Gemini','Claude','GPT'):
        rows=[r for r in v.d['sent'].values() if r.get('peer')==a]
        if not rows:continue
        latest=max(rows,key=lambda r:r.get('at',0))
        report['timings'][a]={k:latest[k] for k in ('tries','uploadMs251','queueSec251','responseSec251') if type(latest.get(k)) in (int,float)}
    return report


def error(app,kind):
    counts=app.__dict__.setdefault('errors251',{})
    counts[kind]=counts.get(kind,0)+1
