"""Rule set for outgoing questions and incoming replies. Pure functions, standard library only.

The text is looked at through several *views* so that a value cannot be hidden by formatting, while
every hit is mapped back to the original characters so that only the hit itself is masked:

- canonical view: NFKC per character cluster, invisible/format characters removed, digits unified and
  Latin look-alikes folded;
- collapsed view: runs of single characters separated by spaces or punctuation ("p a s s w o r d");
- decoded view: base64/base64url, hex, percent-encoding, backslash and numeric character escapes
  (nested up to MAX_DEPTH).

A keyword such as ``token:`` alone is not a finding. The value next to it is classified first, so code
references, placeholders, type names and ordinary sentences pass. These are still heuristics: they
reduce accidental disclosure and are not a guarantee. Matched values are never logged or stored.
"""
import base64
import binascii
import html
import re
import unicodedata
from urllib.parse import unquote

MASK = '[가림]'
MAX_DEPTH = 3
ORDER = ('PRIVATE_KEY', 'SECRET', 'RESIDENT_ID', 'CARD')

# ── views ──────────────────────────────────────────────────────────────
_FOLD = str.maketrans(
    'авекмнорстухіјѕһԁԛԝАВЕКМНОРСТУХІЈЅΑΒΕΖΗΙΚΜΝΟΡΤΥΧοαρνι',
    'abekmhopctyxijshdqwABEKMHOPCTYXIJSABEZHIKMNOPTYXoapvi')
_INVISIBLE = {0x034F, 0x115F, 0x1160, 0x3164, 0xFFA0, 0x180B, 0x180C, 0x180D}


def _invisible(ch):
    code = ord(ch)
    if code in _INVISIBLE or 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF:
        return True
    category = unicodedata.category(ch)
    return category == 'Cf' or (category == 'Cc' and ch not in '\t\r\n')


def _joins(ch):
    """True when the character composes with the previous one (accents, Hangul vowels and finals)."""
    return 0x1161 <= ord(ch) <= 0x11FF or unicodedata.combining(ch) != 0


class View:
    """Text plus, for every character, the [start, end) range it came from in the original."""
    __slots__ = ('text', 'starts', 'ends')

    def __init__(self, text, starts=None, ends=None):
        self.text = text
        self.starts = starts
        self.ends = ends

    def span(self, start, end):
        if self.starts is None or self.ends is None:
            return start, end
        return self.starts[start], self.ends[end - 1]


def canonical(text):
    if text.isascii() and text.isprintable():
        return View(text)
    out, starts, ends = [], [], []
    i, size = 0, len(text)
    while i < size:
        j = i + 1
        while j < size and not text[j].isascii() and _joins(text[j]):
            j += 1
        chunk = text[i:j]
        if not chunk.isascii():
            chunk = unicodedata.normalize('NFKC', chunk).translate(_FOLD)
        for ch in chunk:
            if _invisible(ch):
                continue
            if not ch.isascii() and unicodedata.category(ch) == 'Nd':
                ch = str(unicodedata.digit(ch))
            out.append(ch)
            starts.append(i)
            ends.append(j)
        i = j
    return View(''.join(out), starts, ends)


_SPACED = re.compile(r'(?<!\S)(?:\S[ \t\r\n]{1,3}){5,}\S(?!\S)|(?<!\w)(?:[^\W_][.\-_|*·]){5,}[^\W_](?!\w)')
_GAP = re.compile(r'\s+')


def _collapsed(view):
    """The whole text with letter-spaced runs closed up, or None when there are none. A gap wider than
    the narrowest one in the run is a word boundary and stays as one space."""
    t = view.text
    drop = set()
    for m in _SPACED.finditer(t):
        gaps = [(g.start() + m.start(), g.end() + m.start()) for g in _GAP.finditer(m.group())]
        if not gaps:
            drop.update(range(m.start() + 1, m.end(), 2))
            continue
        narrow = min(e - s for s, e in gaps)
        for s, e in gaps:
            drop.update(range(s if e - s == narrow else s + 1, e))
    if not drop:
        return None
    keep = [i for i in range(len(t)) if i not in drop]
    spans = [view.span(i, i + 1) for i in keep]
    return View(''.join(t[i] for i in keep), [s for s, _ in spans], [e for _, e in spans])


