"""Store durability: failed commits, killed processes, damaged files and rows, snapshots, 1.4.1 compatibility."""
import base64
import hashlib
import json
import os
import random
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

import storage
from secure import dump
from storage import DAMAGED, StorageError, Store, open_owner, snapshot_path
from test_storage import AT, UID, make_history, raw_database_bytes

APP = Path(storage.__file__).parent


def filled(tmp_path, messages=0):
    store = Store.create(tmp_path / 'Owner.store.db')
    h = make_history()
    for i in range(messages):
        h['data'][1]['list'].append(dict(task=f'질문 {i} ' + '내용 ' * 40, at=AT, targets=[dict(agent='GPT', id=UID, reply=f'답변 {i}')]))
    store.put_history(h)
    return store, h


# ── failed transactions ────────────────────────────────────────────────
@pytest.mark.parametrize('where', ['_flush_sent', '_flush_used', '_write_meta'])
def test_rows_of_a_failed_save_are_written_by_the_next_save(tmp_path, device_store, monkeypatch, where):
    store, h = filled(tmp_path)
    h['data'][1]['list'].append(dict(task='반드시 남아야 하는 질문', at=AT, targets=[dict(agent='GPT', id=UID)]))
    h['data'][0]['name'] = '바뀐 이름'

    def broken(*a, **k):
        raise sqlite3.OperationalError('database or disk is full')
    with monkeypatch.context() as m:
        m.setattr(store, where, broken)
        with pytest.raises(sqlite3.OperationalError):
            store.put_history(h)
    assert store.put_history(h)['messages'] == 1
    store.close()
    assert dump(Store.open(tmp_path / 'Owner.store.db').d['history']) == dump(h)


def test_failed_commit_is_rolled_back_and_the_store_stays_usable(tmp_path, device_store):
    store, h = filled(tmp_path)

    class FailingCommit:
        def __init__(self, conn):
            self.conn, self.armed = conn, True

        def execute(self, sql, *a):
            if sql == 'COMMIT' and self.armed:
                self.armed = False
                raise sqlite3.OperationalError('disk I/O error')
            return self.conn.execute(sql, *a)

        def __getattr__(self, name):
            return getattr(self.conn, name)
    audit = len(store.d['audit'])
    store.conn = FailingCommit(store.conn)
    with pytest.raises(sqlite3.OperationalError):
        store.event('lost')
    assert len(store.d['audit']) == audit
    store.event('kept')
    store.close()
    assert [a[1] for a in Store.open(tmp_path / 'Owner.store.db').d['audit']][-1] == 'kept'


# ── killed process ─────────────────────────────────────────────────────
WRITER = '''
import sys,json,base64
sys.path.insert(0,sys.argv[1])
import secure,storage
keys={k:base64.b64decode(v) for k,v in json.loads(sys.argv[3]).items()}
secure.device=lambda h,create=False:keys[h['account']]
s=storage.Store.open(sys.argv[2])
h=s.d['history'];room=h['data'][1]['list']
while True:
    room.append(dict(task='질문 %d '%len(room)+'가'*2000,at='',targets=[dict(agent='GPT',id='x',reply='나'*2000)]))
    s.put_history(h)
    print(len(room),flush=True)
'''


@pytest.mark.skipif(os.name == 'nt', reason='SIGKILL')
def test_every_acknowledged_save_survives_a_killed_process(tmp_path, device_store):
    store, _ = filled(tmp_path)
    path = store.path
    store.close()
    keyring = json.dumps({k: base64.b64encode(v).decode() for k, v in device_store.items()})
    for wait in (.05, .15, .3, .02, .4):
        child = subprocess.Popen([sys.executable, '-c', WRITER, str(APP), str(path), keyring], stdout=subprocess.PIPE)
        assert child.stdout is not None
        lines = [child.stdout.readline()]
        time.sleep(wait)
        child.send_signal(signal.SIGKILL)
        lines += child.stdout.read().splitlines()
        child.wait()
        acknowledged = int([x for x in lines if x.strip()][-1])
        store = Store.open(path)
        rows = store.d['history']['data'][1]['list']
        assert acknowledged <= len(rows) <= acknowledged + 1
        assert all(m['targets'][0]['reply'] == '나' * 2000 for m in rows[2:])
        store.close()


