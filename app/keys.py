"""Exchange key lifecycle: rotation with a grace period, replacement, revocation and device key retirement.

Why rotation matters here: every request seals its message key to the receiver's long-term X25519 key, and
the sealed files stay in the exchange repository history. Whoever obtains that private key later can read
all of them. Rotating and then deleting the retired private key removes that possibility for older files.

All functions change one profile and commit it with a single ``event`` write. If the write fails the state
in memory is restored, so memory and disk cannot disagree about which key is active.
"""
import contextlib

import secure
from secure import PrivateKey, SigningKey, digest, enc, require

GRACE = secure.LIFETIME
HISTORY = 200


@contextlib.contextmanager
def _commit(v, action):
    names = ('sign', 'box', 'peers', 'peer_prev', 'retired_keys', 'retired_fps', 'revoked', 'old_devices')
    before = {k: v.d[k] for k in names if k in v.d}
    for k, value in before.items():  # 원본을 건드리지 않도록 얕은 사본에서 작업한다
        if isinstance(value, dict):
            v.d[k] = dict(value)
        elif isinstance(value, list):
            v.d[k] = list(value)
    try:
        yield
        v.event(action)
    except BaseException:
        for k in names:
            v.d.pop(k, None)
        v.d.update(before)
        raise


def _remember(d, key, value):
    d[key] = ([x for x in d.get(key) or [] if x != value] + [value])[-HISTORY:]


def rotate_identity(v, *, grace=GRACE):
    """Give the profile new signing and box keys. During ``grace`` seconds messages sealed to the old key
    are still opened; use 0 when the old key may be compromised."""
    require(grace >= 0)
    old = dict(fp=digest(v.public()), box=v.d['box'], until=secure.timestamp() + grace)
    with _commit(v, 'identity_rotated'):
        if grace:
            v.d['retired_keys'] = (v.d.get('retired_keys') or []) + [old]
        else:
            v.d['retired_keys'] = []
        _remember(v.d, 'retired_fps', old['fp'])
        v.d['sign'] = enc(bytes(SigningKey.generate()))
        v.d['box'] = enc(bytes(PrivateKey.generate()))


def replace_peer(v, public, *, grace=GRACE):
    """Accept a peer's new public key. Messages signed with the previous one stay valid during ``grace``."""
    require(set(public) == {'name', 'sign', 'box'} and public['name'] in v.d['peers'])
    name, old = public['name'], v.d['peers'][public['name']]
    if old == public:
        return
    secure.VerifyKey(secure.dec(public['sign']))
    secure.PublicKey(secure.dec(public['box']))
    require(digest(public) not in (v.d.get('revoked') or []), 'REVOKED')
    require(all(public['sign'] != p['sign'] and public['box'] != p['box'] for n, p in v.d['peers'].items() if n != name))
    with _commit(v, 'peer_key_replaced'):
        previous = dict(v.d.get('peer_prev') or {})
        previous[name] = (previous.get(name) or []) + [dict(key=old, until=secure.timestamp() + grace)] if grace else []
        v.d['peer_prev'] = {k: x for k, x in previous.items() if x}
        v.d['peers'][name] = public


def revoke_peer(v, name):
    """Remove a peer at once, refuse its keys from now on and cancel what is still queued for it."""
    require(name in v.d['peers'])
    with _commit(v, 'peer_revoked'):
        for key in [v.d['peers'].pop(name)] + [k['key'] for k in (v.d.get('peer_prev') or {}).pop(name, [])]:
            _remember(v.d, 'revoked', digest(key))
        for rec in (v.d.get('sent') or {}).values():
            if rec.get('peer') == name and rec.get('stage') and not rec.get('plain'):
                rec.update(stage=None, state='상대 해제 · 취소')
                rec.pop('packet', None)


def retire_devices(v):
    """Delete device keys left over from earlier rotations. Backups made before the last rotation become
    unreadable, so this is only called after an explicit confirmation. Returns the number deleted."""
    left = []
    for header in v.d.get('old_devices') or []:
        try:
            secure.forget_device({k: header[k] for k in ('mode', 'account', 'v')})
        except Exception:  # 키 저장소가 거부한 항목은 목록에 남겨 다시 시도할 수 있게 한다
            left.append(header)
    done = len(v.d.get('old_devices') or []) - len(left)
    if done:
        with _commit(v, 'device_keys_retired'):
            v.d['old_devices'] = left
    return done