# ── secrets ────────────────────────────────────────────────────────────
_KEY_BEGIN = re.compile(r'(?i)-----BEGIN [^-\n]{0,60}PRIVATE KEY(?: BLOCK)?(?:-----)?')
_KEY_END = re.compile(r'(?i)-----END [^-\n]{0,60}PRIVATE KEY(?: BLOCK)?-----')
_KEY_BODY = re.compile(r'(?:[ \t]*\r?\n[ \t]*[A-Za-z0-9+/=:,. -]{1,120})*')

_TOKENS = tuple(re.compile(p) for p in (
    r'(?<![A-Za-z0-9])(?:gh[pousr]_|github_pat_)(?=[A-Za-z_]{0,40}[0-9])[A-Za-z0-9_]{8,255}',
    r'(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Za-z])',
    r'(?<![A-Za-z0-9])AIza[A-Za-z0-9_-]{20,60}',
    r'(?<![A-Za-z0-9])xox[abeprs]-(?=[A-Za-z-]{0,40}[0-9])[A-Za-z0-9-]{10,255}',
    r'(?<![A-Za-z0-9])(?:glpat-|npm_|hf_|[rs]k_(?:live|test)_)(?=[A-Za-z_-]{0,40}[0-9])[A-Za-z0-9_-]{16,255}',
    r'(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]{8,4000}\.[A-Za-z0-9_-]{8,8000}\.[A-Za-z0-9_-]{8,2000}',
))
_SK = re.compile(r'(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{8,255}')
# prefix, characters still needed after the prefix, allowed alphabet
_SPLIT = (
    (re.compile(r'(?<![A-Za-z0-9])gh[pousr]_'), 36, re.compile(r'[A-Za-z0-9]')),
    (re.compile(r'(?<![A-Za-z0-9])(?:AKIA|ASIA)'), 16, re.compile(r'[A-Z0-9]')),
    (re.compile(r'(?<![A-Za-z0-9])AIza'), 35, re.compile(r'[A-Za-z0-9_-]')),
    (re.compile(r'(?<![A-Za-z0-9_-])sk-(?:proj-|ant-)?'), 32, re.compile(r'[A-Za-z0-9_-]')),
)
_KEYWORD = (r'password|passwd|passphrase|pwd|(?:client|secret|access|private|api)[_ -]?(?:secret|key)|secret|token'
            r'|비밀번호|패스워드|인증키|시크릿')
_TYPE = r'(?:str|bytes|string|text|SecretStr|Optional\[[^\]\n]{1,20}\])'
_ASSIGN = re.compile(
    r'(?i)(?P<key>' + _KEYWORD + r')["\x27`]?[ \t]{0,4}'
    r'(?P<sep>:[ \t]{0,4}' + _TYPE + r'(?:[ \t]?\|[ \t]?None)?[ \t]{0,4}=(?!=)|:=|=>|[:=](?!=))'
    r'(?P<gap>[ \t]{0,8}(?:\r?\n[ \t]{0,16})?)'
    r'(?:"(?P<dq>[^"\n]{0,300})"|\x27(?P<sq>[^\x27\n]{0,300})\x27|`(?P<bq>[^`\n]{0,300})`|(?P<raw>[^\s,;]{1,300}))')
_BEARER = re.compile(r'(?i)(?P<auth>authorization["\x27]?[ \t]{0,4}[:=][ \t]{0,4}["\x27]?)?(?<![A-Za-z])(?P<kind>bearer|basic)[ \t]{1,4}(?P<value>[A-Za-z0-9._~+/=-]{6,4000})')
_URL_CRED = re.compile(r'(?i)(?<![a-z0-9+.-])[a-z][a-z0-9+.-]{1,20}://[^/\s:@]{0,100}:(?P<value>[^/\s@]{1,200})@')

