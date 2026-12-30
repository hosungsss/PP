"""SQLite WAL storage engine tests: incremental writes, encryption at rest, search, TTL, migration."""
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.exceptions import InvalidTag

import storage
from secure import Vault, dump, new_id

AT = '2026-12-30T01:00:00+00:00'
UID = '11111111-1111-4111-8111-111111111111'


def make_history():
    return dict(
        data=[
            dict(name='첫 대화', created=AT, recipients=['피클', '뮤즈'], draft='', list=[]),
            dict(name='연구방', created=AT, recipients=['GPT'], draft='초안 메모', pinned=True, sky='mint', list=[
                dict(task='안녕하세요 반갑습니다', at=AT, targets=[
                    dict(agent='GPT', id=UID, reply='안녕하세요! 메일은 help@example.com 입니다', source='등록 키 서명 확인',
                         time=AT, unread=True, liked=True,
                         warn=dict(caution=['EMAIL'])),
                ]),
                dict(task='두 번째 질문 alpha', at=AT, targets=[
                    dict(agent='GPT', id='22222222-2222-4222-8222-222222222222'),
                ]),
            ]),
        ],
        agents=['피클', '뮤즈', 'Gemini', 'Claude', 'GPT'],
        profileName='나',
        studio_notes=[dict(title='노트', body='연구 노트 본문', room='연구방', at='2026-12-30 10:00')],
        delivery={'피클': True},
        sound=dict(enabled=True, level=65),
        night132=False,
    )


def raw_database_bytes(db):
    out = db.read_bytes()
    for suffix in ('-wal', '-shm'):
        p = Path(str(db) + suffix)
        if p.exists():
            out += p.read_bytes()
    return out


def test_create_save_reload_roundtrip(device_store, tmp_path):
    db = tmp_path / 'Owner.store.db'
    store = storage.Store.create(db, new='Owner')
    assert db.exists() and store.d['name'] == 'Owner' and store.d['history'] is None
    assert store.d['audit'][-1][1:] == ['created', '']
    store.d['route'] = dict(type='GitHub', repo='owner/repo', repo_id=7)
    h = make_history()
    stats = store.put_history(h)
    assert stats['rooms'] == 2 and stats['messages'] == 2 and stats['targets'] == 2
    store.d['sent'][UID] = dict(peer='GPT', hash='abc', at=int(time.time()), state='기록 완료', tries=0,
                                packet=dict(id=UID, packet=dict(h=dict(v=3), c='cipher'), sig='sig'))
    store.d['used'][UID] = dict(id=UID, agent='GPT', reply='안녕하세요! 메일은 help@example.com 입니다', version=1,
                                received=int(time.time()), warn=dict(caution=['EMAIL']))
    store.d['used']['legacy-flag'] = True
    store.event('verified_reply', UID)
    expected = dump(store.d)
    store.close()
    reopened = storage.Store.open(db)
    try:
        assert dump(reopened.d) == expected
        assert reopened.d['history']['data'][1]['list'][0]['targets'][0]['reply'].endswith('help@example.com 입니다')
        assert reopened.d['used']['legacy-flag'] is True
    finally:
        reopened.close()


