"""User-initiated installer handoff from the fixed project repository."""
import hashlib,os,re,subprocess,sys,tempfile,threading,queue
from pathlib import Path
from tkinter import messagebox as mb
from exchange import gh_api,binary
from secure import require
REPO='repos/hosungsss/PP/releases/'
CURRENT=(2,4,3)

def select(rel,mac,linux=False):
    if not rel:return None
    require(not rel.get('draft') and not rel.get('prerelease'))
    tag=rel['tag_name']
    require(re.fullmatch(r'v?[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}',tag))
    ver=tag.lstrip('v')
    if tuple(map(int,ver.split('.')))<=CURRENT:return None
    name=f'PpalliPpalli-{ver}-macOS.zip' if mac else f'PpalliPpalli-Setup-{ver}-x64.exe'
    if linux:name=f'PpalliPpalli-{ver}-Linux-x86_64.tar.gz'
    assets=[a for a in rel['assets'] if a['name']==name]
    require(len(assets)==1)
    a=assets[0]
    require(type(a['id']) is int and a['id']>0 and 0<a['size']<=300*1024**2)
    require(re.fullmatch('sha256:[0-9a-f]{64}',a['digest']))
    return a

def verify(path,a):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size==a['size'])
    with path.open('rb') as f:
        require('sha256:'+hashlib.file_digest(f,'sha256').hexdigest()==a['digest'])

def download(a):
    try:return _download(a)
    except (subprocess.TimeoutExpired,subprocess.CalledProcessError):
        return _download(a)

def _download(a):
    folder=Path.home()/'.ppalli080'/'updates'
    folder.mkdir(parents=True,exist_ok=True)
    dest=Path(tempfile.mkdtemp(dir=folder))/a['name']
    try:
        with dest.open('xb') as f:
            subprocess.run([binary('gh'),'api','--hostname','github.com','-H','Accept: application/octet-stream',REPO+'assets/'+str(a['id'])],stdout=f,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,check=True,timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        verify(dest,a)
        return dest
    except Exception:
        dest.unlink(missing_ok=True)
        try:dest.parent.rmdir()
        except OSError:pass
        raise

def run(w,btn,app):
    linux=sys.platform.startswith('linux')
    mac=sys.platform=='darwin'
    def job(fn,done,text):
        out=queue.Queue()
        def worker():
            try:out.put((True,fn()))
            except Exception:out.put((False,None))
        def poll():
            if out.empty():w.after(200,poll);return
            ok,val=out.get();btn.config(state='normal',text='버전 확인')
            if not ok:return mb.showwarning('업데이트','조회 또는 검증 실패 · GitHub 로그인, 네트워크와 정식 릴리스 파일을 확인하세요. 설치하지 않았습니다.',parent=w)
            done(val)
        btn.config(state='disabled',text=text)
        try:threading.Thread(target=worker,daemon=True).start()
        except RuntimeError:
            btn.config(state='normal',text='버전 확인')
            return mb.showerror('업데이트','작업을 시작할 수 없습니다.',parent=w)
        poll()
    def offer(a):
        if not a:return mb.showinfo('버전 확인','현재 2.4.3 · 설치 가능한 새 정식 버전이 없습니다.',parent=w)
        if not mb.askyesno('업데이트',a['name']+'\nGitHub hosungsss/PP에서 내려받아 SHA-256을 확인할까요?',parent=w):return
        def launch(path):
            import recovery241
            if app.busy or app.installing:return mb.showinfo('업데이트','작업을 마친 뒤 다시 시도하세요.',parent=w)
            if not mb.askyesno('업데이트 준비','설치 전 현재 기기에 암호화 백업을 저장하고 검증합니다. 원래 기기 키가 필요합니다. 계속할까요?',parent=w):return
            try:recovery241.snapshot(app)
            except Exception:return mb.showerror('업데이트 보류','백업 저장 또는 검증에 실패했습니다. 설치를 시작하지 않았습니다.',parent=w)
            action='Finder에서 압축 파일을 표시할까요? 압축을 풀고 기존 앱 종료 후 Install.command를 실행하세요.' if mac else '설치 프로그램을 실행할까요? 설치를 진행하기 전에 트레이에서 기존 앱을 종료하세요.'
            if linux:
                try:verify(path,a)
                except (OSError,ValueError):return mb.showerror("업데이트","다운로드 파일이 변경되었거나 없어졌습니다. 설치하지 마세요.",parent=w)
                return mb.showinfo('파일 검증 완료',str(path)+'\n백업 후 새 폴더에 압축을 풀고 Install.sh를 확인하세요.',parent=w)
            if not mb.askyesno('파일 검증 완료',str(path)+'\n릴리스의 해시와 일치합니다. 게시자 서명은 별도로 확인하세요.\n'+action,parent=w):return
            try:
                verify(path,a)
                if mac:subprocess.Popen(['/usr/bin/open','-R',str(path)])
                else:os.startfile(str(path))
            except Exception:mb.showerror('업데이트','파일이 변경되었거나 실행할 수 없습니다.',parent=w)
        job(lambda:download(a),launch,'검증 중…')
    job(lambda:select(gh_api(REPO+'latest',missing=True),mac,linux),offer,'조회 중…')

def notify_latest(app):
    result=queue.Queue()
    def fetch():
        try:
            asset=select(gh_api(REPO+'latest',missing=True),sys.platform=='darwin',sys.platform.startswith('linux'))
            result.put(asset['name'] if asset else '')
        except Exception:result.put('버전 조회 실패 · 연결 진단실에서 확인하세요.')
    def poll():
        if result.empty():app.root.after(500,poll);return
        name=result.get()
        if name and app.h.get('check_updates150'):
            app.status.set('새 정식 버전 · 연결 진단실에서 확인 · '+name if name.startswith('Ppalli') else name)
    threading.Thread(target=fetch,daemon=True).start()
    poll()
