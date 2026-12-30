"""SQLite WAL storage engine for the Owner profile.

Replaces the monolithic Owner.vault rewrite (dump → AES-GCM → fsync of the whole history on every
autosave) with incremental row storage:

- SQLite in WAL mode, one row per room / message / target, one row per sent request and used reply;
- body columns (task, reply, room body, sent packet, used reply, notes) are encrypted with AES-256-GCM
  under a key derived from the OS keyring device key; the AAD binds each ciphertext to its table, row
  and column so rows cannot be swapped;
- an FTS5 index of character-pair hashes keyed from the device key, with a full substring scan as fallback;
- TTL pruning for ``sent``/``used`` records and a separate append-only audit table;
- lossless automatic migration from a legacy ``Owner.vault``: the original file is backed up
  byte-for-byte first and kept as-is, the new store is built in a temporary file, reopened and
  compared with the source before it is moved into place. A failed migration leaves no partial store.

Recovery: a verified copy of the store is refreshed every few hours (``Owner.store.db.snapshot``). A row
that no longer decrypts is taken from that copy or replaced by a visible marker; a file SQLite cannot
read is rebuilt from its own rows when all of them are readable, otherwise from the copy. The damaged
file is always kept next to the store. A missing or different device key never triggers recovery.

The object exposes the same surface the app already uses on ``secure.Vault``: ``.d``, ``.h``,
``.path``, ``.key``, ``.public()``, ``.trust()``, ``.event()``; plus ``put_history()``, ``flush()``,
``prune()``, ``search()``, ``backup_dict()`` and ``close()``.
"""
import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import secure
from secure import atomic, dec, dump, enc, name_ok, new_id, require, sync_dir, valid, wipe

SCHEMA = 1
SENT_TTL = 7 * 86400
USED_TTL = 30 * 86400
AUDIT_LIMIT = 5000
MAX_FIELD = 2 * 1024 * 1024
PRUNE_INTERVAL = 3600
SNAPSHOT_INTERVAL = 6 * 3600
WAL_LIMIT = 8 * 1024 * 1024
FTS_LIMIT = 4000
TOKEN = re.compile(r'[0-9a-z가-힣]+')
DAMAGED = '[손상된 기록 · 원본은 저장소에 보관됨]'
TABLES = ('meta', 'room', 'message', 'target', 'sent', 'used', 'audit')

DDL = (
    "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value BLOB NOT NULL)",
    "CREATE TABLE IF NOT EXISTS room(room_key TEXT PRIMARY KEY, pos INTEGER NOT NULL, name TEXT NOT NULL, created TEXT NOT NULL, body BLOB NOT NULL)",
    "CREATE TABLE IF NOT EXISTS message(id INTEGER PRIMARY KEY AUTOINCREMENT, room_key TEXT NOT NULL, idx INTEGER NOT NULL, at TEXT NOT NULL, task BLOB NOT NULL, meta BLOB, UNIQUE(room_key, idx))",
    "CREATE TABLE IF NOT EXISTS target(room_key TEXT NOT NULL, msg_idx INTEGER NOT NULL, pos INTEGER NOT NULL, uid TEXT NOT NULL, agent TEXT NOT NULL, reply BLOB, meta BLOB, PRIMARY KEY(room_key, msg_idx, pos))",
    "CREATE TABLE IF NOT EXISTS sent(uid TEXT PRIMARY KEY, at INTEGER NOT NULL, payload BLOB NOT NULL)",
    "CREATE TABLE IF NOT EXISTS used(uid TEXT PRIMARY KEY, received INTEGER NOT NULL, payload BLOB NOT NULL)",
    "CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, action TEXT NOT NULL, uid TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS damaged(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, source TEXT NOT NULL, ref TEXT NOT NULL, payload BLOB)",
    "CREATE INDEX IF NOT EXISTS idx_room_pos ON room(pos)",
    "CREATE INDEX IF NOT EXISTS idx_message_room ON message(room_key, idx)",
    "CREATE INDEX IF NOT EXISTS idx_target_msg ON target(room_key, msg_idx)",
    "CREATE INDEX IF NOT EXISTS idx_sent_at ON sent(at)",
    "CREATE INDEX IF NOT EXISTS idx_used_received ON used(received)",
)
FTS_DDL = "CREATE VIRTUAL TABLE IF NOT EXISTS msg_fts USING fts5(hashes)"


class StorageError(ValueError):
    pass


class MigrationError(StorageError):
    pass


class StoreDamaged(StorageError):
    """The file itself is unreadable (as opposed to a missing or different device key)."""


# 다시 시도하면 풀릴 수 있는 오류. 이 밖의 SQLite 오류를 여는 중에 만나면 파일 손상으로 본다.
_TRANSIENT = ('locked', 'busy', 'disk i/o', 'full', 'unable to open', 'readonly', 'interrupted', 'out of memory')


@contextlib.contextmanager
def _reading(conn=None):
    """Turn SQLite's various complaints about a broken file into StoreDamaged; let temporary errors through."""
    try:
        yield
    except StorageError:
        raise
    except (sqlite3.DatabaseError, ValueError, TypeError, KeyError) as error:  # 깨진 키 열은 다른 자료형으로도 읽힌다
        if conn is not None:
            conn.close()
        if isinstance(error, sqlite3.OperationalError) and any(w in str(error).lower() for w in _TRANSIENT):
            raise
        raise StoreDamaged('UNREADABLE') from None


def _aad(scope, parts):
    return ('PpalliPpalli-store-v1|' + scope + '|' + '|'.join(str(p) for p in parts)).encode('utf8')


def _derive(device_key, info=b'body-aes-256-gcm'):
    return bytearray(HKDF(algorithm=hashes.SHA256(), length=32, salt=b'PpalliPpalli-store-v1', info=info).derive(device_key))


def seal(key, scope, parts, raw):
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, raw, _aad(scope, parts))


def unseal(key, scope, parts, blob):
    blob = bytes(blob)
    return AESGCM(key).decrypt(blob[:12], blob[12:], _aad(scope, parts))


def token_hashes(text, key):
    """Character-pair hashes (Latin + Hangul) for the FTS5 index. The key comes from the device key: with a
    fixed key anyone holding the file could enumerate all pairs and read the index."""
    out = set()
    for word in TOKEN.findall((text or '').casefold()):
        out.update(word[i:i + 2] for i in range(len(word) - 1))
    return {hashlib.blake2b(pair.encode('utf8'), digest_size=8, key=key).hexdigest() for pair in out}


def store_path(vault_path):
    vault_path = Path(vault_path)
    return vault_path.with_name(vault_path.stem + '.store.db')