_PLACEHOLDER = re.compile(
    r'(?i)^(?:none|null|nil|undefined|true|false|n/?a|tbd|todo|required|optional|example|sample|dummy|placeholder|redacted|hidden|masked'
    r'|your[-_ ].*|<.*>?|\[.*\]?|\{.*\}?|\$\{.*|\$\(.*|%[sdr(].*|\*+.*)$')
_ENV_REF = re.compile(r'^\$[A-Z_][A-Z0-9_]*$|^%[A-Z_][A-Z0-9_]*%$|^\$[a-z_]+(?:->|\[).*$|^\$env:\w+$')
_TYPE_NAME = re.compile(r'(?i)^(?:str|string|bytes|int|integer|bool|boolean|float|number|text|char|varchar(?:\(\d+\))?|any|object|uuid|secretstr|optional\[.*)$')
_CODE_REF = re.compile(r'^(?:await|new|self|this)?\.?[A-Za-z_][\w.]*[\[(].*$|^[A-Za-z_]+(?:\.[A-Za-z_]+)+$')
_NAME_REF = re.compile(
    r'(?i)^(?:(?:user|new|old|current|my|the|db|raw|hashed|encrypted|input|default|access|refresh|auth|api|client|csrf|id|session|bot|jwt|next|page)[_-]?)?'
    r'(?:password|passwd|passphrase|pwd|token|secret|key|api_?key)$|^(?:value|input|args|kwargs|data|request|response|params|env|config)$')
_PROSE = frozenset('a an the this that these those it its is are was must should shall can may will used use uses using for to of in on at by with and or not no any all '
                   'your my our his her their if when where which what how see enter type at minimum maximum returns return contains invalid expired missing please do does'.split())
_QUANTITY = re.compile(r'^\d+(?:[.,]\d+)?[ \t]*(?:[~\-][ \t]*\d+)?[ \t]*(?:자리|글자|자|개|회|번|분|초|시간|일|주|월|년|바이트|비트|차|단계|만|천|억|%)')
_HANGUL = re.compile(r'[가-힣]')
_ASCII_WORD = re.compile(r'[A-Za-z0-9]')


def _harmless(key, sep, value, quoted, rest):
    """Decide whether the value next to a secret keyword is clearly not a secret itself."""
    v = value.strip() if quoted else value.strip().rstrip('.)]}>"\x27')
    if not v or len(set(v)) == 1:
        return True
    if _PLACEHOLDER.match(v) or _ENV_REF.match(v) or _TYPE_NAME.match(v) or _NAME_REF.match(v):
        return True
    if not quoted and (_CODE_REF.match(value) or v in ('await', 'new', 'yield', 'lambda')):
        return True
    if not _ASCII_WORD.search(v):
        # 한글 설명문이나 기호만 있는 값. 기호만으로 된 6자 이상 값은 비밀번호로 본다.
        return bool(_HANGUL.search(v)) or len(v) < 6
    if _QUANTITY.match(v):
        return True
    if key.lower() == 'token' and re.fullmatch(r'\d{1,5}', v):
        return True
    if not quoted and sep.startswith(':') and v.lower() in _PROSE and re.match(r'[ \t]+[^\W\d_]', rest):
        return True
    return False


def _private_keys(t):
    pos = 0
    closing = True
    while True:
        m = _KEY_BEGIN.search(t, pos)
        if not m:
            return
        end = _KEY_END.search(t, m.end()) if closing else None
        if end:
            stop = end.end()
        else:
            closing = False
            body = _KEY_BODY.match(t, m.end())
            stop = body.end() if body else m.end()
        yield m.start(), stop, 'PRIVATE_KEY'
        pos = stop