def test_incremental_writes_touch_only_changed_rows(device_store, tmp_path):
    store = storage.Store.create(tmp_path / 'Owner.store.db')
    h = make_history()
    store.put_history(h)
    # 변경 없음
    stats = store.put_history(h)
    assert (stats['rooms'], stats['messages'], stats['targets'], stats['meta']) == (0, 0, 0, 0)
    # 0.9초 자동 저장처럼 초안만 바뀐 경우: 방 1행만 다시 쓴다
    h['data'][1]['draft'] = '초안 메모 수정'
    stats = store.put_history(h)
    assert (stats['rooms'], stats['messages'], stats['targets']) == (1, 0, 0)
    # 새 메시지 1건
    h['data'][1]['list'].append(dict(task='세 번째', at=AT, targets=[dict(agent='GPT', id='33333333-3333-4333-8333-333333333333')]))
    stats = store.put_history(h)
    assert (stats['rooms'], stats['messages'], stats['targets']) == (0, 1, 1)
    # 회신 1건 도착: 대상 1행 + FTS 재색인만
    h['data'][1]['list'][-1]['targets'][0].update(reply='회신 도착', source='등록 키 서명 확인', time=AT, unread=True)
    stats = store.put_history(h)
    assert (stats['rooms'], stats['messages'], stats['targets']) == (0, 0, 1)
    assert stats['indexed'] == 1
    # 방 삭제
    h['data'].pop(0)
    stats = store.put_history(h)
    assert stats['deleted'] >= 1
    assert len(store.search('반갑')) == 1
    store.close()


def test_bodies_are_encrypted_at_rest(device_store, tmp_path):
    db = tmp_path / 'Owner.store.db'
    store = storage.Store.create(db)
    markers = ['비밀표식가나다', '답변표식라마바', '초안표식사아자', '노트본문표식차카타']
    h = make_history()
    h['data'][1]['draft'] = markers[2]
    h['data'][1]['list'][0]['task'] = markers[0]
    h['data'][1]['list'][0]['targets'][0]['reply'] = markers[1]
    h['studio_notes'][0]['body'] = markers[3]
    store.put_history(h)
    store.d['sent'][UID] = dict(peer='GPT', at=int(time.time()), state='기록 완료', hash='hash표식')
    store.event('queued', UID)
    blob = raw_database_bytes(db)
    for marker in markers:
        assert marker.encode('utf8') not in blob
    assert b'help@example.com' not in blob
    store.close()


def test_ciphertext_is_bound_to_its_row_and_column(device_store, tmp_path):
    db = tmp_path / 'Owner.store.db'
    store = storage.Store.create(db)
    h = make_history()
    h['data'][1]['list'][0]['targets'].append(dict(agent='뮤즈', id='44444444-4444-4444-8444-444444444444', reply='두 번째 답변'))
    store.put_history(h)
    store.close()
    conn = sqlite3.connect(db)
    rows = conn.execute('SELECT room_key,msg_idx,pos,reply FROM target WHERE msg_idx=0 ORDER BY pos').fetchall()
    assert len(rows) == 2
    (rk, idx, p0, r0), (_, _, p1, r1) = rows
    # 행 사이에 암호문을 맞바꾸면 AAD가 달라 복호화가 거부된다
    conn.execute('UPDATE target SET reply=? WHERE room_key=? AND msg_idx=? AND pos=?', (r1, rk, idx, p0))
    conn.commit()
    conn.close()
    with pytest.raises(InvalidTag):
        storage.Store.open(db)
    # 원래 값으로 되돌리면 다시 열린다
    conn = sqlite3.connect(db)
    conn.execute('UPDATE target SET reply=? WHERE room_key=? AND msg_idx=? AND pos=?', (r0, rk, idx, p0))
    conn.commit()
    conn.close()
    reopened = storage.Store.open(db)
    assert len(reopened.d['history']['data'][1]['list'][0]['targets']) == 2
    reopened.close()


