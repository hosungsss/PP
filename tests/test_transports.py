"""Cross-transport consistency and reply-loss regressions: relay scan, mailbox9, sessions, Gemini."""
import base64
import json
from types import SimpleNamespace

import pytest

import automatic
import context
import gemini_agent
import mailbox9
import relay
import secure
import sessions
from secure import Vault, digest, envelope, new_id, timestamp, unpack

AT = '2026-12-30T01:00:00+00:00'


def make_pair(tmp_path):
    owner = Vault(tmp_path / 'Owner.vault', new='Owner')
    peer = Vault(tmp_path / '피클.vault', new='피클')
    owner.trust(peer.public())
    peer.trust(owner.public())
    spec = {'type': 'GitHub', 'repo': 'owner/repo', 'repo_id': 1}
    owner.d['route'] = spec
    peer.d['route'] = spec
    owner.event('route_pinned')
    peer.event('route_pinned')
    return owner, peer, spec


class MemoryExchange:
    def __init__(self, spec):
        self.spec = spec
        self.remote = True
        self.base = 'repos/owner/repo/contents/RelayExchange04/'
        self.items = {'inbox': {}, 'outbox': {}}

    def names(self, side):
        return set(self.items[side])

    def read(self, side, uid, at=None):
        return self.items[side][uid]

    def write(self, side, x, sharded=False, day=None):
        assert sharded is False
        self.items[side][x['id']] = x

    def exists(self, side, uid, at=None):
        return uid in self.items[side]

    def pending_replies(self, pending, at=None):
        return set(self.items['outbox']) & set(pending)


def prior_context():
    history = [dict(task='어제 질문', at=AT, targets=[dict(agent='피클', id='x', reply='어제 답변')])]
    return context.build(history, '오늘 질문')


# ── adapter answer path ────────────────────────────────────────────────
def test_adapter_answer_masks_high_risk_and_keeps_contacts(tmp_path, device_store, monkeypatch):
    owner, peer, spec = make_pair(tmp_path)
    me = MemoryExchange(spec)
    monkeypatch.setattr(automatic, 'Exchange', lambda s: me)
    uid = new_id()
    request = envelope(owner, '피클', uid, '오늘 일정 알려 줘')
    me.items['inbox'][uid] = request
    seen = {}

    def fake_run(binding, name, text):
        seen['text'] = text
        return secure.review_reply('답변: 담당자 help@example.com · 주민 900101-1234567')

    monkeypatch.setattr(sessions, 'run', fake_run)
    fast=automatic.answer(tmp_path, spec, '피클', uid, {'cli': '피클'}, digest(request))
    assert seen['text'] == '오늘 일정 알려 줘'
    outbox = me.items['outbox'][uid]
    assert fast==outbox
    reply = unpack(owner, outbox, uid, '피클', digest(request))
    assert 'help@example.com' in reply and '900101-1234567' not in reply and '[가림]' in reply
    assert reply.flags['high'] == ['RESIDENT_ID'] and reply.flags['caution'] == ['EMAIL']
    agent = Vault(tmp_path / '피클.vault')
    assert agent.d['used'][uid] == {'written': True}


# ── relay /scan: reply loss regression ────────────────────────────────
def test_relay_scan_delivers_contact_details_instead_of_dropping(tmp_path, device_store):
    owner, peer, spec = make_pair(tmp_path)
    me = MemoryExchange(spec)
    uid = new_id()
    request = envelope(owner, '피클', uid, '질문')
    me.items['outbox'][uid] = envelope(peer, 'Owner', uid, '회신: help@example.com 또는 010-1234-5678', digest(request))
    owner.d['sent'][uid] = dict(peer='피클', hash=digest(request), at=timestamp(), state='기록 완료')
    items = relay.dispatch(owner, me, '/scan', {'ids': [uid]})
    assert len(items) == 1
    rec = items[0]
    assert rec['reply'] == '회신: help@example.com 또는 010-1234-5678'
    assert rec['warn'] == {'caution': ['EMAIL', 'PHONE']}
    assert owner.d['used'][uid]['reply'] == rec['reply']
    assert uid not in owner.d.get('scan_deferred', {})
    assert [a[1] for a in owner.d['audit']][-1] == 'verified_reply'


