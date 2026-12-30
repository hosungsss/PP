"""Back-off for replies that arrived but could not be verified.

One damaged or forged envelope must not be downloaded and rejected on every scan, and it must not hide
that something is wrong. A held request is looked at again after 1, 2, 4 ... 60 minutes, because the file
may still be replaced by a valid one while the request is open. Only the reason code and times are kept.
Network failures are not held: they say nothing about the file.
"""
import json

from cryptography.exceptions import InvalidTag
from nacl.exceptions import CryptoError

KEY = 'quarantine'
FIRST_WAIT = 60
MAX_WAIT = 3600
LIMIT = 500
CODES = {'EXPIRED', 'CLOCK', 'REPLAY', 'CONFLICT'}
LABELS = {'SIGNATURE': '서명 불일치', 'DECRYPT': '복호화 실패', 'FORMAT': '형식 오류', 'EXPIRED': '만료', 'CLOCK': '기기 시각 차이',
          'REPLAY': '재사용된 요청', 'CONFLICT': '내용 충돌', 'INVALID': '검증 실패'}


def reason(error):
    """Reason code for a verification failure. The error text itself is never stored."""
    if isinstance(error, InvalidTag):
        return 'DECRYPT'
    if isinstance(error, CryptoError):
        return 'SIGNATURE' if type(error).__name__ == 'BadSignatureError' else 'DECRYPT'
    if isinstance(error, (json.JSONDecodeError, UnicodeError, KeyError, TypeError, AttributeError)):
        return 'FORMAT'
    code = str(error.args[0]) if error.args else ''
    return code if code in CODES else 'INVALID'


def hold(d, uid, code, now):
    held = d.setdefault(KEY, {})
    old = held.get(uid) or {}
    count = old.get('count', 0) + 1
    held[uid] = dict(reason=code, count=count, first=old.get('first', now),
                     next=now + min(MAX_WAIT, FIRST_WAIT * 2 ** min(count - 1, 10)))
    while len(held) > LIMIT:
        del held[min(held, key=lambda k: held[k]['first'])]


def due(d, uid, now):
    item = (d.get(KEY) or {}).get(uid)
    # 시계가 뒤로 돌아가 대기 시간이 비정상적으로 길어진 경우에도 다시 확인한다
    return item is None or item['next'] <= now or item['next'] - now > MAX_WAIT


def clear(d, uid):
    (d.get(KEY) or {}).pop(uid, None)


def keep(d, live):
    """Forget held entries whose request is no longer open."""
    held = d.get(KEY) or {}
    for uid in [u for u in held if u not in live]:
        del held[uid]


def summary(d):
    """Short Korean description such as '2건 (서명 불일치, 형식 오류)', or ''."""
    held = d.get(KEY) or {}
    if not held:
        return ''
    codes = {item['reason'] for item in held.values()}
    return f'{len(held)}건 (' + ', '.join(v for k, v in LABELS.items() if k in codes) + ')'