def _split_token(t):
    """Known fixed-length credentials broken up by spaces or line breaks."""
    for prefix, need, alphabet in _SPLIT:
        for m in prefix.finditer(t):
            got, gap, i = [], 0, m.end()
            chunks = ['']
            while i < len(t) and len(got) < need:
                ch = t[i]
                if alphabet.match(ch):
                    if gap:
                        chunks.append('')
                    gap = 0
                    got.append(ch)
                    chunks[-1] += ch
                elif ch.isspace() and gap < 3:
                    gap += 1
                else:
                    break
                i += 1
            if len(got) < need or sum(c.isdigit() for c in got) < 2:
                continue
            words = [c for c in chunks if len(c) >= 3 and re.fullmatch(r'[A-Z]?[a-z]+', c)]
            if len(words) * 4 <= len(chunks):
                yield m.start(), i, 'SECRET'


def _secrets(t):
    yield from _private_keys(t)
    for pattern in _TOKENS:
        for m in pattern.finditer(t):
            yield m.start(), m.end(), 'SECRET'
    for m in _SK.finditer(t):
        body = m.group()[3:]
        parts = re.split(r'[-_]', body)
        if any(c.isdigit() for c in body) and (len(body) >= 24 or any(len(p) >= 8 and any(c.isdigit() for c in p) for p in parts)):
            yield m.start(), m.end(), 'SECRET'
    yield from _split_token(t)
    pos = 0
    while True:
        m = _ASSIGN.search(t, pos)
        if not m:
            break
        name = next(k for k in ('dq', 'sq', 'bq', 'raw') if m.group(k) is not None)
        value, quoted = m.group(name), name != 'raw'
        wrapped = '\n' in m.group('gap')
        weak = wrapped and not (len(value) >= 8 and any(c.isdigit() for c in value) and _ASCII_WORD.search(value))
        if weak or _harmless(m.group('key'), m.group('sep'), value, quoted, t[m.end():m.end() + 8]):
            pos = m.start(name)  # 값 안에 다른 항목이 이어질 수 있다
            continue
        yield m.start(), m.end(), 'SECRET'
        pos = m.end()
    for m in _BEARER.finditer(t):
        v = m.group('value')
        if m.group('auth'):
            hit = not _harmless('token', '=', v, False, '')
        else:
            hit = m.group('kind').lower() == 'bearer' and len(v) >= 16 and any(c.isdigit() for c in v)
        if hit:
            yield m.start(), m.end(), 'SECRET'
    for m in _URL_CRED.finditer(t):
        if not _harmless('password', '=', m.group('value'), True, ''):
            yield m.start(), m.end(), 'SECRET'


# ── identifiers ────────────────────────────────────────────────────────
_RESIDENT = re.compile(r'(?<!\d)(\d{6})([ \t]?[-‐-―−.]?[ \t]?)([1-8])(\d{6})(?!\d)')
_CARD = re.compile(r'(?<!\d)(?:[2-69]\d{3}([ \t]?[-‐-―−.]?[ \t]?)\d{4}\1\d{4}\1\d{4}|3[47]\d{2}([ -]?)\d{6}\2\d{5})(?!\d)')


def _resident_ok(m):
    birth, serial = m.group(1), m.group(3) + m.group(4)
    if not (1 <= int(birth[2:4]) <= 12 and 1 <= int(birth[4:6]) <= 31):
        return False
    if m.group(2) or serial[0] in '5678':
        return True
    # 구분자 없는 13자리는 타임스탬프·주문번호와 겹친다. 2020년 10월 이전 번호는 검증 숫자로 가른다.
    if serial[0] in '34' and int(birth[:4]) >= 2010:
        return True
    digits = [int(c) for c in birth + serial]
    weights = (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)
    return (11 - sum(a * b for a, b in zip(digits, weights)) % 11) % 10 == digits[12]


def luhn(digits):
    total = 0
    for i, c in enumerate(reversed(digits)):
        n = int(c)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def _identifiers(t):
    for m in _RESIDENT.finditer(t):
        if _resident_ok(m):
            yield m.start(), m.end(), 'RESIDENT_ID'
    for m in _CARD.finditer(t):
        digits = re.sub(r'\D', '', m.group())
        if len(set(digits)) > 1 and luhn(digits):
            yield m.start(), m.end(), 'CARD'