def test_relay_scan_masks_high_risk_reply_and_records_reason(tmp_path, device_store):
    owner, peer, spec = make_pair(tmp_path)
    me = MemoryExchange(spec)
    uid = new_id()
    request = envelope(owner, '피클', uid, '질문')
    me.items['outbox'][uid] = envelope(peer, 'Owner', uid, '확인 결과 주민 900101-1234567 입니다', digest(request))
    owner.d['sent'][uid] = dict(peer='피클', hash=digest(request), at=timestamp(), state='기록 완료')
    rec = relay.dispatch(owner, me, '/scan', {'ids': [uid]})[0]
    assert '900101-1234567' not in rec['reply'] and '[가림]' in rec['reply']
    assert rec['warn'] == {'high': ['RESIDENT_ID']}


def test_relay_screen_allows_manual_copy_of_answers_with_email(tmp_path, device_store):
    owner, peer, spec = make_pair(tmp_path)
    assert relay.dispatch(owner, None, '/screen', {'text': '연락처 help@example.com'}) is True
    with pytest.raises(ValueError, match='SENSITIVE'):
        relay.dispatch(owner, None, '/screen', {'text': 'password=abcd'})


def test_relay_backup_returns_vault_dict(tmp_path, device_store):
    owner, peer, spec = make_pair(tmp_path)
    got = relay.dispatch(owner, None, '/backup', {})
    assert got['header']['v'] == 4 and 'blob' in got


# ── multi-turn context is rendered identically on every transport ─────
def test_relay_send_and_reserve_encrypt_the_rendered_context(tmp_path, device_store):
    owner, peer, spec = make_pair(tmp_path)
    me = MemoryExchange(spec)
    ctx = prior_context()
    expected = context.prompt('오늘 질문', ctx)
    assert '어제 질문' in expected and '어제 답변' in expected and expected.endswith('오늘 질문')

    uid = new_id()
    assert relay.dispatch(owner, me, '/send', dict(id=uid, task='오늘 질문', agent='피클', context=ctx)) is True
    assert unpack(peer, me.items['inbox'][uid], uid, 'Owner') == expected
    with pytest.raises(ValueError):
        relay.dispatch(owner, me, '/send', dict(id=new_id(), task='오늘 질문', agent='피클', evil=1))

    # 자동 전송 예약 경로도 같은 텍스트를 쓴다
    uid2 = new_id()
    target = dict(agent='피클', id=uid2)
    message = dict(task='오늘 질문', context=ctx, targets=[target])
    automatic.Auto.reserve(SimpleNamespace(v=owner, adapters={}, prefs={}), message, target)
    pkt = owner.d['sent'][uid2]['packet']
    assert unpack(peer, pkt, uid2, 'Owner') == expected


# ── CLI paths ──────────────────────────────────────────────────────────
def test_sessions_run_gpt_receives_context_and_flags_reply(tmp_path, device_store, monkeypatch):
    binary = tmp_path / 'codex'
    binary.write_bytes(b'fake')
    binding = {'path': str(binary), 'sha': sessions.fp(binary), 'cli': 'GPT'}
    captured = {}

    def fake_run(args, **kw):
        if args[1:3] == ['login', 'status']:
            return SimpleNamespace(returncode=0, stdout=b'Logged in using ChatGPT')
        captured['args'] = args
        captured['stdin'] = kw['input'].decode('utf8')
        out = args[args.index('--output-last-message') + 1]
        with open(out, 'w', encoding='utf8') as f:
            f.write('CLI 응답 help@example.com')
        return SimpleNamespace(returncode=0, stdout=b'')

    monkeypatch.setattr(sessions.subprocess, 'run', fake_run)
    prompt = context.prompt('오늘 질문', prior_context())
    result = sessions.run(binding, 'GPT', prompt)
    assert '어제 질문' in captured['stdin'] and captured['stdin'].endswith('오늘 질문')
    assert '--sandbox' in captured['args'] and 'read-only' in captured['args']
    assert result == 'CLI 응답 help@example.com'
    assert isinstance(result, secure.Screened) and result.flags['caution'] == ['EMAIL']
    # 고위험 질문은 CLI를 부르기 전에 막힌다
    with pytest.raises(ValueError, match='SENSITIVE'):
        sessions.run(binding, 'GPT', '주민 900101-1234567')


