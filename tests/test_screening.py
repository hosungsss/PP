"""Screening rules: labelled samples, encodings generated from random secrets, masking invariants, run time."""
import base64
import string
import time
from urllib.parse import quote

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import screening
import secure
from screening_corpus import BENIGN, CARD, EVASIONS, INJECTIONS, PLAIN_SECRETS, RRN, b64

ALNUM = string.ascii_letters + string.digits
random_token = st.text(ALNUM, min_size=36, max_size=36).filter(
    lambda s: sum(c.isdigit() for c in s) >= 3 and sum(c.islower() for c in s) >= 5 and sum(c.isupper() for c in s) >= 5)
prose = st.sampled_from(['', '확인해 주세요. ', '설정 값은 다음과 같습니다\n', 'see below: ', '(참고) '])


@pytest.mark.parametrize('text', BENIGN)
def test_ordinary_work_text_is_not_blocked_or_changed(text):
    secure.screen(text)
    assert str(secure.review_reply(text)) == text


@pytest.mark.parametrize('text', PLAIN_SECRETS + EVASIONS, ids=ascii)
def test_secret_is_blocked_in_questions_and_masked_in_replies(text):
    with pytest.raises(ValueError, match='SENSITIVE'):
        secure.screen(text)
    reply = secure.review_reply('앞 문장입니다.\n' + text)
    assert reply.startswith('앞 문장입니다.') and screening.MASK in reply and reply.flags['high']


@pytest.mark.parametrize('text', INJECTIONS, ids=ascii)
def test_override_wording_is_blocked_in_questions_and_flagged_in_replies(text):
    with pytest.raises(ValueError, match='REVIEW'):
        secure.screen(text)
    reply = secure.review_reply(text)
    assert str(reply) == text and reply.flags['review'] is True


def test_masking_covers_the_whole_value_not_its_first_character():
    masked, _ = secure.mask('접속 정보 password=hunter2x99, 포트 8080')
    assert masked == '접속 정보 [가림], 포트 8080'
    body = 'MIIEvQIBADANBgkqhkiG9w0BAQEFAASC'
    masked, _ = secure.mask('-----BEGIN ' + 'PRIVATE KEY-----\n' + body)  # 끝 줄이 잘린 개인키
    assert body not in masked


def test_masking_leaves_every_other_character_alone():
    # 가림이 생겨도 전각 문자, 조합 문자, 이모지를 정규화하지 않는다
    text = 'ＡＢＣ ① é 👩‍💻 password=hunter2x99 끝 ﬁ'
    assert secure.mask(text)[0] == text.replace('password=hunter2x99', screening.MASK)


@pytest.mark.parametrize('number, expected', [
    ('900101-1234567', True), ('901301-1234567', False), ('900132-1234567', False), ('900101-9234567', False), ('900001-1234567', False),
    ('9001011234568', True), ('9001011234567', False), ('251231-3123456', True), ('2512313123456', True)])
def test_resident_number_boundaries(number, expected):
    assert ('RESIDENT_ID' in screening.analyze(number)['high']) is expected


@pytest.mark.parametrize('number, expected', [
    (CARD, True), ('4111-1111-1111-1112', False), ('4111 1111-1111 1111', False), ('0000000000000000', False), ('41111111111111111', False)])
def test_card_boundaries(number, expected):
    assert ('CARD' in screening.analyze(number)['high']) is expected


ENCODERS = {
    'plain': lambda s: s, 'base64': b64, 'base64 without padding': lambda s: b64(s).rstrip('='),
    'base64url': lambda s: base64.urlsafe_b64encode(s.encode()).decode(), 'double base64': lambda s: b64(b64(s)), 'hex': lambda s: s.encode().hex(),
    'percent': lambda s: ''.join('%%%02X' % b for b in s.encode()), 'percent of base64': lambda s: quote(b64(s), safe=''), 'spaced': ' '.join,
    'zero width': '\u200b'.join, 'word joiner': '\u2060'.join, 'escapes': lambda s: ''.join('\\u%04x' % ord(c) for c in s),
    'fullwidth': lambda s: ''.join(chr(ord(c) + 0xFEE0) if '!' <= c <= '~' else c for c in s),
    'wrapped base64': lambda s: '\n'.join(b64(s)[i:i + 16] for i in range(0, len(b64(s)), 16)),
}


@settings(max_examples=60, deadline=None)
@given(token=random_token, before=prose, after=prose)
@pytest.mark.parametrize('name', ENCODERS)
def test_random_tokens_do_not_pass_in_any_supported_encoding(name, token, before, after):
    secret = 'gh' + 'p_' + token
    text = before + ENCODERS[name](secret) + '\n' + after
    assert secure.refusal(text) == 'SENSITIVE'
    masked = str(secure.review_reply(text))
    assert ENCODERS[name](secret) not in masked and token not in masked


@settings(max_examples=150, deadline=None)
@given(token=random_token, cuts=st.lists(st.integers(1, 35), max_size=5, unique=True))
def test_tokens_split_by_spaces_or_line_breaks_are_found(token, cuts):
    # 영어 단어처럼 보이는 소문자 조각만 남는 조합은 규칙이 일부러 양보하므로 조각 길이를 4자 이상으로 둔다
    points = [c for c in sorted(cuts) if c >= 4 and c <= 32]
    points = [p for i, p in enumerate(points) if i == 0 or p - points[i - 1] >= 4]
    parts = [token[a:b] for a, b in zip([0] + points, points + [36])]
    if any(p.isalpha() and (p.islower() or p.istitle()) for p in parts):
        return
    assert secure.refusal('gh' + 'p_' + ' '.join(parts)) == 'SENSITIVE'


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=400) | st.lists(st.sampled_from([RRN, CARD, 'password=', 'token: ', 'abc123', '\u200b', ' ', '\n', '"', '%41', 'cGFzc3dvcmQ9', '===', '[가림]', '비밀번호: ']), max_size=25).map(''.join))
def test_review_never_fails_and_masking_is_stable(text):
    once = secure.review_reply(text)
    assert screening.analyze(str(once))['spans'] == []
    assert str(secure.review_reply(str(once))) == str(once)
    spans = screening.analyze(text)['spans']
    assert all(0 <= s < e <= len(text) for s, e in spans)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))


@pytest.mark.parametrize('unit', ['a', 'a.', 'eyJaaaaaaaaa.', '-----BEGIN PRIVATE KEY-----\n', 'sk-', 'token=', 'a ', '%25', '61 ', 'ghp_ ', 'ignore a b c ', 'curl a ', 'password:        ', 'a@', '1234 '])
def test_hostile_input_of_maximum_length_is_screened_quickly(unit):
    text = (unit * 50000)[:50000]
    start = time.perf_counter()
    secure.review_reply(text)
    assert time.perf_counter() - start < 3  # 이전 규칙은 같은 입력에서 약 9초까지 걸렸다. CI 변동을 넉넉히 둔다