def test_history_larger_than_legacy_7_5mb_cap(device_store, tmp_path):
    store = storage.Store.create(tmp_path / 'Owner.store.db')
    big_reply = '가나다라마바사아자차' * 5000  # 50,000자
    rooms = []
    for i in range(160):
        rooms.append(dict(task=f'질문 {i}', at=AT, targets=[dict(agent='GPT', id=f'{i:08d}-1111-4111-8111-111111111111',
                                                                   reply=big_reply, source='등록 키 서명 확인', time=AT)]))
    h = dict(data=[dict(name='대용량', created=AT, recipients=['GPT'], draft='', list=rooms)], agents=['GPT'])
    stats = store.put_history(h)
    assert stats['messages'] == 160
    size = len(dump(store.d))
    assert size > 7_500_000
    # 기존 JSON 금고 경로는 여전히 7.5MB 상한으로 거부한다
    import relay
    legacy = SimpleNamespace(d=dict(name='Owner', history=None), event=lambda *a: None)
    with pytest.raises(ValueError):
        relay.dispatch(legacy, None, '/history', h)
    # SQLite 저장소는 상한 없이 저장하고 무손실로 복원한다
    assert relay.dispatch(store, None, '/history', h) is True
    expected = dump(store.d['history'])
    store.close()
    reopened = storage.Store.open(tmp_path / 'Owner.store.db')
    try:
        assert len(dump(reopened.d['history'])) == len(expected)
        assert len(reopened.d['history']['data'][0]['list']) == 160
        assert len(reopened.search('가나다라')) >= 1
    finally:
        reopened.close()


def test_event_flushes_inplace_state_changes(device_store, tmp_path):
    db = tmp_path / 'Owner.store.db'
    store = storage.Store.create(db)
    store.d['sent'][UID] = dict(peer='피클', hash='h', at=int(time.time()), state='전송 대기', stage='post', tries=0, due=0)
    store.event('queued', UID)
    rec = store.d['sent'][UID]
    rec['state'] = '답변 처리 중'
    rec['tries'] += 1
    store.event('attempt', UID)
    store.close()
    reopened = storage.Store.open(db)
    assert reopened.d['sent'][UID]['state'] == '답변 처리 중' and reopened.d['sent'][UID]['tries'] == 1
    assert [a[1] for a in reopened.d['audit']][-3:] == ['created', 'queued', 'attempt']
    reopened.close()


def test_ttl_pruning_removes_expired_sent_and_used(device_store, tmp_path, clock):
    db = tmp_path / 'Owner.store.db'
    store = storage.Store.create(db, clock=clock)
    now = clock()
    store.d['sent']['old-sent'] = dict(peer='피클', at=now - 8 * 86400, state='만료')
    store.d['sent']['fresh-sent'] = dict(peer='피클', at=now - 60, state='기록 완료')
    store.d['used']['old-used'] = dict(id='old-used', agent='피클', reply='오래된 답변', received=now - 31 * 86400)
    store.d['used']['fresh-used'] = dict(id='fresh-used', agent='피클', reply='최근 답변', received=now - 60)
    store.d['used']['flag'] = True
    store.event('mixed')
    assert 'old-sent' in store.d['sent'] and 'old-used' in store.d['used']
    removed = store.prune(force=True)
    assert removed == 2
    assert 'old-sent' not in store.d['sent'] and 'old-used' not in store.d['used']
    assert 'fresh-sent' in store.d['sent'] and 'fresh-used' in store.d['used'] and store.d['used']['flag'] is True
    store.close()
    reopened = storage.Store.open(db, clock=clock)
    assert set(reopened.d['sent']) == {'fresh-sent'}
    assert set(reopened.d['used']) == {'fresh-used', 'flag'}
    reopened.close()


def test_audit_is_a_separate_table_capped_at_5000(device_store, tmp_path):
    db = tmp_path / 'Owner.store.db'
    store = storage.Store.create(db)
    store.put_history(make_history())
    store.d['sent'][UID] = dict(peer='GPT', at=int(time.time()), state='기록 완료')
    store.event('queued', UID)
    with store._tx() as c:
        for i in range(5100):
            store._insert_audit(c, 1_800_000_000 + i, 'bulk', '')
    store.event('after-bulk')
    count = store.conn.execute('SELECT COUNT(*) FROM audit').fetchone()[0]
    assert count == storage.AUDIT_LIMIT
    assert store.conn.execute("SELECT COUNT(*) FROM audit WHERE action='bulk'").fetchone()[0] < 5100
    # 감사 행에는 대화 본문이 남지 않는다
    blob = raw_database_bytes(db)
    assert '안녕하세요'.encode('utf8') not in blob
    store.close()
    reopened = storage.Store.open(db)
    assert len(reopened.d['audit']) == storage.AUDIT_LIMIT
    assert reopened.d['audit'][-1][1] == 'after-bulk'
    reopened.close()