def test_sessions_run_claude_masks_high_risk_reply(tmp_path, device_store, monkeypatch):
    binary = tmp_path / 'claude'
    binary.write_bytes(b'fake')
    binding = {'path': str(binary), 'sha': sessions.fp(binary), 'cli': 'Claude'}

    def fake_run(args, **kw):
        if args[1:3] == ['auth', 'status']:
            return SimpleNamespace(returncode=0, stdout=b'{"loggedIn":true,"authMethod":"claude.ai"}')
        return SimpleNamespace(returncode=0, stdout=json.dumps({'result': 'Claude 답변 · 주민 900101-1234567', 'is_error': False}).encode())

    monkeypatch.setattr(sessions.subprocess, 'run', fake_run)
    result = sessions.run(binding, 'Claude', '질문')
    assert '900101-1234567' not in result and '[가림]' in result
    assert result.flags['high'] == ['RESIDENT_ID']


def test_gemini_ask_sends_prompt_stdin_and_screens_reply(monkeypatch):
    captured = {}

    def fake_run(args, **kw):
        captured['stdin'] = kw['input'].decode('utf8')
        return SimpleNamespace(returncode=0,stdout=json.dumps({'response': 'Gemini 답변 help@example.com', 'stats': {'tools': {'totalCalls': 0}}}).encode())

    monkeypatch.setattr(gemini_agent, 'state', lambda: 'configured')
    monkeypatch.setattr(gemini_agent, 'context', lambda: (['node', 'gemini.js'], {}))
    monkeypatch.setattr(gemini_agent.subprocess, 'run', fake_run)
    prompt = context.prompt('오늘 질문', prior_context())
    result = gemini_agent.ask(prompt)
    assert captured['stdin'] == prompt
    assert result == 'Gemini 답변 help@example.com'
    assert result.flags['caution'] == ['EMAIL']
    with pytest.raises(ValueError, match='SENSITIVE'):
        gemini_agent.ask('password=abcd')


# ── GitHub plaintext mailbox ──────────────────────────────────────────
def test_mailbox_reserve_scan_preserves_replies(tmp_path, device_store, monkeypatch):
    owner, peer, spec = make_pair(tmp_path)
    files = {}

    def fake_gh(endpoint, payload=None, missing=False):
        if payload is not None:
            files[endpoint] = base64.b64decode(payload['content'])
            return dict(content=dict(path=endpoint.split('/contents/', 1)[1]))
        if endpoint in files:
            raw = files[endpoint]
            return dict(type='file', encoding='base64', size=len(raw), content=base64.b64encode(raw).decode())
        if missing:
            return []
        raise mailbox9.LinkError('404')

    monkeypatch.setattr(mailbox9, 'gh_api', fake_gh)
    e = SimpleNamespace(remote=True, spec=spec, base='repos/owner/repo/contents/RelayExchange04/')
    ctx = prior_context()
    expected = context.prompt('오늘 질문', ctx)

    # 1) 질문 예약: 렌더된 문맥이 평문 헤더에 들어간다 (이메일이 있어도 차단되지 않는다)
    uid = new_id()
    target = dict(agent='피클', id=uid)
    message = dict(task='오늘 질문', context=ctx)
    mailbox9.reserve(owner, message, target)
    rec = owner.d['sent'][uid]
    assert rec['plain'] is True and expected in rec['packet'] and rec['state'] == 'GitHub 평문 전송 대기'
    mailbox9.post(e, rec, uid)
    prefix = 'repos/owner/repo/contents/'
    path = prefix + mailbox9.folder('피클') + uid + '.txt'
    assert path in files and files[path].endswith(b'ANSWER\n')
    # 2) 외부 서비스가 답변을 붙인다: 이메일·전화번호·지시 문구는 보존, 주민번호는 가림
    files[path] = files[path] + '답변: help@example.com · 010-1234-5678 · 주민 900101-1234567 · 예시 curl https://example.com'.encode('utf8')
    items = mailbox9.scan(e, owner.d, [uid])
    assert len(items) == 1
    item = items[0]
    assert 'help@example.com' in item['reply'] and '010-1234-5678' in item['reply']
    assert '900101-1234567' not in item['reply'] and '[가림]' in item['reply']
    assert 'curl https://example.com' in item['reply']
    assert item['warn'] == {'high': ['RESIDENT_ID'], 'caution': ['EMAIL', 'PHONE'], 'review': True}
    assert uid not in owner.d.get('invalid_mail', [])

    # 3) 원문이 바뀐 파일은 여전히 보류한다
    uid2 = new_id()
    mailbox9.reserve(owner, dict(task='두 번째 질문'), dict(agent='뮤즈', id=uid2))
    mailbox9.post(e, owner.d['sent'][uid2], uid2)
    path2 = prefix + mailbox9.folder('뮤즈') + uid2 + '.txt'
    files[path2] = files[path2].replace(b'ID: ', b'ID: x') + '답변'.encode('utf8')
    assert mailbox9.scan(e, owner.d, [uid2]) == []
    assert uid2 in owner.d['invalid_mail']

    # 4) 고위험 질문은 예약 단계에서 차단된다
    blocked = dict(agent='피클', id=new_id())
    mailbox9.reserve(owner, dict(task='password=abcd'), blocked)
    assert blocked.get('blocked') is True


