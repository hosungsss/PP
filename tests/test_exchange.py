"""Exchange verify cache and date-sharded listing tests (headless, no real GitHub)."""
import base64
import uuid

import pytest

import exchange
from exchange import Exchange, LinkError, date_shard, adjacent_shards, invalidate

SPEC = {'type': 'GitHub', 'repo': 'owner/repo', 'repo_id': 7}
CONTENTS = 'repos/owner/repo/contents/'


def uid(n):
    return str(uuid.UUID(int=n))


class FakeGitHub:
    """Minimal Contents API stand-in: files[path] = bytes with path relative to RelayExchange04/.."""

    def __init__(self, info=None, cap=1000):
        self.info = info or dict(full_name='owner/repo', id=7, private=True, visibility='private',
                                 archived=False, disabled=False, permissions=dict(push=True))
        self.files = {}
        self.cap = cap
        self.calls = []

    def puts(self, endpoint):
        return [c for c in self.calls if c[0] == 'PUT' and c[1] == endpoint]

    def count(self, endpoint):
        return sum(1 for c in self.calls if c[1] == endpoint)

    def __call__(self, endpoint, payload=None, missing=False):
        self.calls.append(('PUT' if payload is not None else 'GET', endpoint))
        if endpoint == 'repos/owner/repo':
            if self.info is None:
                raise LinkError('GitHub에 연결하지 못했습니다.')
            return dict(self.info)
        assert endpoint.startswith(CONTENTS), endpoint
        path = endpoint[len(CONTENTS):]
        if payload is not None:
            self.files[path] = base64.b64decode(payload['content'])
            return dict(content=dict(path=path))
        if path in self.files:
            raw = self.files[path]
            return dict(type='file', encoding='base64', size=len(raw), content=base64.b64encode(raw).decode())
        prefix = path.rstrip('/') + '/'
        files = [dict(type='file', name=p[len(prefix):]) for p in sorted(self.files)
                 if p.startswith(prefix) and '/' not in p[len(prefix):]]
        dirs = {p[len(prefix):].split('/')[0] for p in sorted(self.files)
                if p.startswith(prefix) and '/' in p[len(prefix):]}
        entries = files + [dict(type='dir', name=d) for d in sorted(dirs)]
        if entries:
            return entries[:self.cap]
        if missing:
            return []
        raise LinkError('요청 또는 회신 파일을 찾지 못했습니다.')


