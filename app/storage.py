"""SQLite WAL storage engine for the Owner profile.

Replaces the monolithic Owner.vault rewrite (dump → AES-GCM → fsync of the whole history on every
autosave) with incremental row storage:

- SQLite in WAL mode, one row per room / message / target, one row per sent request and used reply;
- body columns (task, reply, room body, sent packet, used reply, notes) are encrypted with AES-256-GCM
  under a key derived from the OS keyring device key; the AAD binds each ciphertext to its table, row
  and column so rows cannot be swapped;
- a token-hash FTS5 index (no plaintext at rest) with a full substring scan as fallback for search;
- TTL pruning for ``sent``/``used`` records and a separate append-only audit table;
- lossless automatic migration from a legacy ``Owner.vault``: the original file is backed up
  byte-for-byte first and kept as-is, the new store is built in a temporary file, reopened and
  compared with the source before it is moved into place. A failed migration leaves no partial store.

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
import sqlite3
import sys
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import secure
import pp_ops
from secure import atomic, dec, dump, enc, name_ok, new_id, require, valid

SCHEMA = 1
SENT_TTL = 7 * 86400
USED_TTL = 30 * 86400
AUDIT_LIMIT = 5000
MAX_FIELD = 2 * 1024 * 1024
PRUNE_INTERVAL = 3600
TOKEN = re.compile(r'[0-9a-z가-힣]+')
BIGRAM_KEY = b'PpalliFTS1'

DDL = (
    "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value BLOB NOT NULL)",
    "CREATE TABLE IF NOT EXISTS room(room_key TEXT PRIMARY KEY, pos INTEGER NOT NULL, name TEXT NOT NULL, created TEXT NOT NULL, body BLOB NOT NULL)",
    "CREATE TABLE IF NOT EXISTS message(id INTEGER PRIMARY KEY AUTOINCREMENT, room_key TEXT NOT NULL, idx INTEGER NOT NULL, at TEXT NOT NULL, task BLOB NOT NULL, meta BLOB, UNIQUE(room_key, idx))",
    "CREATE TABLE IF NOT EXISTS target(room_key TEXT NOT NULL, msg_idx INTEGER NOT NULL, pos INTEGER NOT NULL, uid TEXT NOT NULL, agent TEXT NOT NULL, reply BLOB, meta BLOB, PRIMARY KEY(room_key, msg_idx, pos))",
    "CREATE TABLE IF NOT EXISTS sent(uid TEXT PRIMARY KEY, at INTEGER NOT NULL, payload BLOB NOT NULL)",
    "CREATE TABLE IF NOT EXISTS used(uid TEXT PRIMARY KEY, received INTEGER NOT NULL, payload BLOB NOT NULL)",
    "CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, action TEXT NOT NULL, uid TEXT NOT NULL)",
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


def _aad(scope, parts):
    return ('PpalliPpalli-store-v1|' + scope + '|' + '|'.join(str(p) for p in parts)).encode('utf8')


def _derive(device_key):
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b'PpalliPpalli-store-v1', info=b'body-aes-256-gcm').derive(device_key)


def seal(key, scope, parts, raw):
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, raw, _aad(scope, parts))


def unseal(key, scope, parts, blob):
    blob = bytes(blob)
    return AESGCM(key).decrypt(blob[:12], blob[12:], _aad(scope, parts))


def _token_hash(token):
    return hashlib.blake2b(token.encode('utf8'), digest_size=8, key=BIGRAM_KEY).hexdigest()


def token_hashes(text):
    """Character bigram hashes (Latin + Hangul) for the FTS5 index. Only hashes are stored, no plaintext."""
    out = set()
    for word in TOKEN.findall((text or '').casefold()):
        if len(word) < 2:
            continue
        for i in range(len(word) - 1):
            out.add(_token_hash(word[i:i + 2]))
    return out


def query_hashes(query):
    return token_hashes(query)


def store_path(vault_path):
    vault_path = Path(vault_path)
    return vault_path.with_name(vault_path.stem + '.store.db')


class Store:
    def __init__(self, path, conn, header, key, clock=None):
        self.path = Path(path)
        self.conn = conn
        self.h = header
        self.key = key
        self.body_key = _derive(key)
        self.clock = clock or time.time
        self.d = None
        self.sent_ttl = SENT_TTL
        self.used_ttl = USED_TTL
        self._cold = {}
        self._frontier = {}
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
        self.last_stats = dict(rooms=0, messages=0, targets=0, deleted=0, meta=0, indexed=0)

    # ── connection / schema ────────────────────────────────────────────
    @staticmethod
    def _connect(path):
        conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA synchronous=FULL')
        conn.execute('PRAGMA secure_delete=ON')
        conn.execute('PRAGMA temp_store=MEMORY')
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
                        key_check=sqlite3.Binary(seal(_derive(key), 'check', (), b'PpalliPpalli')))
            for k, v in meta.items():
                conn.execute('INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (k, v))
            conn.execute('COMMIT')
        except BaseException:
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
    def open(cls, path, *, migrate_from=None, clock=None, prune_on_open=True, paged=False):
        path = Path(path)
        if not path.exists():
            if migrate_from is None:
                raise StorageError('NO_STORE')
            cls._migrate(Path(migrate_from), path, clock=clock)
        conn = cls._connect(path)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key='header'").fetchone()
            if row is None:
                raise StorageError('HEADER_MISSING')
            header = json.loads(bytes(row[0]).decode('utf8'))
            require(header.get('v') == 4 and valid(header.get('account')))
            key = secure.device(header)
            store = cls(path, conn, header, key, clock)
            check = conn.execute("SELECT value FROM meta WHERE key='key_check'").fetchone()
            if check is None:
                raise StorageError('KEY_CHECK_MISSING')
            try:
                plain = unseal(store.body_key, 'check', (), check[0])
            except InvalidTag:
                raise StorageError('KEY_MISMATCH') from None
            require(plain == b'PpalliPpalli')
            if conn.execute('PRAGMA quick_check(1)').fetchone()!=('ok',) or conn.execute('PRAGMA foreign_key_check').fetchone():
                raise StorageError('INTEGRITY_CHECK')
            store._detect_fts()
            store._load(paged)
            if prune_on_open:
                store.prune(force=True)
            return store
        except BaseException:
            conn.close()
            raise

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
        from copy import copy
        keys = ('_cold','_frontier','_room_keys','_room_sig','_meta_digest','_sent_snap','_used_snap',
                '_room_snap','_msg_snap','_target_snap','_claimed','last_stats')
        before = {k: copy(getattr(self,k)) for k in keys}
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            yield self.conn
            self.conn.execute('COMMIT')
        except BaseException:
            self.__dict__.update(before)
            if self.conn.in_transaction:
                self.conn.execute('ROLLBACK')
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
        self.d['peers'][p['name']] = p
        self.event('peer_added')

    def backup_dict(self):
        """Legacy Vault-compatible encrypted backup of the full current state."""
        self.expand_all()
        payload = dict(self.d)
        payload['audit'] = [list(x) for x in (self.d.get('audit') or [])]
        return dict(header=self.h, blob=secure.protect(self.key, dump(payload), dump(self.h)))

    def backup_bytes(self):
        return dump(self.backup_dict())

    def event(self, action, uid=''):
        ts = self._ts()
        entry = [ts, str(action)[:80], uid if valid(uid) else '']
        log = self.d['audit']
        log.append(entry)
        del log[:-AUDIT_LIMIT]
        with self._tx() as c:
            rowid = self._insert_audit(c, ts, entry[1], entry[2])
            if rowid > AUDIT_LIMIT:
                c.execute('DELETE FROM audit WHERE id <= ?', (rowid - AUDIT_LIMIT,))
            self._flush_state(c)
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
        return dict(state=state, settled251=self._frontier,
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

    def put_draft(self, room, text):
        """Change only the encrypted draft of an existing, synchronized room."""
        rk = self._room_keys.get(id(room))
        snapshot = self._room_snap.get(rk)
        if not snapshot or not isinstance(text,str):return False
        body = {k:v for k,v in room.items() if k!='list'}
        if hashlib.sha256(dump(body)).digest()!=snapshot[1]:return False
        body['draft']=text
        raw=dump(body)
        blob=seal(self.body_key,'room',(rk,),raw)
        # No snapshot mutations until SQLite has committed successfully.
        require(not self.conn.in_transaction)
        with self.conn:
            changed=self.conn.execute('UPDATE room SET body=? WHERE room_key=? AND pos=?',
                                      (sqlite3.Binary(blob),rk,snapshot[0]))
            require(changed.rowcount==1)
        self._room_snap[rk]=(snapshot[0],hashlib.sha256(raw).digest())
        room['draft']=text
        return True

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
        self._frontier = {}
        previous_targets = {}
        for tkey in self._target_snap:
            previous_targets.setdefault(tkey[:2], []).append(tkey)
        for pos, room in enumerate(rooms):
            rk = self._room_key(room)
            live.add(rk)
            body = {k: v for k, v in room.items() if k != 'list'}
            raw = dump(body)
            h = hashlib.sha256(raw).digest()
            if self._room_snap.get(rk) != (pos, h):
                c.execute("INSERT INTO room(room_key,pos,name,created,body) VALUES(?,?,?,?,?) ON CONFLICT(room_key) DO UPDATE SET pos=excluded.pos,name=excluded.name,created=excluded.created,body=excluded.body",
                          (rk, pos, str(body.get('name', ''))[:500], str(body.get('created', ''))[:100],
                           sqlite3.Binary(seal(self.body_key, 'room', (rk,), raw))))
                self._room_snap[rk] = (pos, h)
                stats['rooms'] += 1
            msgs = room.get('list') or []
            offset=self._cold.get(rk,0)
            stop=offset
            if not room.get('memory_start') and not room.get('cut230'):
                for i in range(max(0,len(msgs)-128)):
                    targets=msgs[i].get('targets',[])
                    if not targets or any(not t.get('reply') or t.get('unread') for t in targets):break
                    stop+=1
            else:require(not offset)
            if stop>=512:self._frontier[rk]=stop
            for idx, m in enumerate(msgs,offset):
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
                                        (rk, idx, str(meta.get('at', ''))[:80], blob, mblob))
                        mid = cur.lastrowid
                    else:
                        c.execute('UPDATE message SET at=?,task=?,meta=? WHERE id=?',
                                  (str(meta.get('at', ''))[:80], blob, mblob, mid))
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
                              (rk, idx, tpos, str(t.get('id', '')), str(t.get('agent', '')), rep,
                               sqlite3.Binary(seal(self.body_key, 'target.meta', (rk, idx, tpos), traw))))
                    self._target_snap[tkey] = (reply, th)
                    stats['targets'] += 1
                for tkey in previous_targets.get(key, ()):
                    if tkey[2] < len(targets):
                        continue
                    reply_changed = True
                    c.execute('DELETE FROM target WHERE room_key=? AND msg_idx=? AND pos=?', (rk, idx, tkey[2]))
                    del self._target_snap[tkey]
                    stats['deleted'] += 1
                if body_changed:
                    self._msg_snap[key] = (task, mh, mid)
                if reply_changed or body_changed:
                    self._index_message(c, mid, m)
                    stats['indexed'] += 1
            # truncated messages
            for key in [k for k in self._msg_snap if k[0] == rk and k[1] >= offset+len(msgs)]:
                mid = self._msg_snap[key][2]
                c.execute('DELETE FROM message WHERE id=?', (mid,))
                c.execute('DELETE FROM target WHERE room_key=? AND msg_idx=?', (rk, key[1]))
                if self._fts:
                    c.execute('DELETE FROM msg_fts WHERE rowid=?', (mid,))
                del self._msg_snap[key]
                for tkey in previous_targets.get(key, ()):
                    del self._target_snap[tkey]
                stats['deleted'] += 1
        for rk in [k for k in self._room_snap if k not in live]:
            if self._fts and self._cold.get(rk):
                c.execute('DELETE FROM msg_fts WHERE rowid IN (SELECT id FROM message WHERE room_key=? AND idx<?)',(rk,self._cold[rk]))
            for key in [k for k in self._msg_snap if k[0] == rk]:
                mid = self._msg_snap.pop(key)[2]
                if self._fts:
                    c.execute('DELETE FROM msg_fts WHERE rowid=?', (mid,))
            for tkey in [k for k in self._target_snap if k[0] == rk]:
                del self._target_snap[tkey]
            c.execute('DELETE FROM message WHERE room_key=?', (rk,))
            c.execute('DELETE FROM target WHERE room_key=?', (rk,))
            c.execute('DELETE FROM room WHERE room_key=?', (rk,))
            self._cold.pop(rk,None)
            for obj in [obj for obj,key in self._room_keys.items() if key==rk]:del self._room_keys[obj]
            self._room_snap.pop(rk, None)
            self._room_sig.pop(rk, None)
            stats['deleted'] += 1

    def _index_message(self, c, mid, m):
        if not self._fts or mid is None:
            return
        tokens = set()
        tokens.update(token_hashes(m.get('task', '')))
        for t in m.get('targets') or []:
            if isinstance(t, dict) and isinstance(t.get('reply'), str):
                tokens.update(token_hashes(t['reply']))
        c.execute('DELETE FROM msg_fts WHERE rowid=?', (mid,))
        if tokens:
            c.execute('INSERT INTO msg_fts(rowid,hashes) VALUES(?,?)', (mid, ' '.join(sorted(tokens))))

    # ── load ───────────────────────────────────────────────────────────
    def _pages(self, query):
        cursor = self.conn.execute(query)
        while batch := cursor.fetchmany(64):
            yield from batch

    def _read_range(self,rk,start,end):
        upper=end if end is not None else 2**63-1
        rows=[]
        ms,ts={},{}
        for mid,idx,task,meta in self.conn.execute('SELECT id,idx,task,meta FROM message WHERE room_key=? AND idx>=? AND idx<? ORDER BY idx',(rk,start,upper)):
            require(idx==start+len(rows))
            task=unseal(self.body_key,'message.task',(rk,idx),task).decode()
            extra=json.loads(unseal(self.body_key,'message.meta',(rk,idx),meta)) if meta else {}
            rows.append(dict(extra,task=task,targets=[]))
            ms[rk,idx]=(task,hashlib.sha256(dump(extra)).digest(),mid)
        if end is not None:require(len(rows)==end-start)
        for idx,pos,reply,meta in self.conn.execute('SELECT msg_idx,pos,reply,meta FROM target WHERE room_key=? AND msg_idx>=? AND msg_idx<? ORDER BY msg_idx,pos',(rk,start,upper)):
            require(0<=idx-start<len(rows))
            targets=rows[idx-start]['targets']
            require(len(targets)==pos)
            key=(rk,idx,pos)
            t=json.loads(unseal(self.body_key,'target.meta',key,meta)) if meta else {}
            digest=hashlib.sha256(dump(t)).digest()
            if reply is not None:t['reply']=unseal(self.body_key,'target.reply',key,reply).decode()
            targets.append(t)
            ts[key]=(t.get('reply'),digest)
        self._msg_snap.update(ms)
        self._target_snap.update(ts)
        return rows

    def remaining(self,room):
        return self._cold.get(self._room_keys.get(id(room)),0)

    def earlier(self,room,count=64):
        rk=self._room_keys.get(id(room))
        end=self._cold.get(rk,0)
        if not end:return 0
        start=max(0,end-count)
        rows=self._read_range(rk,start,end)
        room['list'][:0]=rows
        self._cold[rk]=start
        return len(rows)

    def expand_all(self):
        for room in (self.d.get('history') or {}).get('data',[]):
            self.earlier(room,self.remaining(room))

    def trim_saved(self,room):
        rk=self._room_keys.get(id(room))
        start=self._cold.get(rk,0)
        end=self._frontier.get(rk,0)
        if end<=start:return
        del room['list'][:end-start]
        self._cold[rk]=end
        for cache in (self._msg_snap,self._target_snap):
            for k in list(cache):
                if k[0]==rk and k[1]<end:del cache[k]

    def _load(self,paged=False):
        conn = self.conn
        row = conn.execute("SELECT value FROM meta WHERE key='state'").fetchone()
        if row is None:
            raise StorageError('STATE_MISSING')
        payload = json.loads(unseal(self.body_key, 'meta', (), row[0]).decode('utf8'))
        state = dict(payload['state'])
        kind = payload.get('history_kind')
        extra = dict(payload.get('history_extra') or {})
        rooms = {}
        for rk, pos, name, created, body in conn.execute('SELECT room_key,pos,name,created,body FROM room ORDER BY pos'):
            room = json.loads(unseal(self.body_key, 'room', (rk,), body).decode('utf8'))
            room['list'] = []
            rooms[rk] = room
            self._room_keys[id(room)] = rk
            self._room_sig[rk] = (str(room.get('created', '')), str(room.get('name', '')))
            self._room_snap[rk] = (pos, hashlib.sha256(dump({k: v for k, v in room.items() if k != 'list'})).digest())
        self._frontier=dict(payload.get('settled251') or {})
        if self.conn.execute('SELECT 1 FROM message WHERE room_key NOT IN (SELECT room_key FROM room) LIMIT 1').fetchone():raise StorageError('ORPHAN')
        if self.conn.execute('SELECT 1 FROM target WHERE room_key NOT IN (SELECT room_key FROM room) LIMIT 1').fetchone():raise StorageError('ORPHAN')
        for rk,room in rooms.items():
            offset=self._frontier.get(rk,0) if paged else 0
            require(isinstance(offset,int) and offset>=0)
            if offset:
                require(not room.get('memory_start') and not room.get('cut230'))
                require(conn.execute('SELECT count(*) FROM message WHERE room_key=? AND idx<?',(rk,offset)).fetchone()[0]==offset)
                self._cold[rk]=offset
            room['list']=self._read_range(rk,offset,None)
            if offset:require(room['list'])
        sent = {}
        for uid, at, payload_blob in conn.execute('SELECT uid,at,payload FROM sent'):
            rec = json.loads(unseal(self.body_key, 'sent', (uid,), payload_blob).decode('utf8'))
            sent[uid] = rec
            self._sent_snap[uid] = (at, hashlib.sha256(dump(rec)).digest())
        used = {}
        for uid, received, payload_blob in conn.execute('SELECT uid,received,payload FROM used'):
            val = json.loads(unseal(self.body_key, 'used', (uid,), payload_blob).decode('utf8'))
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

    # ── TTL pruning ────────────────────────────────────────────────────
    def prune(self, force=False):
        now = self._ts()
        if not force and now - self._last_prune < PRUNE_INTERVAL:
            return 0
        self._last_prune = now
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
        if self._ts() - self._last_prune >= PRUNE_INTERVAL:
            try:
                self.prune()
            except sqlite3.Error:
                pass

    # ── search ─────────────────────────────────────────────────────────

    @pp_ops.measured("search")
    def search(self, query, limit=50):
        """Case-insensitive substring search over decrypted message bodies.
        Uses the token-hash FTS5 index to narrow candidates, then verifies by substring on the
        decrypted text. Falls back to a linear scan (LIKE-equivalent) when FTS5 is unavailable or the
        query has no indexable bigram."""
        q = (query or '').strip().casefold()
        if not q or limit <= 0:
            return []
        self.expand_all()
        history = (self.d.get('history') or {}).get('data') or []

        def hit(m):
            if q in (m.get('task') or '').casefold():
                return True
            return any(q in (t.get('reply') or '').casefold() for t in (m.get('targets') or []) if isinstance(t, dict))

        results = []
        hashes = query_hashes(q)
        if self._fts and hashes:
            try:
                # Every matching body must contain each selected bigram. Bound the
                # expression and switch to ordered scanning for dense matches.
                match = ' AND '.join('"' + h + '"' for h in sorted(hashes)[:32])
                rows = self.conn.execute(
                    'SELECT m.room_key,m.idx FROM msg_fts JOIN message m ON m.id=msg_fts.rowid WHERE msg_fts MATCH ? LIMIT 257',
                    (match,)).fetchall()
                if len(rows) > 256:
                    return self._scan_history(history, hit, limit)
                wanted = {}
                for rk, idx in rows:
                    wanted.setdefault(rk, set()).add(idx)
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
        return self._scan_history(history, hit, limit)

    @staticmethod
    def _scan_history(history, hit, limit):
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
        try:
            self.conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        except sqlite3.Error:
            pass
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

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
                store._write_history(c, stats)
                store._write_meta(c, force=True)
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
            os.replace(tmp, path)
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


def open_owner(vault_path, *, clock=None,paged=False):
    """Open the Owner profile: existing store, migrated legacy vault, or a new store.
    A failed migration keeps the legacy vault and returns it unchanged (Vault fallback)."""
    vault_path = Path(vault_path)
    db = store_path(vault_path)
    if db.exists():
        return Store.open(db, clock=clock,paged=paged)
    if vault_path.exists():
        try:
            return Store.open(db, migrate_from=vault_path, clock=clock)
        except MigrationError:
            return secure.Vault(vault_path)
    return Store.create(db, new='Owner', clock=clock)
