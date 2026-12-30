"""Convert a supported link into an exchange specification. Never fetch a pasted URL."""
from pathlib import Path
from urllib.parse import urlsplit
import re,subprocess,os
from exchange import cmd, drive_spec, Exchange, remote_repo, LinkError, DRIVE_CONFIG, binary

def parse_url(raw):
    raw=raw.strip()
    if not raw or len(raw)>2048 or re.search(r'[\s\\\x00-\x1f]',raw):
        raise LinkError('GitHub 저장소 또는 Google Drive 폴더 링크를 붙여 넣으세요.')
    if re.match(r'^(github\.com|drive\.google\.com)/',raw,re.I):raw='https://'+raw
    try:u=urlsplit(raw)
    except ValueError:raise LinkError('주소 형식을 확인하세요.') from None
    if u.scheme!='https' or u.netloc.lower() not in ('github.com','drive.google.com'):
        raise LinkError('github.com 또는 drive.google.com의 HTTPS 주소만 사용할 수 있습니다.')
    path=u.path.rstrip('/')
    if u.netloc.lower()=='github.com':
        m=re.fullmatch(r'/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9_.-]{1,104})',path)
        if not m or m[2].removesuffix('.git') in ('','.', '..'):
            raise LinkError('GitHub 저장소의 첫 화면 주소를 입력하세요. 파일·브랜치 링크는 제외하세요.')
        return 'GitHub',m[1]+'/'+m[2].removesuffix('.git')
    m=re.fullmatch(r'/drive/(?:u/\d+/)?folders/([A-Za-z0-9_-]{10,150})',path)
    if not m:raise LinkError('Google Drive에서 파일 대신 폴더를 선택하고 링크를 복사하세요.')
    return 'Drive',m[1]

def address(spec):
    if not spec:return ''
    if spec['type']=='Drive':return 'https://drive.google.com/drive/folders/'+spec['folder']
    return 'https://github.com/'+spec['repo']

def drive_accounts():
    try:
        lines=cmd('rclone','listremotes','--long').decode().splitlines()
        return [a.split()[0][:-1] for a in lines if len(a.split())==2 and a.split()[1]=='drive']
    except Exception:return []

def resolve(raw,previous=None):
    kind,key=parse_url(raw)
    if kind=='GitHub':
        repo=remote_repo(key)
        s=dict(type='GitHub',repo=repo['full_name'],repo_id=repo['id'])
        if previous and previous['type']=='GitHub' and s!=previous:
            raise LinkError('저장소 식별자가 달라졌습니다. 기존 연결을 유지합니다.')
        return s
    if previous and previous.get('folder')==key:s=previous
    elif DRIVE_CONFIG.is_file():s=dict(drive_spec('ppalli',key),dedicated=True)
    else:
        names=drive_accounts()
        if len(names)!=1:raise LinkError('Google Drive 로그인을 완료한 뒤 다시 확인하세요.')
        s=drive_spec(names[0],key)
    try:Exchange(s)
    except Exception:raise LinkError('Google Drive 로그인, 폴더 ID와 편집 권한을 확인하세요.') from None
    return s

def login(kind):
    if kind=='GitHub':
        args=[binary('gh'),'auth','login','--hostname','github.com','--git-protocol','https','--web','--skip-ssh-key']
    else:
        DRIVE_CONFIG.parent.mkdir(exist_ok=True,parents=True,mode=0o700)
        args=[binary('rclone'),'--config',str(DRIVE_CONFIG),'config','create','ppalli','drive','scope=drive','config_is_local=true','--no-output']
    try:
        subprocess.run(args,creationflags=getattr(subprocess,'CREATE_NEW_CONSOLE',0),timeout=300,check=True)
    except Exception:raise LinkError('계정 인증을 완료하지 못했습니다. 로그인 후 다시 시도하세요.') from None