# ── damaged rows ───────────────────────────────────────────────────────
def test_one_damaged_row_does_not_block_the_rest(tmp_path, device_store):
    store, h = filled(tmp_path, 3)
    path = store.path
    store.conn.execute("UPDATE message SET task=zeroblob(60) WHERE idx=2")
    store.close()
    snapshot_path(path).unlink(missing_ok=True)
    store = open_owner(tmp_path / 'Owner.vault')
    rows = store.d['history']['data'][1]['list']
    assert rows[2]['task'] == DAMAGED and len(rows) == 5
    assert [m['task'] for i, m in enumerate(rows) if i != 2] == [m['task'] for i, m in enumerate(h['data'][1]['list']) if i != 2]
    assert store.recovery == {'lost': 1}
    assert store.conn.execute('SELECT source,length(payload) FROM damaged').fetchall() == [('message.task', 60)]
    store.close()
    assert open_owner(tmp_path / 'Owner.vault').recovery == {}


def test_damaged_row_is_restored_from_the_snapshot(tmp_path, device_store):
    store, h = filled(tmp_path, 3)
    path = store.path
    assert store.snapshot()
    store.conn.execute("UPDATE target SET reply=zeroblob(40) WHERE msg_idx=3")
    store.conn.close()
    store = open_owner(tmp_path / 'Owner.vault')
    assert store.recovery == {'restored': 1} and dump(store.d['history']) == dump(h)
    assert path.exists()


def test_row_with_damaged_key_columns_is_reported_and_refilled(tmp_path, device_store):
    store, h = filled(tmp_path, 3)
    assert store.snapshot()
    store.conn.execute("UPDATE message SET room_key='x' WHERE idx=2")
    store.conn.close()
    store = open_owner(tmp_path / 'Owner.vault')
    assert store.recovery == {'lost': 1, 'restored': 1} and dump(store.d['history']) == dump(h)
    store.close()
    store = open_owner(tmp_path / 'Owner.vault')
    assert store.recovery == {} and dump(store.d['history']) == dump(h)


def test_hole_left_by_a_failed_save_in_1_4_1_is_reported_once(tmp_path, device_store):
    store, h = filled(tmp_path, 3)
    store.conn.execute('DELETE FROM message WHERE idx=2')
    store.conn.execute('DELETE FROM target WHERE msg_idx=2')
    store.conn.close()
    snapshot_path(store.path).unlink(missing_ok=True)
    del h['data'][1]['list'][2]
    store = open_owner(tmp_path / 'Owner.vault')
    assert store.recovery == {'lost': 1} and dump(store.d['history']) == dump(h)
    store.close()
    store = open_owner(tmp_path / 'Owner.vault')
    assert store.recovery == {} and dump(store.d['history']) == dump(h)


# ── damaged files ──────────────────────────────────────────────────────
def test_unreadable_file_is_replaced_from_the_snapshot_and_kept_aside(tmp_path, device_store):
    store, h = filled(tmp_path, 5)
    path = store.path
    assert store.snapshot()
    store.close()
    original = b'\0' * 4096 + path.read_bytes()[4096:]
    path.write_bytes(original)
    store = open_owner(tmp_path / 'Owner.vault')
    assert store.recovery['source'] == 'snapshot' and dump(store.d['history']) == dump(h)
    kept = [p for p in tmp_path.iterdir() if '.damaged-' in p.name and not p.name.endswith(('-wal', '-shm'))]
    assert len(kept) == 1 and kept[0].read_bytes() == original
    assert store.d['audit'][-1][1] == 'store_recovered_from_snapshot'