def test_verify_is_cached_for_ttl_and_reuses_result(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(exchange, 'gh_api', fake)
    now = [1000.0]
    monkeypatch.setattr(exchange, '_monotonic', lambda: now[0])
    ex = Exchange(SPEC)
    assert fake.count('repos/owner/repo') == 1
    ex2 = Exchange(SPEC)
    ex.verify()
    ex2.verify()
    ex.write('inbox', dict(id=uid(1)))  # write 도 verify()를 부르지만 캐시 적중
    assert fake.count('repos/owner/repo') == 1
    assert fake.count(CONTENTS + 'RelayExchange04/inbox/' + uid(1) + '.json') == 1
    # TTL(60초)이 지나면 다시 확인한다
    now[0] += 61
    ex.verify()
    assert fake.count('repos/owner/repo') == 2
    ex2.verify()
    assert fake.count('repos/owner/repo') == 2


def test_failed_and_mismatched_verify_invalidates_cache_immediately(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(exchange, 'gh_api', fake)
    now = [1000.0]
    monkeypatch.setattr(exchange, '_monotonic', lambda: now[0])
    ex = Exchange(SPEC)
    assert fake.count('repos/owner/repo') == 1
    # 실패하면 캐시를 즉시 비우고 다음 호출에서 다시 확인한다
    good = fake.info
    now[0] += 61
    fake.info = None
    with pytest.raises(LinkError):
        ex.verify()
    fake.info = good
    ex.verify()
    assert fake.count('repos/owner/repo') == 3
    # 저장소 식별자가 바뀌면 캐시 키가 달라지고, 불일치는 거부 + 무효화된다
    now[0] += 61
    fake.info = dict(good, id=99)
    with pytest.raises(LinkError, match='식별자'):
        Exchange(SPEC)
    fake.info = good
    Exchange(SPEC)
    assert fake.count('repos/owner/repo') == 5
    # 쓰기가 실패해도 캐시를 무효화한다
    ex.verify()
    calls = fake.count('repos/owner/repo')
    original = fake.__call__

    def failing(endpoint, payload=None, missing=False):
        if payload is not None:
            raise LinkError('기록 충돌 또는 브랜치 보호 설정을 확인하세요.')
        return original(endpoint, payload, missing)

    exchange.gh_api = failing
    with pytest.raises(LinkError):
        ex.write('inbox', dict(id=uid(2)))
    monkeypatch.setattr(exchange, 'gh_api', fake)
    ex.verify()
    assert fake.count('repos/owner/repo') == calls + 1


def test_invalidate_clears_cache(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(exchange, 'gh_api', fake)
    Exchange(SPEC).verify()
    assert fake.count('repos/owner/repo') == 1
    invalidate(SPEC)
    Exchange(SPEC).verify()
    assert fake.count('repos/owner/repo') == 2
    invalidate()
    Exchange(SPEC).verify()
    assert fake.count('repos/owner/repo') == 3


def test_date_shard_helpers():
    ts = 1_800_000_000  # 2027-01-15T08:00:00Z
    assert date_shard(ts) == '2027-01-15'
    assert adjacent_shards(ts) == ['2027-01-15', '2027-01-16']
    assert date_shard(0) == '1970-01-01'


def test_sharded_listing_evades_contents_api_1000_cap(monkeypatch):
    fake = FakeGitHub()
    for i in range(1, 1001):
        fake.files[f'RelayExchange04/inbox/{uid(i)}.json'] = b'{}'
    old = uid(5001)
    fake.files[f'RelayExchange04/inbox/2026-12-30/{old}.json'] = b'{}'
    fake.files[f'RelayExchange04/inbox/2026-12-30/{uid(5002)}.json'] = b'{}'
    monkeypatch.setattr(exchange, 'gh_api', fake)
    ex = Exchange(SPEC)
    # 평면 목록은 1,000개에서 잘려 샤드 폴더가 보이지 않는다
    flat = ex.names('inbox')
    assert len(flat) == 1000 and old not in flat
    # 날짜를 알거나 기억하면 샤드 폴더를 따로 조회해 합친다
    names = ex.names('inbox', days=['2026-12-30'])
    assert old in names and uid(5002) in names and len(names) == 1002
    # 한 번 찾은 샤드는 기억하므로 다음 조회는 days 없이도 찾는다
    assert old in ex.names('inbox')
    # 형식이 맞지 않는 날짜는 조용히 무시한다
    assert len(ex.names('inbox', days=['../../etc'])) == 1002


def test_pending_replies_finds_sharded_reply_when_flat_listing_is_capped(monkeypatch):
    fake = FakeGitHub()
    for i in range(1, 1001):
        fake.files[f'RelayExchange04/outbox/{uid(i)}.json'] = b'{}'
    pending_uid = uid(6001)
    ts = 1_800_000_000  # 2027-01-15T08:00:00Z → 회신은 같은 날 또는 다음 날 샤드에 놓인다
    fake.files[f'RelayExchange04/outbox/2027-01-16/{pending_uid}.json'] = b'{}'
    monkeypatch.setattr(exchange, 'gh_api', fake)
    ex = Exchange(SPEC)
    # 평면 목록에는 없고(1,000개 상한), at 정보로 다음 날 샤드를 확인해 찾는다
    found = ex.pending_replies({pending_uid}, {pending_uid: ts})
    assert found == {pending_uid}


def test_sharded_write_read_exists_and_flat_compatibility(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(exchange, 'gh_api', fake)
    ex = Exchange(SPEC)
    ts = 1_800_000_000
    day = date_shard(ts)
    pkt = dict(id=uid(1), packet=dict(h=dict(at=ts)))
    ex.write('inbox', pkt, sharded=True)
    assert f'RelayExchange04/inbox/{day}/{uid(1)}.json' in fake.files
    assert ex.exists('inbox', uid(1), at=ts) is True
    assert ex.read('inbox', uid(1)) == pkt  # 같은 인스턴스는 샤드를 기억한다
    # 새 인스턴스(캐시 무효화)는 at을 주면 샤드에서 읽는다
    invalidate()
    fresh = Exchange(SPEC)
    assert fresh.read('inbox', uid(1), at=ts) == pkt
    assert fresh.exists('inbox', uid(1), at=ts) is True
    # 기존 평면 경로는 그대로 쓰고 읽는다 (하위 호환)
    flat = dict(id=uid(2))
    ex.write('inbox', flat)
    assert f'RelayExchange04/inbox/{uid(2)}.json' in fake.files
    assert fresh.read('inbox', uid(2)) == flat
    assert fresh.names('inbox') == {uid(1), uid(2)}
    # 없는 ID는 찾지 못한다
    assert fresh.exists('inbox', uid(9)) is False
    with pytest.raises(LinkError):
        fresh.read('inbox', uid(9))
    # 잘못된 샤드 이름은 거부한다
    with pytest.raises(ValueError):
        ex.write('inbox', dict(id=uid(3)), sharded=True, day='../bad')


def test_local_git_layout_supports_shards_and_flat(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    base = root / 'RelayExchange04'
    (base / 'inbox').mkdir(parents=True)
    (base / 'outbox').mkdir()
    ex = object.__new__(Exchange)
    ex.spec = {'type': 'Git', 'root': str(root), 'repo': 'owner/repo'}
    ex.remote = False
    ex.git = True
    ex.root = root
    ex.base = base
    ex._shards = {'inbox': set(), 'outbox': set()}
    ex.verify = lambda: None
    ts = 1_800_000_000
    day = date_shard(ts)
    pkt = dict(id=uid(1), packet=dict(h=dict(at=ts)))
    ex.write('inbox', pkt, sharded=True)
    assert (base / 'inbox' / day / (uid(1) + '.json')).is_file()
    assert ex.read('inbox', uid(1), at=ts) == pkt
    assert ex.exists('inbox', uid(1), at=ts) is True
    ex.write('inbox', dict(id=uid(2)))
    assert (base / 'inbox' / (uid(2) + '.json')).is_file()
    assert ex.names('inbox') == {uid(1), uid(2)}
    assert ex.pending_replies({uid(1)}) == set()
    (base / 'outbox' / day).mkdir()
    (base / 'outbox' / day / (uid(3) + '.json')).write_text('{}')
    assert ex.pending_replies({uid(3)}) == {uid(3)}
