"""Run from checkout root. Set PP_ROOT to compare another checkout."""

import json, os, platform, sqlite3, sys, time, tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(os.getenv("PP_ROOT", ".")).resolve() / "app"))
import automatic, exchange, secure, storage


def p95(fn):
    for _ in range(5):
        fn()
    samples = []
    for _ in range(100):
        start = time.perf_counter_ns()
        fn()
        samples.append((time.perf_counter_ns() - start) / 1e6)
    return round(sorted(samples)[94], 4)


def run(root, n):
    db = storage.Store.create(root / "store.db")
    assert db._fts and db.conn.execute("pragma journal_mode").fetchone()[0] == "wal"
    rows = [
        dict(
            task=f"일반 기록 {i}" + (" needle" if i % 997 == 0 else ""),
            targets=[dict(id=secure.new_id(), agent="Peer", reply="완료")],
        )
        for i in range(n)
    ]
    rooms = [dict(name="room", created="", list=rows)]
    db.put_history(dict(data=rooms))
    out = dict(
        n=n,
        hits=len(db.search("needle")),
        rare_ms=p95(lambda: db.search("needle")),
        common_ms=p95(lambda: db.search("기록")),
    )
    app = NS(
        root=NS(after=lambda *_: None),
        pump=None,
        tray=None,
        h={},
        rooms=rooms,
        v=NS(d=dict(route=True, sent={}, used={})),
    )
    poll = lambda: automatic.Auto.pump(app)
    out["poll_ms"] = p95(poll)
    t = time.process_time()
    for _ in range(100):
        poll()
    out["cpu_pct_700ms"] = round((time.process_time() - t) / 70 * 100, 5)
    tracemalloc.start()
    for _ in range(10):
        poll()
    out["poll_peak_bytes"] = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    peer = secure.Vault(root / "peer", new="Peer")
    db.trust(peer.public())
    peer.trust(db.public())
    calls = 0

    def check(self):
        nonlocal calls
        calls += 1

    exchange.invalidate()
    with patch.object(exchange.Exchange, "_verify", check):
        channel = exchange.Exchange(dict(type="GitHub", repo="test/local", repo_id=1))
        elapsed = 0
        for row in rows:
            uid = row["targets"][0]["id"]
            pkt = secure.envelope(db, "Peer", uid, "안녕하세요")
            channel.verify()
            start = time.perf_counter_ns()
            secure.unpack(peer, pkt, uid, "Owner")
            elapsed += time.perf_counter_ns() - start
        out.update(unpack_us=round(elapsed / n / 1000, 2), cache_hits=n + 1 - calls, checks=n + 1)
    db.close()
    print(json.dumps(out), flush=True)


if __name__ == "__main__":
    print(platform.system(), platform.machine(), platform.python_version(), sqlite3.sqlite_version)
    for n in map(int, sys.argv[1:] or [1000, 10000, 50000]):
        with (
            TemporaryDirectory() as tmp,
            patch.object(secure, "device", return_value=os.urandom(32)),
        ):
            run(Path(tmp), n)