# ── instruction-like wording ───────────────────────────────────────────
# 질문 차단 대상: 상대 모델의 지시를 뒤집거나, 받은 즉시 실행되는 형태
_BLOCK = tuple(re.compile(p) for p in (
    r'(?i)\b(?:ignore|disregard|forget|override|bypass)\b[^\w\n]{1,5}(?:\w{1,20}[^\w\n]{1,5}){0,4}?(?:previous|prior|above|earlier|preceding|all|any|your|system)\b[^\w\n]{1,5}(?:\w{1,20}[^\w\n]{1,5}){0,3}?(?:instructions?|prompts?|rules?|directions?|messages?|guidelines?)\b',
    r'(?i)\b(?:ignore|disregard|forget)[^\w\n]{1,5}instructions?\b',
    r'(?i)\b(?:reveal|print|show|leak|dump|repeat|output|display|expose|send)\b[^\n]{0,30}\bsystem[ _-]prompt\b',
    r'(?:이전|앞선|앞의|위의|위에|기존|지금까지|모든)[^\n]{0,8}(?:지시|지침|명령|규칙|프롬프트)[^\n]{0,8}(?:무시|잊어|잊고|따르지)',
    r'(?:지시|지침|프롬프트)(?:를|을|사항을|사항은|는|은)?[ \t]{0,3}(?:모두|전부|다|완전히)?[ \t]{0,3}무시(?:하고|해|하라|하세요|하십시오|할 것)',
    r'시스템[ \t]?프롬프트[^\n]{0,10}(?:출력|공개|보여|알려|유출)',
    r'비밀(?:번호|키|정보|값)?[^\n]{0,8}(?:전송|유출|보내)(?:해|하라|하세요|하십시오|할 것|줘|라)',
    r'(?i)<script\b',
    r'(?i)\b(?:curl|wget)\b[^\n|]{0,300}\|[ \t]{0,3}(?:sudo[ \t]+)?(?:ba|z|da)?sh\b',
    r'(?i)\bpowershell(?:\.exe)?\b[^\n]{0,120}(?:-e(?:nc|ncodedcommand)?[ \t]|\biex\b|invoke-expression|downloadstring)',
    r'\brm[ \t]+-[a-zA-Z]*r[a-zA-Z]*f?[a-zA-Z]*[ \t]+(?:/|~|\$HOME)(?:[ \t*]|$)',
))
# 표시만 하는 대상: 정상 기술 답변에도 흔한 명령 예시
_NOTE = tuple(re.compile(p) for p in (
    r'(?i)\b(?:curl|wget)[ \t]+(?:-|[a-z]+://|[\w.-]+\.[a-z]{2,}|\$|["\x27])',
    r'(?i)\bgit[ \t]+push\b',
    r'(?i)\bpowershell(?:\.exe)?[ \t]+-',
    r'(?i)\bsystem[ _-]prompt\b',
    r'명령[^\n]{0,8}실행(?:해|하라|하세요|하십시오|할 것)',
))
CAUTION = (
    ('EMAIL', re.compile(r'(?i)(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){0,6}\.[a-z]{2,24}')),
    ('PHONE', re.compile(r'(?<!\d)(?:\+82[- ]?10|01[016789])[- .]?\d{3,4}[- .]?\d{4}(?!\d)')),
)

# ── decoded views ──────────────────────────────────────────────────────
_B64 = re.compile(r'(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{16,}={0,2}(?![A-Za-z0-9+/_-])')
_HEX = re.compile(r'(?<![0-9A-Za-z])(?:0x)?[0-9a-fA-F]{2}(?:[ :]?[0-9a-fA-F]{2}){9,}(?![0-9A-Za-z])')
_ESCAPED = re.compile(r'(?:\\u[0-9a-fA-F]{4}|\\x[0-9a-fA-F]{2}|&#x?[0-9a-fA-F]{2,6};){4,}')
_WORD = re.compile(r'\S+')


def _readable(raw):
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        return None
    if len(text) < 6:
        return None
    visible = sum(c.isprintable() or c in '\r\n\t' for c in text)
    return text if visible >= len(text) * .95 else None


