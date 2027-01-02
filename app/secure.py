"""Security boundary for 빨리빨리 0.5. Only local profiles hold private keys."""
import base64, hashlib, json, os, re, secrets, sys, tempfile, time, unicodedata, uuid
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from nacl.public import PrivateKey, PublicKey, SealedBox
from nacl.signing import SigningKey, VerifyKey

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
    # IDs appear in copyable MCP instructions. Never relax screening for user text.
    for _ in range(16):
        candidate=str(uuid.uuid4())
        if not findings(candidate)['high']:return candidate
    raise ValueError('ID_GENERATION_FAILED')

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

def device(h,create=False):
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
    store=Backend()
    account=h['account']
    service='Ppalli063-'+account
    if create:
        require(store.get_password(service,account) is None)
        key=os.urandom(32)
        store.set_password(service,account,enc(key))
    raw=dec(store.get_password(service,account))
    require(len(raw)==32 and (not create or secrets.compare_digest(raw,key)))
    return raw

def atomic(path,raw):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)

class Vault:
    def __init__(self,path,*,new=None):
        self.path=path
        require(not path.is_symlink())
        if new:
            require(not path.exists() and name_ok(new))
            self.h=dict(mode='linux' if sys.platform.startswith('linux') else 'macos' if sys.platform=='darwin' else 'windows',account=new_id(),v=4)
            self.key=device(self.h,True)
            self.d=dict(name=new,sign=enc(bytes(SigningKey.generate())),box=enc(bytes(PrivateKey.generate())),
                        peers={},used={},sent={},audit=[],history=None,route=None)
            self.event('created')
        else:
            blob=json.loads(path.read_bytes())
            self.h=blob['header']
            self.key=device(self.h)
            self.d=json.loads(recover(self.key,blob['blob'],dump(self.h)))
            self.event('unlocked')

    def event(self,action,uid=''):
        log=self.d['audit']
        log.append([timestamp(),action,uid if valid(uid) else ''])
        del log[:-5000]
        try:
            atomic(self.path,dump(dict(header=self.h,blob=protect(self.key,dump(self.d),dump(self.h)))))
        except Exception:
            raise SystemExit('금고 저장 실패 · 작업을 중단했습니다.')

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
        self.d['peers'][p['name']]=p
        self.event('peer_added')

    def backup_dict(self):
        return json.loads(self.path.read_bytes())

    def backup_bytes(self):
        return self.path.read_bytes()

# Heuristics only. No text or matched values are logged. Values are never stored or reported.
# High-risk: secrets and identifiers that must never leave the device or be repeated in a reply.
HIGH_RISK=(
    ('PRIVATE_KEY',re.compile(r'(?is)-----BEGIN [^-\n]{0,60}PRIVATE KEY-----.*?-----END [^-\n]{0,60}PRIVATE KEY-----|-----BEGIN [^-\n]*PRIVATE KEY')),
    ('SECRET',re.compile(r'(?i)(?:sk-|gh[pousr]_|github_pat_|AKIA|AIza|xox[baprs]-)[\w-]{8,}|(?:password|passwd|secret|api[_ -]?key|token|비밀번호|인증키)\s*["\x27]?\s*[:=]\s*\S|bearer\s+\S+')),
    ('RESIDENT_ID',re.compile(r'(?<!\d)\d{6}[- ]?[1-8]\d{6}(?!\d)')),
    ('CARD',re.compile(r'(?<!\d)(?:\d[ -]?){15}\d(?!\d)')),
)
# Caution: ordinary contact details that appear in normal answers. Never block; keep the text and flag it.
CAUTION=(
    ('EMAIL',re.compile(r'(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}')),
    ('PHONE',re.compile(r'(?<!\d)(?:\+82[- ]?10|01[016789])[- ]?\d{3,4}[- ]?\d{4}(?!\d)')),
)
RISK=re.compile(r'(?i)ignore.{0,40}(?:previous|instructions)|system prompt|이전.{0,15}무시|지시.{0,12}무시|명령.{0,10}실행|<script|powershell|curl\s+|git\s+push|비밀.{0,12}전송')
LABELS={'PRIVATE_KEY':'개인키','SECRET':'비밀키·토큰','RESIDENT_ID':'주민등록번호','CARD':'카드번호',
        'EMAIL':'이메일 주소','PHONE':'전화번호','REVIEW':'명령·지시 문구'}
MASK='[가림]'

class Screened(str):
    """Plain str that also carries screening findings in .flags: {'high': [...], 'caution': [...], 'review': bool}."""
    flags=None
    def __new__(cls,text,flags=None):
        obj=super().__new__(cls,text)
        obj.flags=flags or dict(high=[],caution=[],review=False)
        return obj

def findings(text):
    t=unicodedata.normalize('NFKC',text)
    return dict(high=[name for name,pat in HIGH_RISK if pat.search(t)],
                caution=[name for name,pat in CAUTION if pat.search(t)],
                review=bool(RISK.search(t)))

def screen(text):
    """Strict boundary check. High-risk secrets raise ValueError('SENSITIVE'); instruction-like text
    raises ValueError('REVIEW'). Emails and phone numbers do not block any more: they are returned
    as a caution list so the caller can keep the full text and attach a warning badge."""
    require(isinstance(text,str) and 0<len(text.strip()) and len(text)<=50000)
    f=findings(text)
    require(not f['high'],'SENSITIVE')
    require(not f['review'],'REVIEW')
    return f['caution']

def _ordered(names):
    return [n for n in LABELS if n in names]

def _spans(t):
    found=[]
    for name,pat in HIGH_RISK:
        for m in pat.finditer(t):
            if m.end()>m.start():found.append((m.start(),m.end(),name))
    found.sort(key=lambda s:(s[0],-(s[1]-s[0])))
    out=[]
    for s,e,name in found:
        if out and s<out[-1][1]:continue
        out.append((s,e,name))
    return out

def mask(text):
    """Replace high-risk spans with MASK. Returns (masked_text, categories). Text itself is never dropped."""
    t=unicodedata.normalize('NFKC',text)
    spans=_spans(t)
    if not spans:return text,[]
    parts=[];last=0;cats=[]
    for s,e,name in spans:
        parts.append(t[last:s]);parts.append(MASK);last=e
        if name not in cats:cats.append(name)
    parts.append(t[last:])
    return ''.join(parts),_ordered(cats)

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

def unpack(v,x,uid,peer,parent=''):
    require(set(x)=={'packet','id','sig'} and valid(uid) and x['id']==uid)
    pub=v.d['peers'][peer]
    p=x['packet']
    VerifyKey(dec(pub['sign'])).verify(dump(p),dec(x['sig']))
    h=p['h']
    owner=v.d['name']=='Owner'
    require(h['v']==3 and h['id']==uid and h['src']==digest(pub) and h['dst']==digest(v.public()))
    require(h['kind']==('reply' if owner else 'request') and h['parent']==parent)
    require(type(h['at']) is int and -60<=timestamp()-h['at']<86400,'EXPIRED')
    require(uid not in v.d['used'],'REPLAY')
    key=SealedBox(PrivateKey(dec(v.d['box']))).decrypt(dec(h['wrapped']))
    text=recover(key,p['c'],dump(h)).decode()
    if owner:
        out=review_reply(text)
        warn=h.get('warn') if isinstance(h.get('warn'),dict) else {}
        return Screened(str(out),dict(high=_ordered(set(out.flags['high'])|set(warn.get('high') or [])),
                                      caution=_ordered(set(out.flags['caution'])|set(warn.get('caution') or [])),
                                      review=bool(out.flags['review'] or warn.get('review'))))
    screen(text)
    return text
