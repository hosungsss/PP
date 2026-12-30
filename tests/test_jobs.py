"""Peer locks, cancellation, deadlines and child process trees."""
import os
import subprocess
import sys
import threading
import time

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import automatic
import exchange
import procs
from automatic import KeyedLocks
from secure import timestamp
from test_automatic import ROUTE, FakeAuto, make_record

posix = pytest.mark.skipif(os.name == 'nt', reason='프로세스 확인에 POSIX 신호를 쓴다')


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        with open(f'/proc/{pid}/stat') as f:
            return f.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except OSError:
        return True


# ── locks ──────────────────────────────────────────────────────────────
def test_group_of_locks_is_all_or_nothing():
    locks = KeyedLocks()
    assert locks.acquire('b')
    assert locks.acquire_all(['a', 'b', 'c']) is False
    assert locks.keys() == {'b'}
    locks.release('b')
    assert locks.acquire_all(['a', 'b', 'c']) and locks.keys() == {'a', 'b', 'c'}
    assert locks.acquire_all([]) is False


@settings(max_examples=200, deadline=None)
@given(st.lists(st.tuples(st.booleans(), st.sets(st.sampled_from('abcde'), min_size=1, max_size=4)), max_size=40))
def test_locks_match_a_simple_model(steps):
    locks, model = KeyedLocks(), set()
    for take, keys in steps:
        if take:
            assert locks.acquire_all(keys) is (not keys & model)
            if not keys & model:
                model |= keys
        else:
            for k in keys:
                locks.release(k)
            model -= keys
        assert locks.keys() == model and len(locks) == len(model)


def test_overlapping_groups_from_many_threads_never_deadlock_or_overlap():
    locks, inside, errors, done = KeyedLocks(), set(), [], []
    guard = threading.Lock()

    def worker(seed):
        order = ['a', 'b', 'c', 'd']
        for n in range(150):
            keys = {order[(seed + n) % 4], order[(seed * 3 + n) % 4]}
            while not locks.acquire_all(keys):
                time.sleep(0)
            with guard:
                if inside & keys:
                    errors.append(keys)
                inside.update(keys)
            with guard:
                inside.difference_update(keys)
            for k in keys:
                locks.release(k)
        done.append(seed)
    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(done) == 8 and not errors and not locks.busy()


# ── child processes ────────────────────────────────────────────────────
TREE = "import subprocess,sys,time;p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);open(sys.argv[1],'w').write(str(p.pid));time.sleep(60)"


@posix
@pytest.mark.parametrize('how', ['timeout', 'cancel'])
def test_timeout_and_cancel_stop_the_whole_process_tree(tmp_path, how):
    note = tmp_path / 'pid'
    args = [sys.executable, '-c', TREE, str(note)]
    start = time.monotonic()
    if how == 'timeout':
        with pytest.raises(subprocess.TimeoutExpired):
            procs.run(args, stdout=procs.PIPE, timeout=2)
    else:
        token = procs.Token()
        threading.Timer(2, token.cancel).start()
        with procs.scope(token), pytest.raises(procs.Cancelled):
            procs.run(args, stdout=procs.PIPE, timeout=50)
    assert time.monotonic() - start < 15
    child = int(note.read_text())
    for _ in range(50):
        if not alive(child):
            break
        time.sleep(.1)
    assert not alive(child)


def test_run_matches_subprocess_for_normal_use():
    code = "import sys;d=sys.stdin.buffer.read();sys.stdout.buffer.write(d[::-1]);sys.exit(int(len(d)==3))"
    big = os.urandom(300000)
    with procs.scope(procs.Token(60)):
        assert procs.run([sys.executable, '-c', code], input=big, stdout=procs.PIPE, timeout=30, check=True).stdout == big[::-1]
        with pytest.raises(subprocess.CalledProcessError) as caught:
            procs.run([sys.executable, '-c', code], input=b'abc', stdout=procs.PIPE, timeout=30, check=True)
    assert caught.value.returncode == 1


def test_deadline_is_checked_before_a_new_process_starts():
    with procs.scope(procs.Token(0)), pytest.raises(procs.Cancelled):
        procs.run([sys.executable, '-c', 'raise SystemExit(9)'], timeout=5)


def test_cancellation_is_not_turned_into_a_connection_error(monkeypatch):
    # gh_api는 모든 Exception을 LinkError로 바꾼다. 취소가 그 경로에서 재시도 대상이 되면 안 된다.
    monkeypatch.setattr(exchange, 'binary', lambda name: sys.executable)
    token = procs.Token()
    token.cancel()
    with procs.scope(token), pytest.raises(procs.Cancelled):
        exchange.gh_api('repos/owner/repo')


# ── scheduling ─────────────────────────────────────────────────────────
def one_request(**extra):
    records = {'u1': make_record('피클', timestamp(), **extra)}
    return records, [{'list': [{'targets': [{'agent': '피클', 'id': 'u1'}]}]}]


def test_turning_a_peer_off_cancels_its_running_answer():
    records, rooms = one_request(stage='adapter', state='답변 처리 중', provider='sha')
    auto = FakeAuto(ROUTE, records, rooms, prefs={'피클': False}, adapters={'피클': {'sha': 'sha'}})
    token = procs.Token()
    auto.locks.acquire(('peer', '피클'), token)
    auto.pump()
    assert token.cancelled and auto.locks.busy(('peer', '피클'))  # 잠금은 작업이 끝날 때 스스로 푼다


def test_cancelled_answer_is_stopped_and_not_retried(monkeypatch):
    records, rooms = one_request(stage='adapter', provider='sha')
    auto = FakeAuto(ROUTE, records, rooms, prefs={'피클': True}, adapters={'피클': {'sha': 'sha'}})
    auto.pump()
    monkeypatch.setattr(automatic, 'answer', lambda *a: (_ for _ in ()).throw(procs.Cancelled()))
    _, work, finish = auto.jobs[0]
    finish(work())
    assert records['u1']['stage'] is None and records['u1']['state'].startswith('자동 응답 중단')


def test_clock_set_back_does_not_strand_a_queued_request():
    records, rooms = one_request(due=timestamp() + 86400 * 3)
    auto = FakeAuto(ROUTE, records, rooms, prefs={'피클': True})
    auto.pump()
    assert len(auto.jobs) == 1


def test_short_cancel_window_is_still_respected():
    records, rooms = one_request(due=timestamp() + 5)
    auto = FakeAuto(ROUTE, records, rooms, prefs={'피클': True})
    auto.pump()
    assert auto.jobs == []


def test_job_deadline_leaves_room_for_the_longest_cli_call():
    # CLI 150초 + 로그인 확인 15초 + 저장소 호출(각 25초) 여러 번
    assert automatic.JOB_LIMIT >= 150 + 15 + 4 * 25
