"""Key lifecycle: rotation with grace, interrupted rotation, revocation, device key change and retirement."""
import json

import pytest
from cryptography.exceptions import InvalidTag

import connectors
import keys
import secure
import storage
from secure import Vault, digest, dump, envelope, new_id, unpack

T0 = 1_800_000_000


@pytest.fixture
def now(monkeypatch):
    box = [T0]
    monkeypatch.setattr(secure, 'timestamp', lambda: box[0])
    return box


@pytest.fixture(params=['vault', 'store'])
def pair(request, tmp_path, device_store, now):
    owner = Vault(tmp_path / 'Owner.vault', new='Owner') if request.param == 'vault' else storage.Store.create(tmp_path / 'Owner.store.db', clock=lambda: now[0])
    agent = Vault(tmp_path / 'GPT.vault', new='GPT')
    owner.d['route'] = dict(type='GitHub', repo='owner/repo', repo_id=1)
    connectors.pair(owner, agent)
    return owner, agent


def ask(owner, text='질문'):
    uid = new_id()
    return uid, envelope(owner, 'GPT', uid, text)


def reload(profile):
    return storage.Store.open(profile.path, clock=secure.timestamp) if isinstance(profile, storage.Store) else Vault(profile.path)


def test_messages_in_flight_survive_rotation_only_during_grace(pair, now, tmp_path):
    owner, agent = pair
    uid, request = ask(owner)
    reply = envelope(agent, 'Owner', uid, '답변', digest(request))
    before = owner.public(), agent.public()
    agent.close()
    assert connectors.rotate_all(owner, tmp_path) == ['GPT']
    agent = Vault(tmp_path / 'GPT.vault')
    assert owner.public() != before[0] and agent.public() != before[1]
    assert owner.d['peers']['GPT'] == agent.public() and agent.d['peers']['Owner'] == owner.public()
    assert unpack(agent, request, uid, 'Owner') == '질문'
    assert unpack(owner, reply, uid, 'GPT', digest(request)) == '답변'
    uid2, fresh = ask(owner, '새 질문')
    assert unpack(agent, fresh, uid2, 'Owner') == '새 질문'
    # 유예가 끝나면 이전 개인키는 메모리와 파일 모두에서 사라지고 이전 암호문은 열리지 않는다
    now[0] += keys.GRACE
    for profile in (owner, agent):
        again = reload(profile)
        assert not again.d.get('retired_keys') and not again.d.get('peer_prev')
    with pytest.raises(ValueError):
        unpack(agent, request, uid, 'Owner')


def test_rotation_without_grace_refuses_old_messages_at_once(pair, tmp_path):
    owner, agent = pair
    uid, request = ask(owner)
    agent.close()
    connectors.rotate_all(owner, tmp_path, grace=0)
    with pytest.raises(ValueError):
        unpack(Vault(tmp_path / 'GPT.vault'), request, uid, 'Owner')


@pytest.mark.parametrize('stop_after', range(1, 5))
def test_rotation_interrupted_at_any_step_is_finished_on_next_start(pair, tmp_path, monkeypatch, stop_after):
    owner, agent = pair
    agent.close()
    calls = [0]

    def crash_after(fn):
        def run(*a, **k):
            fn(*a, **k)
            calls[0] += 1
            if calls[0] == stop_after:
                raise KeyboardInterrupt
        return run
    with monkeypatch.context() as m:
        m.setattr(keys, 'rotate_identity', crash_after(keys.rotate_identity))
        m.setattr(keys, 'replace_peer', crash_after(keys.replace_peer))
        with pytest.raises(KeyboardInterrupt):
            connectors.rotate_all(owner, tmp_path)
    owner = reload(owner)
    connectors.heal(owner, tmp_path)
    agent = Vault(tmp_path / 'GPT.vault')
    assert 'rotating' not in owner.d
    assert owner.d['peers']['GPT'] == agent.public() and agent.d['peers']['Owner'] == owner.public()
    uid, request = ask(owner)
    assert unpack(agent, request, uid, 'Owner') == '질문'


def test_rotation_changes_nothing_when_a_peer_key_is_on_another_computer(pair, tmp_path):
    owner, agent = pair
    before = dump(owner.d['peers']), owner.public()
    (tmp_path / 'GPT.vault').unlink()
    with pytest.raises(ValueError, match='REMOTE_PEER'):
        connectors.rotate_all(owner, tmp_path)
    assert (dump(owner.d['peers']), owner.public()) == before


def test_failed_write_leaves_the_old_key_active(pair, monkeypatch):
    owner, _ = pair
    before = owner.public()

    def broken(*a, **k):
        raise OSError('disk full')
    with monkeypatch.context() as m:
        m.setattr(owner, 'event', broken)
        with pytest.raises(OSError):
            keys.rotate_identity(owner)
    assert owner.public() == before and not owner.d.get('retired_keys')
    assert reload(owner).public() == before