class Store:
    def __init__(self, path, conn, header, key, clock=None):
        self.path = Path(path)
        self.conn = conn
        self.h = header
        self._set_key(key)
        self.clock = clock or time.time
        self.d = None
        self.sent_ttl = SENT_TTL
        self.used_ttl = USED_TTL
        self._room_keys = {}       # id(room dict) -> room_key
        self._room_sig = {}        # room_key -> (created, name)
        self._meta_digest = None
        self._sent_snap = {}       # uid -> (at, sha256(payload))
        self._used_snap = {}       # uid -> (received, sha256(payload))
        self._room_snap = {}       # room_key -> (pos, sha256(body))
        self._msg_snap = {}        # (room_key, idx) -> (task_str, sha256(meta), rowid)
        self._target_snap = {}     # (room_key, idx, pos) -> (reply_str, sha256(meta))
        self._fts = False
        self._last_prune = 0
        self._claimed = set()
        self._closed = False
        self._snapshot_conn = None
        self.recovery = {}         # rows restored / lost while opening, shown once by the UI
        self.last_stats = dict(rooms=0, messages=0, targets=0, deleted=0, meta=0, indexed=0)

    _MAPS = ('_room_keys', '_room_sig', '_sent_snap', '_used_snap', '_room_snap', '_msg_snap', '_target_snap')

    def _set_key(self, key):
        self.key = bytearray(key)
        self.body_key = _derive(self.key)
        self._index_key = _derive(self.key, b'search-index')

    # ── connection / schema ────────────────────────────────────────────
    @staticmethod
    def _connect(path):
        # SQLite는 -wal/-shm을 본체와 같은 권한으로 만든다. 본체를 먼저 소유자 전용으로 둔다.
        if os.name != 'nt':
            os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
            os.chmod(path, 0o600)
        conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
        with _reading(conn):
            conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA synchronous=FULL')
        conn.execute('PRAGMA secure_delete=ON')
        conn.execute('PRAGMA temp_store=MEMORY')
        conn.execute('PRAGMA journal_size_limit=%d' % WAL_LIMIT)
        return conn

    @classmethod
    def _init_schema(cls, conn, header, key):
        conn.execute('BEGIN IMMEDIATE')
        try:
            for stmt in DDL:
                conn.execute(stmt)
            fts = 1
            try:
                conn.execute(FTS_DDL)
            except sqlite3.Error:
                fts = 0
            meta = dict(header=sqlite3.Binary(dump(header)), schema=sqlite3.Binary(str(SCHEMA).encode()),
                        fts=sqlite3.Binary(str(fts).encode()),
                        key_check=sqlite3.Binary(seal(_derive(key), 'check', (), b'PpalliPpalli')), index=sqlite3.Binary(b'2'))
            for k, v in meta.items():
                conn.execute('INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (k, v))
            conn.execute('COMMIT')
        except BaseException:
            if conn.in_transaction:
                conn.execute('ROLLBACK')
            raise

    # ── construction ───────────────────────────────────────────────────
    @classmethod
    def create(cls, path, *, new='Owner', clock=None):
        path = Path(path)
        require(not path.exists())
        header = dict(mode='linux' if sys.platform.startswith('linux') else 'macos' if sys.platform == 'darwin' else 'windows', account=new_id(), v=4)
        key = secure.device(header, True)
        conn = cls._connect(path)
        try:
            cls._init_schema(conn, header, key)
            store = cls(path, conn, header, key, clock)
            store._detect_fts()
            store.d = dict(name=new, sign=enc(bytes(secure.SigningKey.generate())),
                           box=enc(bytes(secure.PrivateKey.generate())),
                           peers={}, used={}, sent={}, audit=[], history=None, route=None)
            with store._tx() as c:
                store._write_meta(c, force=True)
            store.event('created')
            return store
        except BaseException:
            conn.close()
            for p in (path, path.with_name(path.name + '-wal'), path.with_name(path.name + '-shm')):
                try:
                    p.unlink()
                except OSError:
                    pass
            raise

    @classmethod
    def open(cls, path, *, migrate_from=None, clock=None, prune_on_open=True, salvage=False):
        """Open a store. With ``salvage`` a row that does not decrypt is replaced instead of refusing to open."""
        path = Path(path)
        if not path.exists():
            if migrate_from is None:
                raise StorageError('NO_STORE')
            cls._migrate(Path(migrate_from), path, clock=clock)
        conn = cls._connect(path)
        try:
            with _reading():
                header, checks = cls._read_header(conn, thorough=salvage)
            store = cls(path, conn, header, cls._device_key(path, header, salvage), clock)
            store._check_key(*checks, salvage)
            with _reading():
                for stmt in DDL:
                    conn.execute(stmt)
                store._detect_fts()
                store._load(salvage)
                store._minimize()
            if prune_on_open:
                store.prune(force=True)
                if not store.recovery:
                    store.snapshot(SNAPSHOT_INTERVAL)
            return store
        except BaseException:
            conn.close()
            raise

    @staticmethod
    def _device_key(path, header, salvage):
        try:
            require(header.get('v') == 4 and valid(header.get('account')))
            return secure.device(header)
        except Exception:
            # 키가 없는 것과 헤더의 계정 값이 깨진 것을 구분한다. 사본의 헤더가 다르면 이쪽이 깨진 것이다.
            if salvage and snapshot_path(path).exists():
                with contextlib.closing(sqlite3.connect(snapshot_path(path).resolve().as_uri() + '?mode=ro', uri=True)) as copy, _reading():
                    row = copy.execute("SELECT value FROM meta WHERE key='header'").fetchone()
                if row and bytes(row[0]) != dump(header):
                    raise StoreDamaged('HEADER_CHANGED') from None
            raise

    @staticmethod
    def _read_header(conn, thorough):
        if thorough and conn.execute('PRAGMA quick_check(1)').fetchone()[0] != 'ok':
            raise StoreDamaged('QUICK_CHECK')
        rows = dict(conn.execute("SELECT key,value FROM meta WHERE key IN ('header','key_check','state')").fetchall())
        if 'header' not in rows:
            raise StoreDamaged('HEADER_MISSING')
        try:
            header = json.loads(bytes(rows['header']).decode('utf8'))
        except ValueError:
            raise StoreDamaged('HEADER_UNREADABLE') from None
        return header, (rows.get('key_check'), rows.get('state'))

    def _check_key(self, check, state, salvage):
        """Tell a wrong device key (nothing may be changed) from a damaged file (recovery is possible)."""
        good = {}
        for name, scope, blob in (('check', 'check', check), ('state', 'meta', state)):
            try:
                good[name] = blob is not None and bool(unseal(self.body_key, scope, (), blob))
            except (InvalidTag, ValueError):
                good[name] = False
        if not any(good.values()):
            # 같은 키로 사본이 열리면 키가 틀린 것이 아니라 이 파일의 두 행이 모두 깨진 것이다
            if salvage and self._recover_row('meta', "key='key_check'", (), 'value', 'check', ()) is not None:
                self._snapshot_conn.close()
                raise StoreDamaged('KEY_ROWS_UNREADABLE')
            raise StorageError('KEY_MISMATCH')
        if not good['state']:
            raise StoreDamaged('STATE_UNREADABLE')
        if not good['check']:
            self.conn.execute("INSERT INTO meta(key,value) VALUES('key_check',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                              (sqlite3.Binary(seal(self.body_key, 'check', (), b'PpalliPpalli')),))

    def _minimize(self):
        """Clear columns that held titles, times and names in the clear, and rebuild the search index with the
        device-bound key. The same values are inside the encrypted bodies. Runs again if an older version of
        the app wrote to this file in between."""
        plain = self.conn.execute("SELECT EXISTS(SELECT 1 FROM room WHERE name<>'' OR created<>'') OR EXISTS(SELECT 1 FROM message WHERE at<>'')"
                                  " OR EXISTS(SELECT 1 FROM target WHERE agent<>'')").fetchone()[0]
        current = self.conn.execute("SELECT 1 FROM meta WHERE key='index' AND value=?", (sqlite3.Binary(b'2'),)).fetchone()
        if current and not plain:
            return
        with self._tx() as c:
            c.execute("UPDATE room SET name='',created=''")
            c.execute("UPDATE message SET at=''")
            c.execute("UPDATE target SET agent=''")
            self._rebuild_index(c)
        self._scrub()

    def _rebuild_index(self, c):
        if self._fts:
            c.execute('DROP TABLE IF EXISTS msg_fts')
            c.execute(FTS_DDL)
            for room in (self.d.get('history') or {}).get('data') or []:
                rk = self._room_keys.get(id(room))
                for idx, m in enumerate(room.get('list') or []):
                    known = self._msg_snap.get((rk, idx))
                    if known:
                        self._index_message(c, known[2], m)
        c.execute("INSERT INTO meta(key,value) VALUES('index',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (sqlite3.Binary(b'2'),))

    def _scrub(self):
        """Remove superseded pages from the database file and the WAL."""
        try:
            self.conn.execute('VACUUM')
            self.conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        except sqlite3.OperationalError:
            pass  # 공간 부족 등. 내용은 이미 커밋됐고 다음 정리 때 다시 시도한다

    def _detect_fts(self):
        row = self.conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='msg_fts'").fetchone()
        flag = self.conn.execute("SELECT value FROM meta WHERE key='fts'").fetchone()
        self._fts = bool(row) and (flag is None or bytes(flag[0]) != b'0')
        if not self._fts:
            try:
                self.conn.execute(FTS_DDL)
                self._fts = True
            except sqlite3.Error:
                self._fts = False

    # ── transactions ───────────────────────────────────────────────────
    @contextlib.contextmanager
    def _tx(self):
        """One write transaction. The change-tracking maps describe committed rows, so they are put back
        when the transaction fails; otherwise a later save would skip rows that never reached the disk."""
        require(not self._closed, 'CLOSED')
        saved = {name: dict(getattr(self, name)) for name in self._MAPS}
        digest = self._meta_digest
        try:
            self.conn.execute('BEGIN IMMEDIATE')
            yield self.conn
            self.conn.execute('COMMIT')
        except BaseException:
            if self.conn.in_transaction:
                try:
                    self.conn.execute('ROLLBACK')
                except sqlite3.Error:
                    pass
            for name, value in saved.items():
                setattr(self, name, value)
            self._meta_digest = digest
            raise

    def _ts(self):
        return int(self.clock())

    # ── Vault-compatible surface ───────────────────────────────────────
    def public(self):
        return dict(name=self.d['name'], sign=enc(bytes(secure.SigningKey(dec(self.d['sign'])).verify_key)),
                    box=enc(bytes(secure.PrivateKey(dec(self.d['box'])).public_key)))

    def trust(self, p):
        require(set(p) == {'name', 'sign', 'box'} and name_ok(p['name']))
        require((p['name'] == 'Owner') != (self.d['name'] == 'Owner'))
        require(p['name'] not in self.d['peers'])
        secure.VerifyKey(dec(p['sign']))
        secure.PublicKey(dec(p['box']))
        require(all(p['sign'] != v['sign'] and p['box'] != v['box'] for v in self.d['peers'].values()))
        require(secure.digest(p) not in (self.d.get('revoked') or []), 'REVOKED')
        self.d['peers'][p['name']] = p
        self.event('peer_added')

    def backup_dict(self):
        """Legacy Vault-compatible encrypted backup of the full current state."""
        payload = dict(self.d)
        payload['audit'] = [list(x) for x in (self.d.get('audit') or [])]
        return dict(header=self.h, blob=secure.protect(self.key, dump(payload), dump(self.h)))

    def backup_bytes(self):
        return dump(self.backup_dict())

    def event(self, action, uid=''):
        ts = self._ts()
        entry = [ts, str(action)[:80], uid if valid(uid) else '']
        with self._tx() as c:
            rowid = self._insert_audit(c, ts, entry[1], entry[2])
            if rowid > AUDIT_LIMIT:
                c.execute('DELETE FROM audit WHERE id <= ?', (rowid - AUDIT_LIMIT,))
            self._flush_state(c)
        log = self.d['audit']
        log.append(entry)
        del log[:-AUDIT_LIMIT]
        self._maybe_prune()

    def _insert_audit(self, c, ts, action, uid):
        cur = c.execute('INSERT INTO audit(ts,action,uid) VALUES(?,?,?)', (ts, action, uid))
        return cur.lastrowid

    def flush(self):
        """Persist in-place changes to the small state (peers, route, prefs, sent, used)."""
        with self._tx() as c:
            self._flush_state(c)

    # ── state (meta, sent, used) ───────────────────────────────────────
    def _meta_payload(self):
        state = {k: v for k, v in self.d.items() if k not in ('history', 'audit', 'sent', 'used')}
        history = self.d.get('history')
        return dict(state=state,
                    history_kind=None if history is None else ('dict' if isinstance(history, dict) else 'other'),
                    history_data=bool(isinstance(history, dict) and 'data' in history),
                    history_extra={k: v for k, v in history.items() if k != 'data'} if isinstance(history, dict) else {})

    def _write_meta(self, c, force=False):
        raw = dump(self._meta_payload())
        h = hashlib.sha256(raw).digest()
        if not force and h == self._meta_digest:
            return 0
        c.execute("INSERT INTO meta(key,value) VALUES('state',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (sqlite3.Binary(seal(self.body_key, 'meta', (), raw)),))
        self._meta_digest = h
        return 1

    def _flush_state(self, c):
        self.last_stats['meta'] = self._write_meta(c)
        self._flush_sent(c)
        self._flush_used(c)

    def _flush_sent(self, c):
        sent = self.d.get('sent') or {}
        seen = set()
        for uid, rec in sent.items():
            seen.add(uid)
            raw = dump(rec)
            h = hashlib.sha256(raw).digest()
            prev = self._sent_snap.get(uid)
            if prev is not None and prev[1] == h:
                continue
            at = rec.get('at') if isinstance(rec, dict) else 0
            if not isinstance(at, int) or isinstance(at, bool):
                at = 0
            c.execute("INSERT INTO sent(uid,at,payload) VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET at=excluded.at,payload=excluded.payload",
                      (uid, at, sqlite3.Binary(seal(self.body_key, 'sent', (uid,), raw))))
            self._sent_snap[uid] = (at, h)
        for uid in list(self._sent_snap):
            if uid not in seen:
                c.execute('DELETE FROM sent WHERE uid=?', (uid,))
                del self._sent_snap[uid]

    def _flush_used(self, c):
        used = self.d.get('used') or {}
        seen = set()
        for uid, val in used.items():
            seen.add(uid)
            raw = dump(val)
            h = hashlib.sha256(raw).digest()
            prev = self._used_snap.get(uid)
            if prev is not None and prev[1] == h:
                continue
            received = val.get('received', 0) if isinstance(val, dict) else 0
            if not isinstance(received, int) or isinstance(received, bool):
                received = 0
            c.execute("INSERT INTO used(uid,received,payload) VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET received=excluded.received,payload=excluded.payload",
                      (uid, received, sqlite3.Binary(seal(self.body_key, 'used', (uid,), raw))))
            self._used_snap[uid] = (received, h)
        for uid in list(self._used_snap):
            if uid not in seen:
                c.execute('DELETE FROM used WHERE uid=?', (uid,))
                del self._used_snap[uid]

    # ── history (rooms / messages / targets) ───────────────────────────
    def _room_key(self, room):
        rk = self._room_keys.get(id(room))
        if rk:
            self._claimed.add(rk)
            return rk
        sig = (str(room.get('created', '')), str(room.get('name', '')))
        for key, known in self._room_sig.items():
            if known == sig and key not in self._claimed:
                self._room_keys[id(room)] = key
                self._claimed.add(key)
                return key
        rk = new_id()
        self._room_keys[id(room)] = rk
        self._room_sig[rk] = sig
        self._claimed.add(rk)
        return rk

    def put_history(self, h):
        """Persist the conversation history. Only rooms/messages/targets whose content changed are written."""
        require(isinstance(h, dict) and isinstance(h.get('data'), list))
        for room in h['data']:
            require(isinstance(room, dict) and isinstance(room.get('list'), list))
            for m in room['list']:
                require(isinstance(m, dict) and isinstance(m.get('task'), str) and isinstance(m.get('targets', []), list))
                require(len(m['task']) <= MAX_FIELD)
                for t in m.get('targets') or []:
                    require(isinstance(t, dict))
                    rep = t.get('reply')
                    require(rep is None or (isinstance(rep, str) and len(rep) <= MAX_FIELD))
        self.d['history'] = h
        stats = dict(rooms=0, messages=0, targets=0, deleted=0, meta=0, indexed=0)
        self._claimed = set()
        with self._tx() as c:
            self._write_history(c, stats)
            stats['meta'] = self._write_meta(c)
            self._flush_sent(c)
            self._flush_used(c)
        self.last_stats = stats
        return stats

    def _write_history(self, c, stats):
        history = self.d.get('history')
        rooms = (history or {}).get('data') or []
        live = set()
        for pos, room in enumerate(rooms):
            rk = self._room_key(room)
            live.add(rk)
            body = {k: v for k, v in room.items() if k != 'list'}
            raw = dump(body)
            h = hashlib.sha256(raw).digest()
            if self._room_snap.get(rk) != (pos, h):
                c.execute("INSERT INTO room(room_key,pos,name,created,body) VALUES(?,?,?,?,?) ON CONFLICT(room_key) DO UPDATE SET pos=excluded.pos,name=excluded.name,created=excluded.created,body=excluded.body",
                          (rk, pos, '', '',  # 이름·생성 시각은 암호화된 body에만 둔다
                           sqlite3.Binary(seal(self.body_key, 'room', (rk,), raw))))
                self._room_snap[rk] = (pos, h)
                stats['rooms'] += 1
            msgs = room.get('list') or []
            for idx, m in enumerate(msgs):
                key = (rk, idx)
                task = m['task']
                meta = {k: v for k, v in m.items() if k not in ('task', 'targets')}
                mraw = dump(meta)
                mh = hashlib.sha256(mraw).digest()
                prev = self._msg_snap.get(key)
                mid = prev[2] if prev else None
                body_changed = prev is None or (prev[0] is not task and prev[0] != task) or prev[1] != mh
                if body_changed:
                    if prev is None:
                        row = c.execute('SELECT id FROM message WHERE room_key=? AND idx=?', (rk, idx)).fetchone()
                        mid = row[0] if row else None
                    blob = sqlite3.Binary(seal(self.body_key, 'message.task', (rk, idx), task.encode('utf8')))
                    mblob = sqlite3.Binary(seal(self.body_key, 'message.meta', (rk, idx), mraw))
                    if mid is None:
                        cur = c.execute('INSERT INTO message(room_key,idx,at,task,meta) VALUES(?,?,?,?,?)',
                                        (rk, idx, '', blob, mblob))
                        mid = cur.lastrowid
                    else:
                        c.execute('UPDATE message SET at=?,task=?,meta=? WHERE id=?',
                                  ('', blob, mblob, mid))
                    stats['messages'] += 1
                targets = m.get('targets') or []
                reply_changed = False
                for tpos, t in enumerate(targets):
                    tkey = (rk, idx, tpos)
                    reply = t.get('reply')
                    tmeta = {k: v for k, v in t.items() if k != 'reply'}
                    traw = dump(tmeta)
                    th = hashlib.sha256(traw).digest()
                    tprev = self._target_snap.get(tkey)
                    changed = tprev is None or (tprev[0] is not reply and tprev[0] != reply) or tprev[1] != th
                    if not changed:
                        continue
                    if tprev is None or (tprev[0] is not reply and tprev[0] != reply):
                        reply_changed = True
                    rep = sqlite3.Binary(seal(self.body_key, 'target.reply', (rk, idx, tpos), reply.encode('utf8'))) if isinstance(reply, str) else None
                    c.execute("INSERT INTO target(room_key,msg_idx,pos,uid,agent,reply,meta) VALUES(?,?,?,?,?,?,?) ON CONFLICT(room_key,msg_idx,pos) DO UPDATE SET uid=excluded.uid,agent=excluded.agent,reply=excluded.reply,meta=excluded.meta",
                              (rk, idx, tpos, str(t.get('id', '')), '', rep,
                               sqlite3.Binary(seal(self.body_key, 'target.meta', (rk, idx, tpos), traw))))
                    self._target_snap[tkey] = (reply, th)
                    stats['targets'] += 1
                extra = len(targets)  # 번호가 이어지므로 전체 목록을 훑지 않고 다음 번호만 확인한다
                while self._target_snap.pop((rk, idx, extra), None) is not None:
                    c.execute('DELETE FROM target WHERE room_key=? AND msg_idx=? AND pos=?', (rk, idx, extra))
                    extra += 1
                    stats['deleted'] += 1
                if body_changed:
                    self._msg_snap[key] = (task, mh, mid)
                if reply_changed or body_changed:
                    self._index_message(c, mid, m)
                    stats['indexed'] += 1
            # truncated messages
            for key in [k for k in self._msg_snap if k[0] == rk and k[1] >= len(msgs)]:
                mid = self._msg_snap[key][2]
                c.execute('DELETE FROM message WHERE id=?', (mid,))
                c.execute('DELETE FROM target WHERE room_key=? AND msg_idx=?', (rk, key[1]))
                if self._fts:
                    c.execute('DELETE FROM msg_fts WHERE rowid=?', (mid,))
                del self._msg_snap[key]
                for tkey in [k for k in self._target_snap if k[0] == rk and k[1] == key[1]]:
                    del self._target_snap[tkey]
                stats['deleted'] += 1
        for rk in [k for k in self._room_snap if k not in live]:
            for key in [k for k in self._msg_snap if k[0] == rk]:
                mid = self._msg_snap.pop(key)[2]
                if self._fts:
                    c.execute('DELETE FROM msg_fts WHERE rowid=?', (mid,))
            for tkey in [k for k in self._target_snap if k[0] == rk]:
                del self._target_snap[tkey]
            c.execute('DELETE FROM message WHERE room_key=?', (rk,))
            c.execute('DELETE FROM target WHERE room_key=?', (rk,))
            c.execute('DELETE FROM room WHERE room_key=?', (rk,))
            self._room_snap.pop(rk, None)
            self._room_sig.pop(rk, None)
            stats['deleted'] += 1

    def _index_message(self, c, mid, m):
        if not self._fts or mid is None:
            return
        tokens = set()
        tokens.update(token_hashes(m.get('task', ''), self._index_key))
        for t in m.get('targets') or []:
            if isinstance(t, dict) and isinstance(t.get('reply'), str):
                tokens.update(token_hashes(t['reply'], self._index_key))
        c.execute('DELETE FROM msg_fts WHERE rowid=?', (mid,))
        if tokens:
            c.execute('INSERT INTO msg_fts(rowid,hashes) VALUES(?,?)', (mid, ' '.join(sorted(tokens))))

    # ── load ───────────────────────────────────────────────────────────
    def _recover_row(self, table, where, params, column, scope, parts):
        """Same row and column from the snapshot, or None. The AAD proves that it is the right value."""
        if self._snapshot_conn is None:
            copy = snapshot_path(self.path)
            if not copy.exists():
                return None
            self._snapshot_conn = sqlite3.connect(copy.resolve().as_uri() + '?mode=ro', uri=True)
        try:
            row = self._snapshot_conn.execute(f'SELECT {column} FROM {table} WHERE {where}', params).fetchone()  # nosec B608 - 이름은 모두 이 파일의 상수
            return unseal(self.body_key, scope, parts, row[0]) if row and row[0] is not None else None
        except (sqlite3.Error, InvalidTag, ValueError):
            return None

    def _fill_gaps(self, msgs):
        """Message numbers in a room have no holes. Take a missing one from the snapshot, otherwise report it.
        Holes can also come from 1.4.1, where a failed save was never repeated."""
        last = {}
        for rk, idx in msgs:
            last.setdefault(rk, []).append(idx)
        found = False
        for rk, numbers in last.items():
            present = set(numbers)
            for idx in range(min(max(numbers) + 1, len(numbers) * 2 + 50)):
                if idx in present:
                    continue
                found = True
                at = ('message', 'room_key=? AND idx=?', (rk, idx))
                task = self._recover_row(*at, 'task', 'message.task', (rk, idx))
                meta = self._recover_row(*at, 'meta', 'message.meta', (rk, idx))
                if task is not None:
                    msgs[(rk, idx)] = (None, dict(json.loads(meta or b'{"at":""}'), task=task.decode('utf8'), targets=[]))
                name = 'restored' if task is not None else 'lost'
                self.recovery[name] = self.recovery.get(name, 0) + 1
        return found

    def _load(self, salvage=False):
        conn = self.conn
        damaged = []
        stray = []

        def misplaced(table, ref, where, params, blob):
            """A row whose owner does not exist: its key columns were damaged, so its place is unknown."""
            if not salvage:
                raise StoreDamaged('STRAY_ROW')
            stray.append((table, ref, blob, where, params))
            self.recovery['lost'] = self.recovery.get('lost', 0) + 1

        def read(blob, scope, parts, where, params, fallback):
            """Decrypt one value. On damage: raise, or keep the raw bytes aside and use the snapshot or fallback."""
            try:
                return unseal(self.body_key, scope, parts, blob)
            except (InvalidTag, ValueError, TypeError):
                if not salvage:
                    raise
            table, _, column = scope.partition('.')
            column = column or ('body' if table == 'room' else 'payload')
            found = self._recover_row(table, where, params, column, scope, parts)
            damaged.append((scope, '|'.join(str(p) for p in parts), blob, table, column, where, params, scope, parts, found if found is not None else fallback))
            self.recovery['restored' if found is not None else 'lost'] = self.recovery.get('restored' if found is not None else 'lost', 0) + 1
            return found if found is not None else fallback

        row = conn.execute("SELECT value FROM meta WHERE key='state'").fetchone()
        if row is None:
            raise StorageError('STATE_MISSING')
        payload = json.loads(unseal(self.body_key, 'meta', (), row[0]).decode('utf8'))
        state = dict(payload['state'])
        kind = payload.get('history_kind')
        extra = dict(payload.get('history_extra') or {})
        rooms = {}
        for rk, pos, name, created, body in conn.execute('SELECT room_key,pos,name,created,body FROM room ORDER BY pos').fetchall():
            room = json.loads(read(body, 'room', (rk,), 'room_key=?', (rk,), dump(dict(name='복구된 방', created='', recipients=[]))).decode('utf8'))
            room['list'] = []
            rooms[rk] = room
            self._room_keys[id(room)] = rk
            self._room_sig[rk] = (str(room.get('created', '')), str(room.get('name', '')))
            self._room_snap[rk] = (pos, hashlib.sha256(dump({k: v for k, v in room.items() if k != 'list'})).digest())
        msgs = {}
        for mid, rk, idx, task, meta in conn.execute('SELECT id,room_key,idx,task,meta FROM message ORDER BY room_key,idx').fetchall():
            if rk not in rooms:
                misplaced('message', f'{rk}|{idx}', 'id=?', (mid,), task)
                continue
            at = ('room_key=? AND idx=?', (rk, idx))
            m = dict(task=read(task, 'message.task', (rk, idx), *at, DAMAGED.encode()).decode('utf8'), targets=[])
            mraw = b''
            if meta:
                mraw = read(meta, 'message.meta', (rk, idx), *at, b'{"at":""}')
                m.update(json.loads(mraw.decode('utf8')))
            msgs[(rk, idx)] = (mid, m)
            self._msg_snap[(rk, idx)] = (m['task'], hashlib.sha256(dump({k: v for k, v in m.items() if k not in ('task', 'targets')})).digest(), mid)
        gaps = self._fill_gaps(msgs) if salvage else False
        for (rk, _), (_, m) in sorted(msgs.items(), key=lambda x: x[0]):
            rooms[rk]['list'].append(m)
        for rk, idx, pos, reply, meta, uid in conn.execute('SELECT room_key,msg_idx,pos,reply,meta,uid FROM target ORDER BY room_key,msg_idx,pos').fetchall():
            if (rk, idx) not in msgs:
                misplaced('target', f'{rk}|{idx}|{pos}', 'room_key=? AND msg_idx=? AND pos=?', (rk, idx, pos), reply)
                continue
            t = {}
            at = ('room_key=? AND msg_idx=? AND pos=?', (rk, idx, pos))
            if meta:
                t.update(json.loads(read(meta, 'target.meta', (rk, idx, pos), *at, dump(dict(id=uid, agent='확인 불가'))).decode('utf8')))
            if reply is not None:
                t['reply'] = read(reply, 'target.reply', (rk, idx, pos), *at, DAMAGED.encode()).decode('utf8')
            msgs[(rk, idx)][1]['targets'].append(t)
            self._target_snap[(rk, idx, pos)] = (t.get('reply'), hashlib.sha256(dump({k: v for k, v in t.items() if k != 'reply'})).digest())
        sent = {}
        for uid, at, payload_blob in conn.execute('SELECT uid,at,payload FROM sent').fetchall():
            # 읽을 수 없는 전송 기록은 다시 보내지 않도록 중단 상태로 남긴다
            lost = dump(dict(peer='', hash='', at=at, state='기록 손상 · 중단', stage=None))
            rec = json.loads(read(payload_blob, 'sent', (uid,), 'uid=?', (uid,), lost).decode('utf8'))
            sent[uid] = rec
            self._sent_snap[uid] = (at, hashlib.sha256(dump(rec)).digest())
        used = {}
        for uid, received, payload_blob in conn.execute('SELECT uid,received,payload FROM used').fetchall():
            # 값을 잃어도 ID는 남겨 같은 요청이 다시 처리되지 않게 한다
            val = json.loads(read(payload_blob, 'used', (uid,), 'uid=?', (uid,), dump(dict(id=uid, agent='', reply='', received=received))).decode('utf8'))
            used[uid] = val
            self._used_snap[uid] = (received, hashlib.sha256(dump(val)).digest())
        audit = [[ts, action, uid] for ts, action, uid in conn.execute('SELECT ts,action,uid FROM audit ORDER BY id DESC LIMIT ?', (AUDIT_LIMIT,)).fetchall()][::-1]
        history = None
        if kind == 'dict':
            history = dict(extra)
            if payload.get('history_data'):
                history['data'] = [rooms[rk] for rk in sorted(rooms, key=lambda k: self._room_snap[k][0])]
            elif rooms:
                history['data'] = [rooms[rk] for rk in sorted(rooms, key=lambda k: self._room_snap[k][0])]
        self.d = dict(state)
        self.d.update(history=history, audit=audit, sent=sent, used=used)
        self._meta_digest = hashlib.sha256(dump(payload)).digest()
        self._claimed = set()
        if self._snapshot_conn is not None:
            self._snapshot_conn.close()
            self._snapshot_conn = None
        if damaged or stray:
            with self._tx() as c:
                for table, ref, blob, where, params in stray:
                    c.execute('INSERT INTO damaged(ts,source,ref,payload) VALUES(?,?,?,?)', (self._ts(), table, ref, blob))
                    c.execute(f'DELETE FROM {table} WHERE {where}', params)  # nosec B608 - 이름은 모두 이 파일의 상수
                for scope, ref, blob, table, column, where, params, name, parts, value in damaged:
                    c.execute('INSERT INTO damaged(ts,source,ref,payload) VALUES(?,?,?,?)', (self._ts(), scope, ref, blob))
                    c.execute(f'UPDATE {table} SET {column}=? WHERE {where}',  # nosec B608 - 이름은 모두 이 파일의 상수
                              (sqlite3.Binary(seal(self.body_key, name, parts, value)), *params))
            self.event('damaged_rows_set_aside')
        if gaps:
            self.put_history(self.d['history'])

    # ── TTL pruning ────────────────────────────────────────────────────
    def prune(self, force=False):
        now = self._ts()
        if not force and abs(now - self._last_prune) < PRUNE_INTERVAL:
            return 0
        self._last_prune = now
        if secure.purge_keys(self.d, now):
            self.flush()
        sent = self.d.get('sent') or {}
        used = self.d.get('used') or {}
        stale_sent = [uid for uid, rec in sent.items()
                      if isinstance(rec, dict) and isinstance(rec.get('at'), int) and not isinstance(rec.get('at'), bool)
                      and now - rec['at'] > self.sent_ttl]
        stale_used = [uid for uid, val in used.items()
                      if isinstance(val, dict) and isinstance(val.get('received'), int) and not isinstance(val.get('received'), bool)
                      and now - val['received'] > self.used_ttl]
        if not stale_sent and not stale_used:
            return 0
        with self._tx() as c:
            for uid in stale_sent:
                sent.pop(uid, None)
                self._sent_snap.pop(uid, None)
                c.execute('DELETE FROM sent WHERE uid=?', (uid,))
            for uid in stale_used:
                used.pop(uid, None)
                self._used_snap.pop(uid, None)
                c.execute('DELETE FROM used WHERE uid=?', (uid,))
        return len(stale_sent) + len(stale_used)

    def _maybe_prune(self):
        # 시계가 뒤로 돌아가도 정리가 멈추지 않도록 차이의 크기로 판단한다
        if abs(self._ts() - self._last_prune) < PRUNE_INTERVAL:
            return
        try:
            self.prune(force=True)
            self.checkpoint()
            self.snapshot(SNAPSHOT_INTERVAL)
        except (sqlite3.Error, OSError):
            pass  # 다음 주기에 다시 시도한다

    def checkpoint(self):
        """Move committed pages into the database file; shorten the WAL when it has grown large."""
        wal = self.path.with_name(self.path.name + '-wal')
        large = wal.exists() and wal.stat().st_size > WAL_LIMIT
        self.conn.execute('PRAGMA wal_checkpoint(%s)' % ('TRUNCATE' if large else 'PASSIVE'))

    # ── snapshot / device key ──────────────────────────────────────────
    def snapshot(self, min_age=0):
        """Refresh the verified copy used for recovery. Returns False when it is recent enough or could not be made."""
        target = snapshot_path(self.path)
        try:
            if min_age and target.exists() and 0 <= time.time() - target.stat().st_mtime < min_age:
                return False
            tmp = target.with_name(target.name + '.new')
            tmp.unlink(missing_ok=True)
            if os.name != 'nt':
                os.close(os.open(tmp, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600))
            copy = sqlite3.connect(str(tmp))
            try:
                copy.execute('PRAGMA synchronous=OFF')  # 아래에서 파일 전체를 한 번 fsync한다
                self.conn.backup(copy)
                copy.execute('PRAGMA journal_mode=DELETE')
                healthy = copy.execute('PRAGMA quick_check(1)').fetchone()[0] == 'ok'
            finally:
                copy.close()
            if not healthy:
                tmp.unlink(missing_ok=True)
                return False
            with tmp.open('r+b') as f:
                os.fsync(f.fileno())
            secure.replace(tmp, target)
            sync_dir(target.parent)
            return True
        except (sqlite3.Error, OSError):
            return False

    def rotate_device(self):
        """Re-encrypt every row under a new device key in one transaction, then refresh the snapshot.
        The previous key stays in the OS store (``old_devices``) until it is retired on purpose."""
        before = (self.h, self.key, self.body_key, self._index_key, self.d.get('old_devices'))
        header = dict(self.h, account=new_id())
        fresh = bytearray(secure.device(header, True))
        sources = (('room', 'body', 'room', 'room_key'), ('message', 'task', 'message.task', 'room_key,idx'), ('message', 'meta', 'message.meta', 'room_key,idx'),
                   ('target', 'reply', 'target.reply', 'room_key,msg_idx,pos'), ('target', 'meta', 'target.meta', 'room_key,msg_idx,pos'),
                   ('sent', 'payload', 'sent', 'uid'), ('used', 'payload', 'used', 'uid'))
        try:
            with self._tx() as c:
                old = self.body_key
                self._set_key(fresh)
                for table, column, scope, key in sources:
                    count = key.count(',') + 1
                    match = ' AND '.join(k + '=?' for k in key.split(','))
                    for row in c.execute(f'SELECT {key},{column} FROM {table} WHERE {column} IS NOT NULL').fetchall():  # nosec B608 - 이름은 위 상수
                        parts = tuple(row[:count])
                        blob = seal(self.body_key, scope, parts, unseal(old, scope, parts, row[count]))
                        c.execute(f'UPDATE {table} SET {column}=? WHERE {match}', (sqlite3.Binary(blob), *parts))  # nosec B608 - 이름은 위 상수
                self.h = header
                self.d['old_devices'] = (before[4] or []) + [dict(before[0], at=self._ts())]
                for k, v in (('header', dump(header)), ('key_check', seal(self.body_key, 'check', (), b'PpalliPpalli'))):
                    c.execute('UPDATE meta SET value=? WHERE key=?', (sqlite3.Binary(v), k))
                self._write_meta(c, force=True)
                self._rebuild_index(c)
        except BaseException:
            self.h, self.key, self.body_key, self._index_key = before[:4]
            if before[4] is None:
                self.d.pop('old_devices', None)
            else:
                self.d['old_devices'] = before[4]
            try:
                secure.forget_device(header)
            except Exception:
                pass  # 쓰이지 않는 새 키가 남을 뿐, 원래 오류를 그대로 알린다
            raise
        for buf in before[1:4]:
            wipe(buf)
        wipe(fresh)
        self._scrub()
        self.snapshot()
        self.event('device_key_rotated')

    # ── search ─────────────────────────────────────────────────────────
    def search(self, query, limit=50):
        """Case-insensitive substring search over decrypted message bodies.
        Uses the token-hash FTS5 index to narrow candidates, then verifies by substring on the
        decrypted text. Falls back to a linear scan (LIKE-equivalent) when FTS5 is unavailable or the
        query has no indexable bigram."""
        q = (query or '').strip().casefold()
        if not q or limit <= 0:
            return []
        history = (self.d.get('history') or {}).get('data') or []

        def hit(m):
            if q in (m.get('task') or '').casefold():
                return True
            return any(q in (t.get('reply') or '').casefold() for t in (m.get('targets') or []) if isinstance(t, dict))

        results = []
        hashes = token_hashes(q, self._index_key)
        if self._fts and hashes:
            try:
                # 부분 문자열이 들어 있으면 그 글자쌍도 모두 색인에 있다
                match = ' AND '.join('"' + h + '"' for h in sorted(hashes))
                rows = self.conn.execute('SELECT rowid FROM msg_fts WHERE msg_fts MATCH ? LIMIT ?', (match, FTS_LIMIT + 1)).fetchall()
                if len(rows) > FTS_LIMIT:
                    raise sqlite3.Error('too many candidates')  # 일부만 확인하지 않고 전체 스캔으로 넘어간다
                candidate_ids = {r[0] for r in rows}
                id_to_key = {v[2]: k for k, v in self._msg_snap.items() if len(v) > 2}
                wanted = {}
                for rowid in candidate_ids:
                    key = id_to_key.get(rowid)
                    if key:
                        wanted.setdefault(key[0], set()).add(key[1])
                for room in history:
                    rk = self._room_keys.get(id(room))
                    idxs = wanted.get(rk) if rk else None
                    if not idxs:
                        continue
                    for idx in sorted(idxs):
                        if idx < len(room.get('list') or []) and hit(room['list'][idx]):
                            results.append(dict(room=room.get('name', ''), idx=idx, at=room['list'][idx].get('at', ''), message=room['list'][idx]))
                            if len(results) >= limit:
                                return results
                return results
            except sqlite3.Error:
                results = []
        for room in history:
            for idx, m in enumerate(room.get('list') or []):
                if isinstance(m, dict) and hit(m):
                    results.append(dict(room=room.get('name', ''), idx=idx, at=m.get('at', ''), message=m))
                    if len(results) >= limit:
                        return results
        return results

    # ── close ──────────────────────────────────────────────────────────
    def close(self):
        """Checkpoint, refresh the recovery copy, close the file and overwrite the key buffers held here."""
        if self._closed:
            return
        try:
            self.conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            if self.path.name.endswith('.store.db'):
                self.snapshot(SNAPSHOT_INTERVAL)
        except sqlite3.Error:
            pass
        try:
            self.conn.close()
        except sqlite3.Error:
            pass
        self._closed = True
        for buf in (self.key, self.body_key, self._index_key):
            wipe(buf)

    # ── recovery ───────────────────────────────────────────────────────
    @classmethod
    def recover(cls, path, *, clock=None):
        """Replace an unreadable store. Uses its own rows if every table can still be read in full, otherwise
        the snapshot. The damaged files are copied aside first; without a usable source nothing changes."""
        path = Path(path)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        tmp = path.with_name(path.name + '.restoring')
        parts = [tmp, tmp.with_name(tmp.name + '-wal'), tmp.with_name(tmp.name + '-shm')]
        for source in ('rows', 'snapshot'):
            cls._cleanup(None, parts)
            try:
                if source == 'rows':
                    cls._copy_rows(path, tmp)
                else:
                    shutil.copyfile(snapshot_path(path), tmp)
                check = cls.open(tmp, clock=clock, prune_on_open=False)
                check.event('store_recovered_from_' + source)
                check.close()
                break
            except Exception:  # 어떤 이유로든 열리지 않으면 다음 출처로 넘어간다. 원본은 아직 그대로다
                continue
        else:
            cls._cleanup(None, parts)
            raise StoreDamaged('NO_RECOVERY_SOURCE')
        for suffix in ('', '-wal', '-shm'):
            live = path.with_name(path.name + suffix)
            if live.exists():
                shutil.copy2(live, path.with_name(path.name + '.damaged-' + stamp + suffix))
        sync_dir(path.parent)
        # 손상 파일의 WAL이 새 본체에 적용되지 않도록 먼저 지운다. 여기서 멈춰도 다음 실행이 다시 복구한다.
        for suffix in ('-wal', '-shm'):
            path.with_name(path.name + suffix).unlink(missing_ok=True)
        secure.replace(tmp, path)
        sync_dir(path.parent)
        cls._cleanup(None, parts)
        store = cls.open(path, clock=clock, salvage=True)
        store.recovery['source'] = source
        return store

    @classmethod
    def _copy_rows(cls, source, target):
        src = sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)
        try:
            dst = cls._connect(target)
            try:
                for stmt in DDL:
                    dst.execute(stmt)
                dst.execute('BEGIN IMMEDIATE')
                for table in TABLES:
                    columns = [r[1] for r in dst.execute(f'PRAGMA table_info({table})')]
                    names = ','.join(columns)
                    marks = ','.join('?' * len(columns))
                    # 손상된 색인을 거치지 않도록 테이블을 직접 읽는다
                    rows = src.execute(f'SELECT {names} FROM {table} NOT INDEXED').fetchall()  # nosec B608 - 이름은 TABLES 상수
                    dst.executemany(f'INSERT INTO {table}({names}) VALUES({marks})', rows)  # nosec B608 - 이름은 TABLES 상수
                dst.execute("DELETE FROM meta WHERE key='index'")
                # 오류 없이 읽혔어도 중간 행이 빠졌다면 온전한 복사로 보지 않는다
                if dst.execute('SELECT 1 FROM message GROUP BY room_key HAVING max(idx)+1<>count(*) LIMIT 1').fetchone():
                    raise StoreDamaged('ROWS_MISSING')
                dst.execute('COMMIT')
            finally:
                dst.close()
        finally:
            src.close()

    # ── migration ──────────────────────────────────────────────────────
    @classmethod
    def _migrate(cls, legacy, path, clock=None):
        raw = legacy.read_bytes()
        try:
            blob = json.loads(raw)
            header = blob['header']
            data = json.loads(secure.recover(secure.device(header), blob['blob'], dump(header)))
            require(isinstance(data, dict) and data.get('name') == 'Owner')
            for key, default in (('peers', {}), ('used', {}), ('sent', {}), ('audit', []), ('route', None), ('history', None)):
                data.setdefault(key, default)
        except Exception:
            raise MigrationError('LEGACY_UNREADABLE') from None
        # 1) byte-for-byte backup before anything is touched
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        backup = legacy.with_name(legacy.name + '.pre-sqlite-' + stamp + '.bak')
        atomic(backup, raw)
        # 2) build the new store in a temporary file
        tmp = path.with_name(path.name + '.migrating')
        parts = [tmp, tmp.with_name(tmp.name + '-wal'), tmp.with_name(tmp.name + '-shm')]
        for p in parts:
            try:
                p.unlink()
            except OSError:
                pass
        conn = None
        try:
            key = secure.device(header)
            conn = cls._connect(tmp)
            cls._init_schema(conn, header, key)
            store = cls(tmp, conn, header, key, clock)
            store._detect_fts()
            store.d = data
            store._claimed = set()
            stats = dict(rooms=0, messages=0, targets=0, deleted=0, meta=0, indexed=0)
            with store._tx() as c:
                store._write_meta(c, force=True)
                store._write_history(c, stats)
                store._flush_sent(c)
                store._flush_used(c)
                for row in data.get('audit') or []:
                    ts, action, uid = (list(row) + ['', '', ''])[:3]
                    store._insert_audit(c, int(ts), str(action), str(uid))
                store._meta_digest = hashlib.sha256(dump(store._meta_payload())).digest()
            store.close()
            conn = None
            # 3) reopen and compare the whole state before publishing the file
            check = cls.open(tmp, clock=clock, prune_on_open=False)
            try:
                same = dump(check.d) == dump(data)
            finally:
                check.close()
            if not same:
                raise MigrationError('VERIFY_FAILED')
            secure.replace(tmp, path)
            sync_dir(path.parent)
            for p in parts[1:]:
                try:
                    p.unlink()
                except OSError:
                    pass
        except MigrationError:
            cls._cleanup(conn, parts)
            raise
        except Exception:
            cls._cleanup(conn, parts)
            raise MigrationError('MIGRATION_FAILED') from None

    @staticmethod
    def _cleanup(conn, parts):
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        for p in parts:
            try:
                p.unlink()
            except OSError:
                pass


def snapshot_path(path):
    path = Path(path)
    return path.with_name(path.name + '.snapshot')


def open_owner(vault_path, *, clock=None):
    """Open the Owner profile: existing store, migrated legacy vault, or a new store.
    A failed migration keeps the legacy vault and returns it unchanged (Vault fallback)."""
    vault_path = Path(vault_path)
    db = store_path(vault_path)
    if db.exists():
        try:
            return Store.open(db, clock=clock, salvage=True)
        except StoreDamaged:
            return Store.recover(db, clock=clock)
    if vault_path.exists():
        try:
            return Store.open(db, migrate_from=vault_path, clock=clock)
        except MigrationError:
            return secure.Vault(vault_path)
    return Store.create(db, new='Owner', clock=clock)
