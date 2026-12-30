"""Security boundary for 빨리빨리 0.5. Only local profiles hold private keys."""
import base64, hashlib, json, os, re, secrets, sys, tempfile, time, uuid
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from nacl.public import PrivateKey, PublicKey, SealedBox
from nacl.signing import SigningKey, VerifyKey
import screening
from screening import MASK  # noqa: F401 - 기존 이름 유지

def require(ok, reason='INVALID'):
    if not ok:
        raise ValueError(reason)

def dump(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()

def enc(b):
    return base64.b64encode(b).decode()

def dec(s):
    return base64.b64decode(s,validate=True)

def digest(x):
    return hashlib.sha256(dump(x)).hexdigest()

def timestamp():
    return int(time.time())

def new_id():
    return str(uuid.uuid4())

def valid(x):
    return isinstance(x,str) and re.fullmatch(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}',x)

def name_ok(x):
    return isinstance(x,str) and re.fullmatch(r'[A-Za-z0-9가-힣_-]{1,24}',x)

def protect(key,data,aad):
    nonce=os.urandom(12)
    return enc(nonce+AESGCM(key).encrypt(nonce,data,aad))

def recover(key,text,aad):
    raw=dec(text)
    return AESGCM(key).decrypt(raw[:12],raw[12:],aad)

SKEW=300            # 두 기기의 시각 차이로 허용하는 초
LIFETIME=86400      # 요청과 회신의 유효 시간
REPLAY_KEEP=2*LIFETIME

def wipe(buf):
    """Overwrite a bytearray in place. Python copies of the same key (str, bytes) are not reachable from here."""
    if isinstance(buf,bytearray):
        for i in range(len(buf)):buf[i]=0

def keystore(h):
    """OS key store backend and entry name for a profile header."""
    require(h.get('v')==4 and valid(h.get('account')))
    if sys.platform.startswith('linux'):
        require(h.get('mode')=='linux')
        from keyring.backends.SecretService import Keyring as Backend
    elif sys.platform=='darwin':
        require(h.get('mode')=='macos')
        from keyring.backends.macOS import Keyring as Backend
    else:
        require(sys.platform=='win32' and h.get('mode')=='windows')
        from keyring.backends.Windows import WinVaultKeyring as Backend
    return Backend(),'Ppalli063-'+h['account'],h['account']

def forget_device(h):
    """Delete a device key from the OS key store. Files encrypted under it can never be opened again."""
    store,service,account=keystore(h)
    store.delete_password(service,account)

def device(h,create=False):
    store,service,account=keystore(h)
    if create:
        require(store.get_password(service,account) is None)
        key=os.urandom(32)
        store.set_password(service,account,enc(key))
    raw=dec(store.get_password(service,account))
    require(len(raw)==32 and (not create or secrets.compare_digest(raw,key)))
    return raw

def sync_dir(folder):
    """Persist a rename or a new file name (POSIX). Windows has no equivalent for directories."""
    if os.name=='nt':return
    try:fd=os.open(folder,os.O_RDONLY)
    except OSError:return
    try:os.fsync(fd)
    except OSError:pass
    finally:os.close(fd)

def _temporary(path,raw):
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.ppalli-',suffix='.tmp',delete=False) as f:
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            os.unlink(f.name)
            raise
    return f.name

def replace(source,target):
    """os.replace that waits briefly when Windows reports the target as in use (virus scanner, indexer)."""
    for wait in (.05,.1,.2,.4,0):
        try:
            os.replace(source,target)
            return
        except PermissionError:
            if os.name!='nt' or not wait:raise
            time.sleep(wait)

def atomic(path,raw):
    """Replace path with raw: readers see the old or the new content, never a part of it."""
    name=_temporary(path,raw)
    try:replace(name,path)
    except BaseException:
        os.unlink(name)
        raise
    sync_dir(path.parent)

def create(path,raw):
    """Create path with its full content or raise FileExistsError. Readers never see a partial file."""
    name=_temporary(path,raw)
    try:
        if os.name=='nt':os.rename(name,path)
        else:
            try:os.link(name,path)
            except FileExistsError:raise
            except OSError:
                # 하드링크가 없는 파일 시스템: 배타적으로 만들고 실패하면 지운다
                with path.open('xb') as f:
                    try:
                        f.write(raw);f.flush();os.fsync(f.fileno())
                    except BaseException:
                        f.close();path.unlink(missing_ok=True)
                        raise
    finally:
        try:os.unlink(name)
        except FileNotFoundError:pass
    sync_dir(path.parent)

def purge_keys(d,now):
    """Drop retired private keys and previous peer keys whose grace period is over. True when changed."""
    changed=False
    old=d.get('retired_keys') or []
    left=[k for k in old if now<k['until']]
    if len(left)!=len(old):d['retired_keys']=left;changed=True
    for name,keys in list((d.get('peer_prev') or {}).items()):
        left=[k for k in keys if now<k['until']]
        if len(left)!=len(keys):
            changed=True
            if left:d['peer_prev'][name]=left
            else:del d['peer_prev'][name]
    return changed

def purge_replay(d,now):
    """Forget handled request IDs once their message can no longer be accepted.

    The newest forgotten send time becomes a floor, and unpack() refuses anything at or below it. The
    guard therefore still holds when the clock is set back after the IDs are gone."""
    seen=d.get('used_at') or {}
    stale=[uid for uid,at in seen.items() if now-at>REPLAY_KEEP]
    for uid in stale:
        d['replay_floor']=max(d.get('replay_floor',0),seen.pop(uid))
        for table in ('used','granted','gemini_attempts'):(d.get(table) or {}).pop(uid,None)
    return bool(stale)

def handled(v,x):
    """Remember when a handled request was sent, so that its ID can be forgotten safely later."""
    v.d.setdefault('used_at',{})[x['id']]=x['packet']['h']['at']

class Vault:
    def __init__(self,path,*,new=None):
        self.path=path
        require(not path.is_symlink())
        if new:
            require(not path.exists() and name_ok(new))
            self.h=dict(mode='linux' if sys.platform.startswith('linux') else 'macos' if sys.platform=='darwin' else 'windows',account=new_id(),v=4)
            self.key=bytearray(device(self.h,True))
            self.d=dict(name=new,sign=enc(bytes(SigningKey.generate())),box=enc(bytes(PrivateKey.generate())),
                        peers={},used={},sent={},audit=[],history=None,route=None)
            self.event('created')
        else:
            blob=json.loads(path.read_bytes())
            self.h=blob['header']
            self.key=bytearray(device(self.h))
            self.d=json.loads(recover(self.key,blob['blob'],dump(self.h)))
            if self.d['name']!='Owner':purge_replay(self.d,timestamp())
            purge_keys(self.d,timestamp())
            self.event('unlocked')

    def event(self,action,uid=''):
        require(self.key is not None,'CLOSED')
        log=self.d['audit']
        log.append([timestamp(),action,uid if valid(uid) else ''])
        del log[:-5000]
        try:
            atomic(self.path,dump(dict(header=self.h,blob=protect(self.key,dump(self.d),dump(self.h)))))
        except Exception:
            raise SystemExit('금고 저장 실패 · 작업을 중단했습니다.')

    def close(self):
        """Overwrite the device key held by this object and drop the decrypted state."""
        wipe(self.key)
        self.key=None
        self.d={}

    def rotate_device(self):
        """Move the profile to a new device key. The old key stays in the OS store until it is retired,
        because earlier backups need it. Nothing changes on disk unless the new file reads back."""
        before=(self.h,self.key,dict(self.d))
        header=dict(self.h,account=new_id())
        key=bytearray(device(header,True))
        try:
            self.d['old_devices']=(self.d.get('old_devices') or [])+[dict(self.h,at=timestamp())]
            raw=dump(dict(header=header,blob=protect(key,dump(self.d),dump(header))))
            require(recover(key,json.loads(raw)['blob'],dump(header))==dump(self.d))
            atomic(self.path,raw)
        except BaseException:
            self.h,self.key,self.d=before
            wipe(key)
            try:forget_device(header)
            except Exception:pass  # 쓰이지 않는 새 키가 남을 뿐, 원래 오류를 그대로 알린다
            raise
        self.h,self.key=header,key
        wipe(before[1])
        self.event('device_key_rotated')

    def public(self):
        return dict(name=self.d['name'],sign=enc(bytes(SigningKey(dec(self.d['sign'])).verify_key)),
                    box=enc(bytes(PrivateKey(dec(self.d['box'])).public_key)))

    def trust(self,p):
        require(set(p)=={'name','sign','box'} and name_ok(p['name']))
        require((p['name']=='Owner')!=(self.d['name']=='Owner'))
        require(p['name'] not in self.d['peers'])
        VerifyKey(dec(p['sign']))
        PublicKey(dec(p['box']))
        require(all(p['sign']!=v['sign'] and p['box']!=v['box'] for v in self.d['peers'].values()))
        require(digest(p) not in (self.d.get('revoked') or []),'REVOKED')
        self.d['peers'][p['name']]=p
        self.event('peer_added')

    def backup_dict(self):
        return json.loads(self.path.read_bytes())

    def backup_bytes(self):
        return self.path.read_bytes()

LABELS={'PRIVATE_KEY':'개인키','SECRET':'비밀키·토큰','RESIDENT_ID':'주민등록번호','CARD':'카드번호',
        'EMAIL':'이메일 주소','PHONE':'전화번호','REVIEW':'명령·지시 문구'}

class Screened(str):
    """Plain str that also carries screening findings in .flags: {'high': [...], 'caution': [...], 'review': bool}."""
    flags=None
    def __new__(cls,text,flags=None):
        obj=super().__new__(cls,text)
        obj.flags=flags or dict(high=[],caution=[],review=False)
        return obj

def findings(text):
    f=screening.analyze(text)
    return dict(high=f['high'],caution=f['caution'],review=bool(f['block'] or f['note']))

def refusal(text):
    """Reason code for text that must not be sent ('SENSITIVE' / 'REVIEW'), or '' when it may go out."""
    f=screening.analyze(text)
    return 'SENSITIVE' if f['high'] else 'REVIEW' if f['block'] else ''

def screen(text):
    """Strict boundary check for outgoing text. High-risk secrets raise ValueError('SENSITIVE'); wording
    that tries to override the receiver's instructions or run on arrival raises ValueError('REVIEW').
    Contact details and ordinary command examples do not block; contact details are returned as a list."""
    require(isinstance(text,str) and 0<len(text.strip()) and len(text)<=50000)
    f=screening.analyze(text)
    require(not f['high'],'SENSITIVE')
    require(not f['block'],'REVIEW')
    return f['caution']

def _ordered(names):
    return [n for n in LABELS if n in names]

def mask(text):
    """Replace high-risk spans with MASK. Returns (masked_text, categories). Other characters are untouched."""
    return screening.mask(text)

def review_reply(text):
    """Screening for text that arrives from a peer, CLI or adapter. It never raises and never discards
    the reply: high-risk spans are masked, while emails, phone numbers and instruction-like wording are
    kept intact and only flagged in .flags so the UI can show a warning badge."""
    require(isinstance(text,str) and len(text)<=50000)
    base=text.flags if isinstance(text,Screened) and isinstance(text.flags,dict) else dict(high=[],caution=[],review=False)
    masked,high=mask(text)
    f=findings(masked)
    flags=dict(high=_ordered(set(high)|set(base.get('high') or [])),
               caution=_ordered(set(f['caution'])|set(base.get('caution') or [])),
               review=bool(f['review'] or base.get('review')))
    return Screened(masked,flags)

def warn_block(flags):
    """Compact, JSON-safe warning record (or None) for storage next to a reply."""
    if not flags:return None
    out={k:v for k,v in (('high',_ordered(set(flags.get('high') or []))),('caution',_ordered(set(flags.get('caution') or []))),('review',bool(flags.get('review')))) if v}
    return out or None

def warnings_text(warn):
    """Short Korean description shown as a badge next to a flagged reply."""
    if not warn:return ''
    parts=[]
    if warn.get('high'):parts.append('민감정보 일부 가림('+', '.join(LABELS.get(x,x) for x in warn['high'])+')')
    if warn.get('caution'):parts.append('주의: '+', '.join(LABELS.get(x,x) for x in warn['caution'])+' 포함')
    if warn.get('review'):parts.append('지시 문구 포함')
    return ' · '.join(parts)

def envelope(v,peer,uid,text,parent=''):
    owner=v.d['name']=='Owner'
    require(valid(uid) and owner==(parent=='') and owner==(peer!='Owner'))
    require(len(text)<=(10000 if owner else 50000))
    if owner:
        screen(text)  # 질문은 고위험 비밀·지시 문구를 엄격히 차단
        warn=None
    else:
        text=review_reply(text)  # 회신은 가림·경고로 보존하고 유실시키지 않는다
        warn=warn_block(getattr(text,'flags',None))
    pub=v.d['peers'][peer]
    key=AESGCM.generate_key(bit_length=256)
    h=dict(v=3,id=uid,kind='request' if owner else 'reply',src=digest(v.public()),dst=digest(pub),
           at=timestamp(),parent=parent,wrapped=enc(SealedBox(PublicKey(dec(pub['box']))).encrypt(key)))
    if warn:h['warn']=warn
    packet=dict(h=h,c=protect(key,str(text).encode(),dump(h)))
    sig=SigningKey(dec(v.d['sign'])).sign(dump(packet)).signature
    return dict(id=uid,packet=packet,sig=enc(sig))

def peer_keys(v,name,now):
    """Public keys accepted from a peer, by fingerprint: the registered one and any still in grace."""
    keys=[v.d['peers'][name]]+[k['key'] for k in (v.d.get('peer_prev') or {}).get(name,[]) if now<k['until']]
    return {digest(k):k for k in keys}

def own_boxes(v,now):
    """Private box keys this profile still accepts, by the fingerprint of the matching public profile."""
    out={k['fp']:k['box'] for k in v.d.get('retired_keys') or [] if now<k['until']}
    out[digest(v.public())]=v.d['box']
    return out

def unpack(v,x,uid,peer,parent=''):
    require(set(x)=={'packet','id','sig'} and valid(uid) and x['id']==uid)
    p=x['packet']
    h=p['h']
    now=timestamp()
    # 헤더의 지문은 등록했거나 교체 유예 중인 키 가운데 하나를 고르는 데만 쓰고, 서명 검증 뒤에 신뢰한다.
    pub=peer_keys(v,peer,now).get(h['src'])
    box=own_boxes(v,now).get(h['dst'])
    require(pub is not None and box is not None)
    VerifyKey(dec(pub['sign'])).verify(dump(p),dec(x['sig']))
    owner=v.d['name']=='Owner'
    require(h['v']==3 and h['id']==uid)
    require(h['kind']==('reply' if owner else 'request') and h['parent']==parent)
    require(type(h['at']) is int)
    require(now-h['at']>=-SKEW,'CLOCK')
    require(now-h['at']<LIFETIME,'EXPIRED')
    require(uid not in v.d['used'] and (owner or h['at']>v.d.get('replay_floor',0)),'REPLAY')
    key=SealedBox(PrivateKey(dec(box))).decrypt(dec(h['wrapped']))
    text=recover(key,p['c'],dump(h)).decode()
    if owner:
        out=review_reply(text)
        warn=h.get('warn') if isinstance(h.get('warn'),dict) else {}
        return Screened(str(out),dict(high=_ordered(set(out.flags['high'])|set(warn.get('high') or [])),
                                      caution=_ordered(set(out.flags['caution'])|set(warn.get('caution') or [])),
                                      review=bool(out.flags['review'] or warn.get('review'))))
    screen(text)
    return text