def test_unknown_key_is_never_adopted(pair, tmp_path, device_store):
    owner, _ = pair
    stranger = Vault(tmp_path / 'other.vault', new='GPT')
    stranger.d['peers']['Owner'] = owner.public()
    with pytest.raises(ValueError):
        connectors.pair(owner, stranger)


def test_revoked_peer_is_refused_and_can_return_only_with_a_new_key(pair, now):
    owner, agent = pair
    uid, request = ask(owner)
    owner.d['sent'][uid] = dict(peer='GPT', hash='h', at=T0, state='전송 대기', stage='post', packet=request)
    revoked = agent.public()
    keys.revoke_peer(owner, 'GPT')
    assert owner.d['sent'][uid]['state'].endswith('취소') and 'packet' not in owner.d['sent'][uid]
    with pytest.raises(ValueError, match='REVOKED'):
        owner.trust(revoked)
    assert digest(revoked) in reload(owner).d['revoked']
    connectors.pair(owner, agent)
    assert owner.d['peers']['GPT'] == agent.public() != revoked


def test_device_key_rotation_keeps_content_and_old_backups(pair, device_store):
    owner, _ = pair
    owner.d['history'] = dict(data=[], agents=['GPT'], memo='보존할 내용')
    owner.event('saved')
    backup = owner.backup_bytes()
    old_account = owner.h['account']
    state = {k: dump(v) for k, v in owner.d.items() if k not in ('audit', 'old_devices')}
    old_key = owner.key
    owner.rotate_device()
    assert owner.h['account'] != old_account and not any(old_key)  # 이전 버퍼는 0으로 덮었다
    again = reload(owner)
    assert {k: dump(v) for k, v in again.d.items() if k not in ('audit', 'old_devices')} == state
    copy = owner.path.with_name('backup.vault')
    copy.write_bytes(backup)
    assert Vault(copy).d['history']['memo'] == '보존할 내용'
    # 명시적으로 폐기한 뒤에는 교체 전 백업을 열 수 없고 현재 저장소는 그대로 열린다
    copy.write_bytes(backup)
    assert keys.retire_devices(again) == 1 and old_account not in device_store
    with pytest.raises(KeyError):
        Vault(copy)
    assert reload(again).d['history']['memo'] == '보존할 내용'


def test_device_key_rotation_failure_changes_nothing(pair, device_store, monkeypatch):
    owner, _ = pair
    before, accounts = dict(owner.h), set(device_store)

    def broken(*a, **k):
        raise OSError('disk full')
    with monkeypatch.context() as m:
        if isinstance(owner, storage.Store):
            m.setattr(owner, '_rebuild_index', broken)
        else:
            m.setattr(secure, 'atomic', broken)
        with pytest.raises(OSError):
            owner.rotate_device()
    assert owner.h == before and set(device_store) == accounts
    owner.event('still_works')
    assert reload(owner).d['audit'][-2 if isinstance(owner, Vault) else -1][1] == 'still_works'


def test_old_ciphertext_is_gone_from_the_store_after_device_rotation(tmp_path, device_store):
    store = storage.Store.create(tmp_path / 'Owner.store.db')
    store.put_history(dict(data=[dict(name='방', created='', list=[dict(task='본문', at='', targets=[])])], agents=[]))
    blob = bytes(store.conn.execute('SELECT task FROM message').fetchone()[0])
    store.conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    assert blob in store.path.read_bytes()
    store.rotate_device()
    left = b''.join(p.read_bytes() for p in tmp_path.iterdir() if p.is_file())
    assert blob not in left


def test_closed_profile_holds_no_key(pair):
    owner, agent = pair
    held = agent.key
    agent.close()
    assert not any(held) and agent.d == {}
    with pytest.raises(ValueError, match='CLOSED'):
        agent.event('late')


def test_vault_from_1_4_1_opens_and_new_fields_do_not_change_its_format(tmp_path, device_store):
    vault = Vault(tmp_path / 'GPT.vault', new='GPT')
    assert set(json.loads(vault.path.read_bytes())) == {'header', 'blob'}
    for name in ('retired_keys', 'peer_prev', 'revoked', 'used_at', 'replay_floor', 'old_devices'):
        assert name not in vault.d  # 기능을 쓰기 전에는 1.4.1과 같은 필드만 저장한다
    raw = bytearray(vault.path.read_bytes())
    blob = json.loads(raw)
    data = bytearray(secure.dec(blob['blob']))
    data[-1] ^= 1
    blob['blob'] = secure.enc(bytes(data))
    vault.path.write_bytes(dump(blob))
    with pytest.raises(InvalidTag):
        Vault(vault.path)