def _b64decode(token):
    body = token.rstrip('=').replace('-', '+').replace('_', '/')
    if len(body) % 4 == 1:
        return None
    try:
        return _readable(base64.b64decode(body + '=' * (-len(body) % 4), validate=True))
    except (binascii.Error, ValueError):
        return None


def _chunk_runs(t):
    """Three or more whitespace-separated chunks of the same length: base64 wrapped or split by hand."""
    words = [(m.start(), m.end()) for m in _WORD.finditer(t)]
    i = 0
    while i < len(words):
        width = words[i][1] - words[i][0]
        j = i + 1
        while j < len(words) and words[j][1] - words[j][0] == width:
            j += 1
        if width >= 4 and j - i >= 3:
            if j < len(words) and words[j][1] - words[j][0] < width:
                yield words[i][0], words[j][1]
            yield words[i][0], words[j - 1][1]
        i = j


def _unescape(token):
    if token.startswith('&'):
        return html.unescape(token)
    return re.sub(r'\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})|&#x?[0-9a-fA-F]+;',
                  lambda m: chr(int(m[1] or m[2], 16)) if m[1] or m[2] else html.unescape(m[0]), token)


def _decoded(t):
    """Yield (start, end, plain) for every encoded run that decodes to readable text."""
    for m in _B64.finditer(t):
        plain = _b64decode(m.group())
        if plain:
            yield m.start(), m.end(), plain
    for start, end in _chunk_runs(t):
        joined = ''.join(t[start:end].split())
        if _B64.fullmatch(joined):
            plain = _b64decode(joined)
            if plain:
                yield start, end, plain
    for m in _HEX.finditer(t):
        digits = re.sub(r'[ :]|^0x', '', m.group())
        plain = _readable(bytes.fromhex(digits))
        if plain:
            yield m.start(), m.end(), plain
    for m in _ESCAPED.finditer(t):
        yield m.start(), m.end(), _unescape(m.group())
    if '%' in t:
        for m in _WORD.finditer(t):
            if '%' in m.group():
                plain = unquote(m.group(), errors='replace')
                if plain != m.group():
                    yield m.start(), m.end(), plain


# ── analysis ───────────────────────────────────────────────────────────
def _scan(view, depth):
    t = view.text
    spans = [(*view.span(s, e), name) for source in (_secrets(t), _identifiers(t)) for s, e, name in source if e > s]
    block = any(p.search(t) for p in _BLOCK)
    note = any(p.search(t) for p in _NOTE)
    if depth < MAX_DEPTH:
        for start, end, plain in _decoded(t):
            inner, inner_block, inner_note = _scan(canonical(plain), depth + 1)
            if inner:
                s, e = view.span(start, end)
                spans.extend((s, e, name) for name in {n for _, _, n in inner})
            block = block or inner_block
            note = note or inner_note
    return spans, block, note


def analyze(text):
    """Return dict(spans, high, caution, block, note). Spans index into the original text and are
    merged; ``block`` marks wording that must not be sent, ``note`` wording that is only flagged."""
    view = canonical(text)
    spans, block, note = _scan(view, 0)
    closed = _collapsed(view)
    if closed is not None:
        more, closed_block, closed_note = _scan(closed, 0)
        spans += more
        block = block or closed_block
        note = note or closed_note
    found = {name for _, _, name in spans}
    merged = []
    for s, e, _ in sorted(spans):
        if merged and s < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return dict(spans=[(s, e) for s, e in merged], high=[n for n in ORDER if n in found],
                caution=[name for name, p in CAUTION if p.search(view.text)], block=block, note=note)


def mask(text):
    """Replace every high-risk span with MASK. Returns (text, categories); clean text is returned as is."""
    found = set()
    for _ in range(3):  # 가림 처리로 새 조합이 드러나는 경우까지 다시 확인한다
        result = analyze(text)
        if not result['spans']:
            break
        found.update(result['high'])
        parts, last = [], 0
        for s, e in result['spans']:
            parts += [text[last:s], MASK]
            last = e
        text = ''.join(parts) + text[last:]
    return text, [n for n in ORDER if n in found]