def test_search_uses_fts_and_falls_back_to_scan(device_store, tmp_path):
    store = storage.Store.create(tmp_path / 'Owner.store.db')
    h = make_history()
    h['data'][1]['list'].append(dict(task='영문 SearchTerm 테스트', at=AT, targets=[dict(agent='GPT', id='55555555-5555-4555-8555-555555555555', reply='두 번째 답변')]))
    store.put_history(h)
    assert store._fts is True
    assert [r['idx'] for r in store.search('반갑')] == [0]      # 한글 부분 문자열(빅램)
    assert [r['idx'] for r in store.search('SEARCHTERM')] == [2]  # 대소문자 무시
    assert [r['idx'] for r in store.search('example.com')] == [0]  # 회신 본문
    assert [r['idx'] for r in store.search('검색')] == []         # 없는 말
    # 한 글자 질의는 색인 없이 전체 스캔으로 찾는다
    assert [r['idx'] for r in store.search('반')] == [0]
    # FTS5를 쓸 수 없는 환경: 복호화된 본문 전체 스캔(LIKE 상당)으로 같은 결과
    store._fts = False
    assert [r['idx'] for r in store.search('반갑')] == [0]
    assert [r['idx'] for r in store.search('searchterm')] == [2]
    assert store.search('') == []
    store._fts = True
    # 회신이 바뀌면 색인도 갱신된다
    h['data'][1]['list'][2]['targets'][0]['reply'] = '새로운 단어 고유표식'
    store.put_history(h)
    assert store.search('두 번째 답변') == []
    assert [r['idx'] for r in store.search('고유표식')] == [2]
    store.close()


def test_backup_dict_is_vault_compatible(device_store, tmp_path):
    store = storage.Store.create(tmp_path / 'Owner.store.db')
    h = make_history()
    store.put_history(h)
    store.d['sent'][UID] = dict(peer='GPT', at=int(time.time()), state='기록 완료')
    store.event('queued', UID)
    backup = tmp_path / 'backup.vault'
    backup.write_bytes(store.backup_bytes())
    vault = Vault(backup)
    assert dump(vault.d['history']) == dump(store.d['history'])
    assert dump(vault.d['sent']) == dump(store.d['sent'])
    store.close()


# ── legacy Owner.vault migration ──────────────────────────────────────
def legacy_vault(tmp_path, device_store):
    path = tmp_path / 'Owner.vault'
    v = Vault(path, new='Owner')
    peer = Vault(tmp_path / 'Peer.vault', new='Peer')
    v.trust(peer.public())
    v.d['route'] = dict(type='GitHub', repo='owner/repo', repo_id=42)
    now = int(time.time())
    v.d['history'] = make_history()
    v.d['sent'][UID] = dict(peer='GPT', hash='h', at=now, state='기록 완료', tries=0,
                            packet=dict(id=UID, packet=dict(h=dict(v=3), c='cipher'), sig='sig'))
    v.d['used'][UID] = dict(id=UID, agent='GPT', reply='답변 a@b.com', version=1, received=now, plain=False,
                            warn=dict(caution=['EMAIL']))
    v.d['used']['flag'] = True
    v.event('history_saved', UID)
    return path, v