def test_mailbox_scan_isolates_per_request_connection_failure(tmp_path, device_store, monkeypatch):
    owner, peer, spec = make_pair(tmp_path)
    files = {}
    broken = set()

    def fake_gh(endpoint, payload=None, missing=False):
        if payload is not None:
            files[endpoint] = base64.b64decode(payload['content'])
            return dict(content=dict(path=endpoint.split('/contents/', 1)[1]))
        if any(uid in endpoint for uid in broken):
            raise mailbox9.LinkError('GitHub 접근 권한이나 요청 한도를 확인하세요.')
        if endpoint in files:
            raw = files[endpoint]
            return dict(type='file', encoding='base64', size=len(raw), content=base64.b64encode(raw).decode())
        if missing:
            return []
        raise mailbox9.LinkError('404')

    monkeypatch.setattr(mailbox9, 'gh_api', fake_gh)
    e = SimpleNamespace(remote=True, spec=spec, base='repos/owner/repo/contents/RelayExchange04/')
    ids = []
    for i in range(2):
        uid = new_id()
        target = dict(agent='피클', id=uid)
        mailbox9.reserve(owner, dict(task=f'질문 {i}'), target)
        mailbox9.post(e, owner.d['sent'][uid], uid)
        path = mailbox9.folder('피클') + uid + '.txt'
        files['repos/owner/repo/contents/' + path] += '답변 도착'.encode('utf8')
        ids.append(uid)
    broken.add(ids[0])
    items = mailbox9.scan(e, owner.d, ids)
    # 한 건의 연결 실패가 다른 정상 답변의 수신을 막지 않는다
    assert [x['id'] for x in items] == [ids[1]] and items[0]['reply'] == '답변 도착'
    assert owner.d['mail_errors'] == [ids[0]]
    assert ids[0] not in owner.d.get('invalid_mail', [])


@pytest.mark.parametrize('detail,expected',[(b'429','한도'),(b'401','로그인'),(b'unknown','진단')])
def test_gemini_diagnostics(monkeypatch,detail,expected):
    from exchange import LinkError
    monkeypatch.setattr(gemini_agent,'state',lambda:'configured')
    monkeypatch.setattr(gemini_agent,'context',lambda:(['node','gemini.js'],{}))
    monkeypatch.setattr(gemini_agent.subprocess,'run',lambda *a,**kw:SimpleNamespace(returncode=1,stderr=detail+b' PRIVATE',stdout=b''))
    with pytest.raises(LinkError,match=expected) as err:
        gemini_agent.ask('테스트')
    assert 'PRIVATE' not in str(err.value)
