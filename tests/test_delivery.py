"""File atomicity, replay window, clock differences, envelope fuzzing and isolation of damaged replies."""
import copy
import json
import os
import threading

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import mailbox9
import quarantine
import relay
import secure
from exchange import LinkError
from secure import Vault, digest, envelope, new_id, unpack
from test_transports import MemoryExchange, make_pair

T0 = 1_800_000_000


@pytest.fixture
def now(monkeypatch):
    box = [T0]
    for module in (secure, relay, mailbox9):
        monkeypatch.setattr(module, 'timestamp', lambda: box[0])
    return box


# ── files ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize('step', ['fsync', 'replace'])
@pytest.mark.parametrize('write', [secure.atomic, secure.create])
def test_failed_write_keeps_the_old_file_and_leaves_no_debris(tmp_path, monkeypatch, step, write):
    path = tmp_path / 'data.json'
    if write is secure.atomic:
        path.write_bytes(b'old')

    def broken(*a, **k):
        raise OSError(28, 'No space left on device')
    with monkeypatch.context() as m:
        m.setattr(os, 'fsync' if step == 'fsync' else 'replace', broken)
        if step == 'replace' and write is secure.create:
            m.setattr(os, 'link', broken)
            m.setattr(os, 'rename', broken)
            m.setattr(os, 'fsync', lambda fd: broken() if path.exists() else None)  # 하드링크 대체 경로에서도 중간에 실패
        with pytest.raises(OSError):
            write(path, b'new')
    assert [p.name for p in tmp_path.iterdir()] == (['data.json'] if write is secure.atomic else [])
    if write is secure.atomic:
        assert path.read_bytes() == b'old'


def test_create_is_exclusive_and_readers_never_see_a_part(tmp_path):
    path, payloads = tmp_path / 'one.json', [bytes([i]) * 200000 for i in range(1, 9)]
    seen, wins, stop = set(), [], threading.Event()

    def reader():
        while not stop.is_set():
            try:
                seen.add(path.read_bytes())
            except OSError:  # 아직 없거나 Windows에서 이름이 바뀌는 순간
                pass

    def writer(raw):
        try:
            secure.create(path, raw)
            wins.append(raw)
        except (FileExistsError, PermissionError):
            pass
    watch = threading.Thread(target=reader)
    watch.start()
    threads = [threading.Thread(target=writer, args=(p,)) for p in payloads]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    seen.add(path.read_bytes())
    stop.set()
    watch.join()
    assert len(wins) == 1 and seen == {wins[0]}
    assert os.listdir(tmp_path) == ['one.json']


# ── time window and replay ─────────────────────────────────────────────
@pytest.mark.parametrize('age, error', [(-301, 'CLOCK'), (-300, None), (-61, None), (0, None), (86399, None), (86400, 'EXPIRED')])
def test_accepted_time_window_boundaries(tmp_path, device_store, now, age, error):
    owner, peer, _ = make_pair(tmp_path)
    uid = new_id()
    request = envelope(owner, '피클', uid, '질문')
    now[0] = T0 + age
    if error:
        with pytest.raises(ValueError, match=error):
            unpack(peer, request, uid, 'Owner')
    else:
        assert unpack(peer, request, uid, 'Owner') == '질문'


def test_replay_is_refused_after_ids_are_forgotten_and_the_clock_goes_back(tmp_path, device_store, now):
    owner, peer, _ = make_pair(tmp_path)
    uid = new_id()
    request = envelope(owner, '피클', uid, '질문')
    unpack(peer, request, uid, 'Owner')
    peer.d['used'][uid] = {'written': True}
    secure.handled(peer, request)
    peer.event('done')
    now[0] = T0 + secure.REPLAY_KEEP + 1
    peer = Vault(peer.path)
    assert uid not in peer.d['used'] and peer.d['replay_floor'] == T0
    now[0] = T0 + 10  # 시계가 되돌아가 서명 시각만 보면 유효한 상황
    with pytest.raises(ValueError, match='REPLAY'):
        unpack(peer, request, uid, 'Owner')
    now[0] = T0 + 20
    later = new_id()
    assert unpack(peer, envelope(owner, '피클', later, '새 질문'), later, 'Owner') == '새 질문'


def test_ids_without_a_recorded_time_from_1_4_1_are_never_forgotten(tmp_path, device_store, now):
    _, peer, _ = make_pair(tmp_path)
    old = new_id()
    peer.d['used'][old] = {'written': True}
    peer.event('x')
    now[0] += 400 * 86400
    assert old in Vault(peer.path).d['used']


# ── envelope fuzzing ───────────────────────────────────────────────────
junk = st.none() | st.booleans() | st.integers() | st.text(max_size=20) | st.lists(st.integers(), max_size=3) | st.dictionaries(st.text(max_size=3), st.integers(), max_size=2)


@settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(data=st.data())
def test_no_altered_envelope_is_accepted(tmp_path_factory, device_store, data):
    owner, peer, _ = make_pair(tmp_path_factory.mktemp('p'))
    uid = new_id()
    good = envelope(owner, '피클', uid, '질문')
    bad = copy.deepcopy(good)
    where = data.draw(st.sampled_from(['id', 'sig', 'packet', 'c', 'v', 'src', 'dst', 'at', 'parent', 'wrapped', 'kind', 'extra', 'drop']))
    target = bad if where in ('id', 'sig', 'packet') else bad['packet'] if where == 'c' else bad['packet']['h']
    if where == 'drop':
        del target[data.draw(st.sampled_from(sorted(target)))]
    elif where in ('sig', 'c', 'wrapped') and data.draw(st.booleans()):
        raw = bytearray(secure.dec(target[where]))
        raw[data.draw(st.integers(0, len(raw) - 1))] ^= 1 << data.draw(st.integers(0, 7))
        target[where] = secure.enc(bytes(raw))
    else:
        target[where] = data.draw(junk)
    if bad == good:
        return
    with pytest.raises(Exception) as caught:
        unpack(peer, bad, uid, 'Owner')
    assert quarantine.reason(caught.value) in quarantine.LABELS


# ── isolation of damaged replies ───────────────────────────────────────
def waiting(owner, peer, exchange, count):
    ids = []
    for _ in range(count):
        uid = new_id()
        request = envelope(owner, '피클', uid, '질문')
        owner.d['sent'][uid] = dict(peer='피클', hash=digest(request), at=T0, state='기록 완료')
        exchange.items['outbox'][uid] = envelope(peer, 'Owner', uid, '답변', digest(request))
        ids.append(uid)
    return ids


class CountingExchange(MemoryExchange):
    def __init__(self, spec):
        super().__init__(spec)
        self.reads = []

    def read(self, side, uid, at=None):
        self.reads.append(uid)
        value = self.items[side][uid]
        if isinstance(value, Exception):
            raise value
        return json.loads(value) if isinstance(value, bytes) else value


def test_damaged_replies_are_held_back_and_good_ones_still_arrive(tmp_path, device_store, now):
    owner, peer, spec = make_pair(tmp_path)
    box = CountingExchange(spec)
    broken, forged, offline, good = ids = waiting(owner, peer, box, 4)
    valid = box.items['outbox'][broken]
    box.items['outbox'][broken] = secure.dump(valid)[:100]  # 쓰다 만 파일
    box.items['outbox'][forged] = dict(box.items['outbox'][forged], sig=valid['sig'])
    box.items['outbox'][offline] = LinkError('네트워크')
    assert [r['id'] for r in relay.dispatch(owner, box, '/scan', dict(ids=ids))] == [good]
    held = owner.d['quarantine']
    assert {u: held[u]['reason'] for u in held} == {broken: 'FORMAT', forged: 'SIGNATURE'}
    assert quarantine.summary(owner.d) == '2건 (서명 불일치, 형식 오류)'
    # 격리 중에는 내려받지 않고, 네트워크 오류는 바로 다시 시도한다
    box.reads.clear()
    relay.dispatch(owner, box, '/scan', dict(ids=ids))
    assert box.reads == [offline]
    # 파일이 정상으로 바뀌면 대기 뒤 자동으로 받아들인다
    box.items['outbox'][broken] = valid
    now[0] += quarantine.FIRST_WAIT
    assert broken in [r['id'] for r in relay.dispatch(owner, box, '/scan', dict(ids=ids))]
    assert broken not in owner.d['quarantine'] and owner.d['quarantine'][forged]['count'] == 2


def test_back_off_grows_to_an_hour_and_survives_clock_changes():
    d, waits, now = {}, [], T0
    for _ in range(9):
        quarantine.hold(d, 'u', 'FORMAT', now)
        waits.append(d['quarantine']['u']['next'] - now)
        assert not quarantine.due(d, 'u', now)
        now = d['quarantine']['u']['next']
        assert quarantine.due(d, 'u', now)
    assert waits == [60, 120, 240, 480, 960, 1920, 3600, 3600, 3600]
    assert quarantine.due(d, 'u', T0 - 86400)
    for i in range(quarantine.LIMIT + 50):
        quarantine.hold(d, str(i), 'FORMAT', now + i)
    assert len(d['quarantine']) == quarantine.LIMIT


def test_plaintext_mailbox_holds_changed_questions(tmp_path, device_store, now, monkeypatch):
    owner, _, spec = make_pair(tmp_path)
    box = MemoryExchange(spec)
    ids = [new_id(), new_id()]
    bodies = {}
    for uid in ids:
        r = dict(id=uid, agent='피클')
        mailbox9.reserve(owner, dict(task='질문'), r)
        bodies[uid] = owner.d['sent'][uid]['packet'] + '답변입니다\n'
    bodies[ids[0]] = bodies[ids[0]].replace('질문', '바뀐 질문')
    reads = []
    monkeypatch.setattr(mailbox9, 'read', lambda url: reads.append(url) or bodies[url.rsplit('/', 1)[1][:-4]])
    assert [x['id'] for x in mailbox9.scan(box, owner.d, ids)] == [ids[1]]
    assert owner.d['invalid_mail'] == [ids[0]] and ids[0] in owner.d['quarantine']
    reads.clear()
    mailbox9.scan(box, owner.d, [ids[0]])
    assert reads == []