def test_migration_from_legacy_vault_is_lossless_with_backup(device_store, tmp_path):
    vault_path, vault = legacy_vault(tmp_path, device_store)
    original_bytes = vault_path.read_bytes()
    expected = dump(vault.d)
    db = storage.store_path(vault_path)
    store = storage.Store.open(db, migrate_from=vault_path)
    try:
        assert dump(store.d) == expected
        assert store.d['history']['data'][1]['draft'] == '초안 메모'
        assert store.d['sent'][UID]['packet']['packet']['c'] == 'cipher'
        assert store.d['used'][UID]['reply'] == '답변 a@b.com'
        assert store.d['peers']['Peer']['name'] == 'Peer'
    finally:
        store.close()
    # 원본은 그대로 남고, 바이트 단위 백업이 옆에 생긴다
    assert vault_path.read_bytes() == original_bytes
    backups = list(tmp_path.glob('Owner.vault.pre-sqlite-*.bak'))
    assert len(backups) == 1 and backups[0].read_bytes() == original_bytes
    assert not list(tmp_path.glob('*.migrating*'))
    # 다시 열어도 같다
    reopened = storage.Store.open(db)
    assert dump(reopened.d) == expected
    reopened.close()


def test_migration_failure_keeps_original_and_leaves_no_partial_store(device_store, tmp_path):
    vault_path = tmp_path / 'Owner.vault'
    vault_path.write_bytes(dump(dict(header=dict(mode='windows', account=new_id(), v=4), blob='broken')))
    original = vault_path.read_bytes()
    db = storage.store_path(vault_path)
    with pytest.raises(storage.MigrationError):
        storage.Store.open(db, migrate_from=vault_path)
    assert vault_path.read_bytes() == original
    assert not db.exists()
    assert not list(tmp_path.glob('*.migrating*'))
    assert not list(tmp_path.glob('*.bak'))


def test_migration_rolls_back_if_write_or_verify_fails(device_store, tmp_path, monkeypatch):
    vault_path, vault = legacy_vault(tmp_path, device_store)
    original = vault_path.read_bytes()
    db = storage.store_path(vault_path)
    original_verify = storage.Store._write_history

    def broken(self, c, stats):
        raise RuntimeError('disk full')

    monkeypatch.setattr(storage.Store, '_write_history', broken)
    with pytest.raises(storage.MigrationError):
        storage.Store.open(db, migrate_from=vault_path)
    monkeypatch.setattr(storage.Store, '_write_history', original_verify)
    assert vault_path.read_bytes() == original
    assert not db.exists()
    assert not list(tmp_path.glob('*.migrating*'))
    # 원본이 유효하므로 재시도하면 성공한다
    store = storage.Store.open(db, migrate_from=vault_path)
    assert dump(store.d) == dump(vault.d)
    store.close()


def test_open_owner_migrates_or_falls_back(device_store, tmp_path, monkeypatch):
    # 1) 새 프로필: 저장소를 새로 만든다
    fresh = tmp_path / 'fresh'
    fresh.mkdir()
    store = storage.open_owner(fresh / 'Owner.vault')
    assert isinstance(store, storage.Store) and (fresh / 'Owner.store.db').exists()
    store.close()
    # 2) 기존 금고: 자동 마이그레이션
    legacy_dir = tmp_path / 'legacy'
    legacy_dir.mkdir()
    vault_path, vault = legacy_vault(legacy_dir, device_store)
    migrated = storage.open_owner(vault_path)
    assert isinstance(migrated, storage.Store)
    assert dump(migrated.d) == dump(vault.d)
    migrated.close()
    # 3) 마이그레이션이 실패하면 원본 금고로 폴백한다
    fallback_dir = tmp_path / 'fallback'
    fallback_dir.mkdir()
    fb_path, fb_vault = legacy_vault(fallback_dir, device_store)
    monkeypatch.setattr(storage.Store, '_migrate', classmethod(lambda cls, *a, **k: (_ for _ in ()).throw(storage.MigrationError('forced'))))
    fallback = storage.open_owner(fb_path)
    assert isinstance(fallback, Vault) and dump(fallback.d['history']) == dump(fb_vault.d['history'])
    assert fb_path.exists()