def test_random_damage_never_yields_wrong_content(tmp_path, device_store):
    store, h = filled(tmp_path, 30)
    path = store.path
    assert store.snapshot()
    store.close()
    good, copy = path.read_bytes(), snapshot_path(path).read_bytes()
    known = {m['task'] for r in h['data'] for m in r['list']} | {DAMAGED}
    rng = random.Random(20261230)
    outcomes = {'intact': 0, 'recovered': 0}
    for _ in range(150):
        raw = bytearray(good)
        kind = rng.choice(['bytes', 'cut', 'page'])
        if kind == 'bytes':
            for _ in range(rng.randint(1, 30)):
                raw[rng.randrange(len(raw))] ^= 1 << rng.randrange(8)
        elif kind == 'cut':
            raw = raw[:rng.randrange(len(raw))]
        else:
            start = rng.randrange(len(raw) // 4096) * 4096
            raw[start:start + 4096] = rng.randbytes(4096)
        for p in tmp_path.iterdir():
            p.unlink()
        path.write_bytes(raw)
        snapshot_path(path).write_bytes(copy)
        store = open_owner(tmp_path / 'Owner.vault')
        rows = [m['task'] for r in store.d['history']['data'] for m in r['list']]
        assert set(rows) <= known
        # 빠진 내용이 있으면 반드시 사용자에게 알린다
        assert not (known - {DAMAGED}) - set(rows) or store.recovery.get('lost') or store.recovery.get('source')
        outcomes['recovered' if store.recovery else 'intact'] += 1
        store.close()
    assert outcomes['recovered'] > 40


def test_damaged_wal_loses_at_most_the_unsynced_tail(tmp_path, device_store):
    store, h = filled(tmp_path, 3)
    path = store.path
    store.conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    before = dump(h)
    h['data'][1]['list'].append(dict(task='WAL에만 있는 질문', at=AT, targets=[]))
    store.put_history(h)
    wal = Path(str(path) + '-wal')
    main, tail = path.read_bytes(), wal.read_bytes()
    store.close()
    for cut in (0, 20, len(tail) // 2, len(tail) - 1, len(tail)):
        for p in tmp_path.iterdir():
            p.unlink()
        path.write_bytes(main)
        wal.write_bytes(tail[:cut])
        opened = open_owner(tmp_path / 'Owner.vault')
        assert dump(opened.d['history']) == (dump(h) if cut == len(tail) else before)
        opened.close()


def test_wrong_or_missing_device_key_never_changes_any_file(tmp_path, device_store):
    store, _ = filled(tmp_path)
    store.snapshot()
    store.close()
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    account = next(iter(device_store))
    key = device_store[account]
    device_store[account] = os.urandom(32)
    with pytest.raises(StorageError, match='KEY_MISMATCH'):
        open_owner(tmp_path / 'Owner.vault')
    del device_store[account]
    with pytest.raises(KeyError):
        open_owner(tmp_path / 'Owner.vault')
    after = {p.name: p.read_bytes() for p in tmp_path.iterdir() if not p.name.endswith(('-wal', '-shm'))}
    assert after == before
    device_store[account] = key
    open_owner(tmp_path / 'Owner.vault').close()


def test_no_recovery_source_leaves_the_file_untouched(tmp_path, device_store):
    path = tmp_path / 'Owner.store.db'
    path.write_bytes(b'not a database' * 500)
    with pytest.raises(StorageError, match='NO_RECOVERY_SOURCE'):
        open_owner(tmp_path / 'Owner.vault')
    assert path.read_bytes() == b'not a database' * 500


# ── data at rest ───────────────────────────────────────────────────────
@pytest.mark.skipif(os.name == 'nt', reason='POSIX 권한')
def test_store_files_are_readable_by_the_owner_only(tmp_path, device_store):
    old = os.umask(0)
    try:
        store, _ = filled(tmp_path)
        store.snapshot()
        modes = {p.name: p.stat().st_mode & 0o777 for p in tmp_path.iterdir()}
    finally:
        os.umask(old)
    assert len(modes) >= 3 and set(modes.values()) == {0o600}


def test_titles_times_and_search_index_reveal_nothing_without_the_key(tmp_path, device_store):
    store, _ = filled(tmp_path)
    blob = raw_database_bytes(store.path)
    assert '연구방'.encode() not in blob and AT.encode() not in blob
    indexed = set(' '.join(r[0] for r in store.conn.execute('SELECT hashes FROM msg_fts')).split())
    fixed = {hashlib.blake2b(p.encode(), digest_size=8, key=b'PpalliFTS1').hexdigest() for p in ('안녕', '반갑', '질문')}
    assert indexed and not indexed & fixed
    assert [r['idx'] for r in store.search('반갑')] == [0]


def as_1_4_1(store):
    """Write the columns and index the way 1.4.1 does."""
    c = store.conn
    for room in store.d['history']['data']:
        rk = store._room_keys[id(room)]
        c.execute('UPDATE room SET name=?,created=? WHERE room_key=?', (room['name'], room['created'], rk))
        for idx, m in enumerate(room['list']):
            c.execute('UPDATE message SET at=? WHERE room_key=? AND idx=?', (m['at'], rk, idx))
            pairs = {w[i:i + 2] for w in storage.TOKEN.findall(m['task'].casefold()) for i in range(len(w) - 1)}
            c.execute('UPDATE msg_fts SET hashes=? WHERE rowid=(SELECT id FROM message WHERE room_key=? AND idx=?)',
                      (' '.join(sorted(hashlib.blake2b(p.encode(), digest_size=8, key=b'PpalliFTS1').hexdigest() for p in pairs)), rk, idx))
    c.execute("DELETE FROM meta WHERE key='index'")
    c.execute('DROP TABLE damaged')


def test_store_written_by_1_4_1_is_upgraded_without_loss(tmp_path, device_store):
    store, h = filled(tmp_path, 4)
    path = store.path
    as_1_4_1(store)
    store.close()
    assert '연구방'.encode() in path.read_bytes()
    state = None
    for _ in range(2):  # 두 번째 실행에서는 바뀌는 것이 없어야 한다
        store = open_owner(tmp_path / 'Owner.vault')
        assert dump(store.d['history']) == dump(h)
        assert [r['idx'] for r in store.search('반갑')] == [0]
        assert '연구방'.encode() not in raw_database_bytes(path) and AT.encode() not in raw_database_bytes(path)
        rows = store.conn.execute('SELECT * FROM message').fetchall()
        assert state in (None, rows)
        state = rows
        store.close()


def test_snapshot_is_complete_and_refreshed_by_age(tmp_path, device_store):
    store, h = filled(tmp_path)
    assert store.snapshot() and store.snapshot(3600) is False
    copy = snapshot_path(store.path)
    os.utime(copy, (time.time() - 7200,) * 2)
    assert store.snapshot(3600) is True
    other = tmp_path / 'copy.store.db'
    other.write_bytes(copy.read_bytes())
    assert dump(Store.open(other).d['history']) == dump(h)


def test_wal_is_shortened_when_it_grows(tmp_path, device_store, monkeypatch):
    store, _ = filled(tmp_path)
    monkeypatch.setattr(storage, 'WAL_LIMIT', 1000)
    wal = Path(str(store.path) + '-wal')
    store.event('x')
    assert wal.stat().st_size > 1000
    store.checkpoint()
    assert wal.stat().st_size == 0


def test_search_does_not_miss_hits_beyond_the_index_limit(tmp_path, device_store, monkeypatch):
    store, _ = filled(tmp_path, 12)
    monkeypatch.setattr(storage, 'FTS_LIMIT', 5)
    assert len(store.search('질문')) == 13
