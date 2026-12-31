"""Outbox scheduling, per-peer locks, adapter invocation and reply screening tests (headless)."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import automatic
import secure
from automatic import KeyedLocks, Auto, invoke, put
from secure import new_id, timestamp


class FakeStatus:
    def __init__(self):
        self.value = ''

    def set(self, v):
        self.value = v


class FakeAuto(Auto):
    """Auto without tkinter: records which jobs pump() would start instead of running them."""

    def __init__(self, route, records, rooms, prefs, adapters=None, max_concurrent=4):
        self.h = {'delivery': prefs, 'providers': adapters or {}, 'paused120': False}
        self.prefs = prefs
        self.mail = {}
        self.adapters = adapters or {}
        self.locks = KeyedLocks()
        self.max_concurrent = max_concurrent
        self.rooms = rooms
        self.v = SimpleNamespace(d={'route': route, 'sent': records, 'used': {}}, event=lambda *a: None, path=Path('.'))
        self.status = FakeStatus()
        self.delay = 5
        self.nextscan = 10 ** 9
        self.root = SimpleNamespace(after=lambda *a: None)
        self.tray = None
        self.saves = 0
        self.jobs = []
        self.live_counts = {}
        self.scans = 0

    def save(self):
        self.saves += 1

    def repaint(self):
        pass

    def scan(self, silent=False):
        self.scans += 1

    def job(self, fn, ok, key=None):
        if not self.locks.acquire(key):
            return False
        self.jobs.append((key, fn, ok))
        return True


def make_record(peer, at, **extra):
    rec = dict(peer=peer, hash='h', at=at, state='전송 대기', packet=dict(id='p'), auto_post=True, stage='post', tries=0, due=0)
    rec.update(extra)
    return rec


ROUTE = {'type': 'GitHub', 'repo': 'owner/repo', 'repo_id': 1}


def test_keyed_locks_allow_different_peers_and_block_same_peer():
    locks = KeyedLocks()
    assert locks.acquire(('peer', '피클')) is True
    assert locks.acquire(('peer', '피클')) is False
    assert locks.acquire(('peer', '뮤즈')) is True
    assert len(locks) == 2 and locks.busy() is True
    assert locks.busy(('peer', '피클')) and not locks.busy(('peer', 'Gemini'))
    locks.release(('peer', '피클'))
    assert locks.busy(('peer', '피클')) is False and len(locks) == 1
    assert locks.keys() == {('peer', '뮤즈')}
    locks.release(('peer', '뮤즈'))
    assert locks.busy() is False


def test_pump_starts_group_sends_concurrently_per_peer():
    now = timestamp()
    records = {'u1': make_record('피클', now), 'u2': make_record('뮤즈', now), 'u3': make_record('피클', now)}
    rooms = [{'list': [{'targets': [{'agent': '피클', 'id': 'u1'}]},
                       {'targets': [{'agent': '뮤즈', 'id': 'u2'}]},
                       {'targets': [{'agent': '피클', 'id': 'u3'}]}]}]
    auto = FakeAuto(ROUTE, records, rooms, prefs={'피클': True, '뮤즈': True})
    auto.pump()
    # 같은 주기에 서로 다른 상대 2건이 동시에 시작되고, 같은 상대의 두 번째 건은 기다린다
    assert [k for k, _, _ in auto.jobs] == [('peer', '피클'), ('peer', '뮤즈')]
    assert records['u1']['state'] == '전송 중' and records['u1']['tries'] == 1
    assert records['u2']['state'] == '전송 중' and records['u2']['tries'] == 1
    assert records['u3']['state'] == '전송 대기' and records['u3']['tries'] == 0 and records['u3']['stage'] == 'post'
    # 첫 상대 작업이 끝나(잠금 해제) 다음 대기 건이 시작된다
    records['u1'].update(stage=None, state='기록 완료')
    auto.locks.release(('peer', '피클'))
    auto.pump()
    assert auto.jobs[-1][0] == ('peer', '피클')
    assert records['u3']['state'] == '전송 중'
    assert len(auto.jobs) == 3


def test_pump_respects_max_concurrent():
    now = timestamp()
    records = {'u1': make_record('피클', now), 'u2': make_record('뮤즈', now)}
    rooms = [{'list': [{'targets': [{'agent': '피클', 'id': 'u1'}]}, {'targets': [{'agent': '뮤즈', 'id': 'u2'}]}]}]
    auto = FakeAuto(ROUTE, records, rooms, prefs={'피클': True, '뮤즈': True}, max_concurrent=1)
    auto.pump()
    assert len(auto.jobs) == 1
    assert records['u2']['state'] == '전송 대기'


def test_pump_cancels_revoked_auto_post_and_expired_records():
    now = timestamp()
    records = {'u1': make_record('피클', now), 'u2': make_record('뮤즈', now - 90000), 'u3': make_record('피클', now)}
    rooms = [{'list': [{'targets': [{'agent': '피클', 'id': 'u1'}]},
                       {'targets': [{'agent': '뮤즈', 'id': 'u2'}]},
                       {'targets': [{'agent': '피클', 'id': 'u3'}]}]}]
    auto = FakeAuto(ROUTE, records, rooms, prefs={'피클': False, '뮤즈': True})
    auto.pump()
    assert auto.jobs == []
    assert records['u1']['state'] == '자동 전송 취소' and records['u1']['stage'] is None and 'packet' not in records['u1']
    assert records['u2']['state'] == '만료' and records['u2']['stage'] is None
    assert records['u3']['state'] == '자동 전송 취소'


def test_pump_stops_adapter_job_when_binding_or_prefs_changed():
    now = timestamp()
    records = {'u1': make_record('피클', now, stage='adapter', provider='old-sha')}
    rooms = [{'list': [{'targets': [{'agent': '피클', 'id': 'u1'}]}]}]
    adapters = {'피클': {'path': 'C:/x/adapter.exe', 'sha': 'new-sha'}}
    auto = FakeAuto(ROUTE, records, rooms, prefs={'피클': True}, adapters=adapters)
    auto.pump()
    assert auto.jobs == []
    assert records['u1']['state'] == '연결 설정 변경 · 중단' and records['u1']['stage'] is None


def test_put_reuses_identical_file_and_rejects_conflict():
    uid = new_id()
    pkt = dict(id=uid, packet=dict(h=dict(v=3), c='c'), sig='s')

    class FakeExchange:
        remote = False

        def __init__(self):
            self.writes = 0

        def names(self, side):
            return {uid}

        def read(self, side, u, at=None):
            assert u == uid
            return pkt

        def write(self, *a, **k):
            self.writes += 1

    e = FakeExchange()
    put(e, 'inbox', pkt, check=True)  # 이미 같은 내용 → 다시 쓰지 않는다
    assert e.writes == 0
    with pytest.raises(ValueError, match='CONFLICT'):
        put(e, 'inbox', dict(pkt, sig='different'), check=True)
    assert e.writes == 0
    put(e, 'inbox', pkt, check=False)
    assert e.writes == 1


def test_invoke_masks_high_risk_reply_and_keeps_contact_details(tmp_path, monkeypatch):
    exe = tmp_path / 'adapter.exe'
    exe.write_bytes(b'dummy')
    exe.chmod(0o700)
    monkeypatch.setattr(automatic, 'fingerprint', lambda p: 'sha256-ok')
    uid = new_id()
    answer = '담당자 user@example.com · 주민 900101-1234567 · 전화 010-1234-5678'
    out = json.dumps(dict(agent='피클', request_id=uid, answer=answer)).encode()
    monkeypatch.setattr(automatic.subprocess, 'run', lambda *a, **k: SimpleNamespace(stdout=out))
    result = invoke({'path': str(exe), 'sha': 'sha256-ok'}, '피클', uid, '질문')
    assert isinstance(result, secure.Screened)
    assert 'user@example.com' in result and '010-1234-5678' in result
    assert '900101-1234567' not in result and '[가림]' in result
    assert result.flags == dict(high=['RESIDENT_ID'], caution=['EMAIL', 'PHONE'], review=False)


def test_invoke_rejects_changed_adapter(tmp_path, monkeypatch):
    exe = tmp_path / 'adapter.exe'
    exe.write_bytes(b'dummy')
    exe.chmod(0o700)
    monkeypatch.setattr(automatic, 'fingerprint', lambda p: 'changed')
    with pytest.raises(ValueError):
        invoke({'path': str(exe), 'sha': 'sha256-ok'}, '피클', new_id(), '질문')


def test_invoke_routes_cli_bindings_through_sessions(monkeypatch):
    captured = {}

    def fake_run(binding, name, text):
        captured.update(binding=binding, name=name, text=text)
        return secure.review_reply('CLI 답변 a@b.com')

    import sessions
    monkeypatch.setattr(sessions, 'run', fake_run)
    binding = {'path': '/usr/bin/claude', 'sha': 's', 'cli': 'Claude'}
    result = invoke(binding, 'Claude', new_id(), '질문 본문')
    assert captured == dict(binding=binding, name='Claude', text='질문 본문')
    assert result == 'CLI 답변 a@b.com' and result.flags['caution'] == ['EMAIL']


@pytest.mark.parametrize("reason,stage", [("로그인", "failed"), ("용량", "failed"), ("네트워크", "post")])
def test_recovery(monkeypatch,reason,stage):
    uid=new_id()
    rec=make_record("Peer",timestamp())
    app=FakeAuto(ROUTE,{uid:rec},[dict(list=[dict(targets=[dict(id=uid)])])],{"Peer":True})
    def fail(*args):
        raise automatic.LinkError(reason)
    monkeypatch.setattr(automatic,"Exchange",fail)
    app.pump()
    _,work,finish=app.jobs[0]
    finish(work())
    assert rec["stage"]==stage and rec["tries"]==1 and rec["packet"]
    assert app.status.value


def test_late_worker_does_not_replace_received_reply():
    uid = new_id()
    rec = make_record("Peer", timestamp())
    target = dict(id=uid)
    app = FakeAuto(ROUTE, {uid: rec}, [dict(list=[dict(targets=[target])])], {"Peer": True})
    app.pump()
    _, _, finish = app.jobs[0]
    app.live_counts[uid] = 7
    app.v.d["used"][uid] = dict(reply="확인")
    rec.update(state="회신 도착", stage=None)
    finish("네트워크")
    assert uid not in app.live_counts
    assert rec["state"] == "회신 도착" and rec["stage"] is None
    assert app.v.d["used"][uid]["reply"] == "확인"


@pytest.mark.parametrize("defer", [True, False])
def test_reserve_event_boundary(monkeypatch, defer):
    app = FakeAuto(ROUTE, {}, [], {"Peer": True})
    app.v.d["peers"] = {"Peer": {}}
    events = []
    app.v.event = lambda action, uid: events.append((action, uid))
    monkeypatch.setattr(automatic, "envelope", lambda *args: {"data": "sample"})
    uid = new_id()
    app.reserve(dict(task="질문"), dict(id=uid, agent="Peer"), defer=defer)
    assert app.v.d["sent"][uid]["stage"] == "post"
    assert events == ([] if defer else [("queued", uid)])


@pytest.mark.parametrize('tamper',[True,False])
def test_signed_fast_result_without_scanning(tmp_path,device_store,tamper):
    owner=secure.Vault(tmp_path/'Owner.vault',new='Owner')
    peer=secure.Vault(tmp_path/'GPT.vault',new='GPT')
    owner.trust(peer.public())
    peer.trust(owner.public())
    uid=new_id()
    parent=secure.digest('request')
    packet=secure.envelope(peer,'Owner',uid,'fast reply',parent)
    if tamper:packet['sig']='invalid'
    records={uid:make_record('GPT',timestamp(),hash=parent,stage='adapter',provider='sha')}
    rooms=[{'list':[{'targets':[dict(agent='GPT',id=uid)]}]}]
    auto=FakeAuto(ROUTE,records,rooms,{'GPT':True},{'GPT':dict(sha='sha')})
    auto.v=owner
    owner.d.update(route=ROUTE,sent=records)
    delivered=[]
    auto.apply_replies=lambda:delivered.append(uid)
    auto.pump()
    auto.jobs[0][2](packet)
    assert auto.scans==0
    if tamper:assert not delivered and uid not in owner.d['used']
    else:assert delivered==[uid] and owner.d['used'][uid]['reply']=='fast reply'
