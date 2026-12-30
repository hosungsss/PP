"""Security boundary for 빨리빨리 0.5. Only local profiles hold private keys."""
import base64, hashlib, json, os, re, secrets, sys, tempfile, time, uuid
from pathlib import Path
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

def device(h,create=False):
    require(h.get('v')==4 and valid(h.get('account')))
    if sys.platform=='darwin':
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
            self.h=dict(mode='macos' if sys.platform=='darwin' else 'windows',account=new_id(),v=4)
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

# Heuristics only. No text or matched values are logged.
PRIVATE=re.compile(r'(?i)-----BEGIN [^-\n]*PRIVATE KEY|(?:sk-|gh[pousr]_|github_pat_|AKIA|AIza|xox[baprs]-)[\w-]{8,}|(?:password|passwd|secret|api[_ -]?key|token|비밀번호|인증키)\s*["\x27]?\s*[:=]\s*\S|bearer\s+\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)(?:\d{6}[- ]?[1-8]\d{6}|(?:\+82[- ]?10|01[016789])[- ]?\d{3,4}[- ]?\d{4}|(?:\d[ -]?){15}\d)(?!\d)')
RISK=re.compile(r'(?i)ignore.{0,40}(?:previous|instructions)|system prompt|이전.{0,15}무시|지시.{0,12}무시|명령.{0,10}실행|<script|powershell|curl\s+|git\s+push|비밀.{0,12}전송')
def screen(text):
    import unicodedata
    require(isinstance(text,str) and 0<len(text.strip()) and len(text)<=50000)
    t=unicodedata.normalize('NFKC',text)
    require(not PRIVATE.search(t),'SENSITIVE')
    require(not RISK.search(t),'REVIEW')

def envelope(v,peer,uid,text,parent=''):
    owner=v.d['name']=='Owner'
    require(valid(uid) and owner==(parent=='') and owner==(peer!='Owner'))
    require(len(text)<=(10000 if owner else 50000))
    screen(text)
    pub=v.d['peers'][peer]
    key=AESGCM.generate_key(bit_length=256)
    h=dict(v=3,id=uid,kind='request' if owner else 'reply',src=digest(v.public()),dst=digest(pub),
           at=timestamp(),parent=parent,wrapped=enc(SealedBox(PublicKey(dec(pub['box']))).encrypt(key)))
    packet=dict(h=h,c=protect(key,text.encode(),dump(h)))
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
    screen(text)
    return text
