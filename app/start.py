import threading,sys,os,json,argparse
from pathlib import Path
from filelock import FileLock
from secure import Vault, require, name_ok, dump, digest
from exchange import Exchange,git_spec,drive_spec
from desktop import run_app as launch
from bridge import run
import connectors,keys,storage

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--profile',default='Owner')
    p.add_argument('--menu',action='store_true')
    p.add_argument('--model')
    a=p.parse_args()
    who=a.profile
    require(name_ok(who))
    root=Path.home()/'.ppalli080'
    root.mkdir(mode=0o700,exist_ok=True)
    path=root/(who+'.vault')
    with FileLock(str(path)+'.lock',timeout=0):
        new=not path.exists()
        # Owner 프로필은 SQLite WAL 저장소(기존 Owner.vault 자동 마이그레이션 포함)를 사용한다.
        v=storage.open_owner(path) if who=='Owner' else Vault(path,new=who if new else None)
        require(v.d['name']==who)
        if who=='Owner' and not a.menu:
            print('빨리빨리 1.4.1 · 메신저 실행 중입니다. 이 창을 열어 두세요.',flush=True)
            return launch(v)
        timer=threading.Timer(300,lambda:os._exit(1))
        timer.daemon=True
        timer.start()
        require(v.d['name']==who)
        print('현재 경로',v.d['route'],'등록 대상',list(v.d['peers']))
        if who=='Owner':connectors.heal(v,root)
        action=input('1 실행  2 공개키 표시  3 상대 등록·교체  4 경로 등록  5 상대 해제  6 감사 기록  7 AI 연결(Owner)  8 교환 키 교체  9 기기 키 교체 > ').strip()
        if action=='1':
            if who=='Owner':
                timer.cancel()
                launch(v)
            else:run(v,a.model)
        elif action=='2':
            print(dump(v.public()).decode(),digest(v.public()),sep='\n')
        elif action=='3':
            peer=json.loads(input('상대 공개키 JSON > '))
            print('상대',repr(peer.get('name')))
            require(input('별도 경로로 확인한 SHA-256 지문 64자리 > ').strip()==digest(peer))
            keys.replace_peer(v,peer) if peer['name'] in v.d['peers'] else v.trust(peer)
        elif action=='4':
            require(v.d['route'] is None)
            t=input('1 GitHub 비공개 저장소  2 Google Drive 전용 폴더 > ')
            require(t in ('1','2'))
            route=git_spec(input('Git 루트 > ').strip(),input('owner/repo > ').strip()) if t=='1' else drive_spec(input('rclone 이름 > ').strip(),input('Drive 폴더 ID > ').strip())
            print(route)
            require(input('전용 경로 및 공유 권한을 확인한 경우 YES > ')=='YES')
            Exchange(route)
            v.d['route']=route
            v.event('route_pinned')
        elif action=='5':
            name=input('해제할 상대 이름 > ')
            keys.revoke_peer(v,name)
        elif action=='7':
            from connectors import setup
            setup(v,root)
        elif action=='8':
            if who=='Owner':print('교체 완료',connectors.rotate_all(v,root))
            else:
                keys.rotate_identity(v)
                print('새 공개키를 24시간 안에 Owner에 등록하세요.',dump(v.public()).decode(),digest(v.public()),sep='\n')
        elif action=='9':
            v.rotate_device()
            print('기기 키 교체 완료. 이전 기기 키는 교체 전 백업을 열 때 필요합니다.')
            if input('이전 기기 키를 지우면 교체 전 백업을 영구히 열 수 없습니다. 삭제하려면 DELETE > ')=='DELETE':print('삭제',keys.retire_devices(v),'개')
        elif action=='6':
            for row in v.d['audit'][-100:]:print(*row)

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass
    except Exception as ex:
        print('접근 또는 설정 실패. Windows 키 저장소, 경로, 중복 실행을 확인하세요.',type(ex).__name__)
        sys.exit(1)
