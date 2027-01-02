"""Same-device encrypted update snapshots. Never replay historical requests."""
from pathlib import Path
import json
import os
import tempfile
import secure


def read_history(vault,path):
    path=Path(path)
    secure.require(not path.is_symlink() and path.is_file())
    obj=json.loads(path.read_bytes())
    secure.require(obj['header']==vault.h)
    data=json.loads(secure.recover(vault.key,obj['blob'],secure.dump(vault.h)))
    secure.require(data['name']=='Owner')
    return (data.get('history') or {}).get('data',[])


def snapshot(app):
    app.save()
    v=app.v
    root=v.path.parent/'update-backups'
    root.mkdir(mode=0o700,exist_ok=True)
    secure.require(root.is_dir() and not root.is_symlink())
    raw=v.backup_bytes() if hasattr(v,'backup_bytes') else v.path.read_bytes()
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as stream:
        tmp=Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        verified=json.loads(tmp.read_bytes())
        secure.require(verified['header']==v.h)
        secure.require(secure.recover(v.key,verified['blob'],secure.dump(v.h))==secure.dump(v.d))
        expected=json.loads(secure.dump((v.d.get('history') or {}).get('data',[])))
        secure.require(read_history(v,tmp)==expected)
        target=root/('snapshot-2.5.1-'+secure.new_id()+'.vault')
        os.replace(tmp,target)
        return target
    finally:
        tmp.unlink(missing_ok=True)


def show(app,parent):
    import tkinter as tk
    from tkinter import filedialog,messagebox
    from desktop import popup
    from tkinter.scrolledtext import ScrolledText
    path=filedialog.askopenfilename(parent=parent,title='업데이트 백업 열기',initialdir=app.v.path.parent/'update-backups',filetypes=[('암호화 백업','*.vault')])
    if not path:return
    import hashlib
    try:
        checksum=hashlib.sha256(Path(path).read_bytes()).digest()
        rooms=read_history(app.v,Path(path))
        secure.require(hashlib.sha256(Path(path).read_bytes()).digest()==checksum)
    except Exception:return messagebox.showerror('백업 확인 실패','현재 기기의 같은 보관함에서 저장한 정상 백업이 필요합니다.',parent=parent)
    w=popup(parent,'백업 미리보기 및 복원','740x530')
    def apply():
        if not all(ch.allow_close() for ch in list(app.windows.values())):return
        if not messagebox.askyesno('전체 보관함 복원', '현재 상태를 별도 백업하고 선택한 시점의 대화·설정·연결 기록으로 교체합니다. 대기 요청은 취소되고 자동 전달은 일시 정지됩니다. GitHub 평문 전달은 개인·단체방 모두 다시 동의해야 합니다. 완료 후 앱이 종료됩니다. 계속할까요?',parent=w,default='no'):return
        try:restore(app,Path(path),checksum)
        except Exception:return messagebox.showerror('복원 보류','작업이 끝났는지, 백업과 저장 공간이 정상인지 확인하세요.',parent=w)
        try:
            if app.tray:app.tray.close()
            app.v.close()
        finally:app.root.destroy()
    tk.Button(w,text='전체 보관함 복원 후 종료',command=apply).pack(side='bottom',pady=8)
    tk.Label(w,text='과거 질문과 답변을 확인하고 필요한 부분을 복사하세요. 복원 버튼을 누르기 전에는 읽기 전용입니다.').pack()
    listing=tk.Listbox(w,width=24,exportselection=False)
    listing.pack(side='left',fill='y')
    box=ScrolledText(w,wrap='word',state='disabled')
    box.pack(fill='both',expand=True)
    for room in rooms:listing.insert('end',room.get('name','대화'))
    def display(event):
        if not listing.curselection():return
        box.config(state='normal')
        box.delete('1.0','end')
        for m in rooms[listing.curselection()[0]]['list']:
            box.insert('end',m.get('at','')+'\n나 · '+m['task']+'\n')
            for t in m['targets']:
                if t.get('reply'):box.insert('end',t['agent']+' · '+t['reply']+'\n')
            box.insert('end','\n')
        box.config(state='disabled')
        box.yview_moveto(1)
    listing.bind('<<ListboxSelect>>',display)


def restore(app,path,expected_digest):
    """Restore the verified Owner state, with sending suspended. Caller must exit on success."""
    import storage
    import hashlib
    v=app.v
    secure.require(isinstance(v,storage.Store) and not v.conn.in_transaction)
    secure.require(not app.busy and not app.installing and not app.worker.child)
    path=Path(path)
    secure.require(path.is_file() and not path.is_symlink())
    raw=path.read_bytes()
    secure.require(hashlib.sha256(raw).digest()==expected_digest)
    obj=json.loads(raw)
    secure.require(obj['header']==v.h)
    data=json.loads(secure.recover(v.key,obj['blob'],secure.dump(v.h)))
    secure.require(all(data[k]==v.d[k] for k in ('name','box','sign')) and data['name']=='Owner')
    history=data['history']
    secure.require(isinstance(history['agents'],list) and history['data'])
    secure.require(all(isinstance(r.get('recipients'),list) and r['recipients'] and isinstance(r.get('name'),str) for r in history['data']))
    history['paused120']=True
    history['github_readable']={}
    for room in history['data']:
        room.pop('group_mail',None)
        room.pop('mail154',None)
    # A stale backup cannot establish that an external job never ran.
    for uid,rec in data['sent'].items():
        if uid not in data['used']:
            rec.update(stage=None,state='복원 후 전송 취소',due=0)
            rec.pop('packet',None)
            rec.pop('failed',None)
    with tempfile.TemporaryDirectory(dir=v.path.parent,ignore_cleanup_errors=True) as folder:
        legacy=Path(folder)/'Owner.vault'
        secure.atomic(legacy,secure.dump(dict(header=v.h,blob=secure.protect(v.key,secure.dump(data),secure.dump(v.h)))))
        staged=storage.Store.open(storage.store_path(legacy),migrate_from=legacy,prune_on_open=False)
        try:
            secure.require(secure.dump(staged.d)==secure.dump(data))
            secure.require(staged.conn.execute('PRAGMA integrity_check').fetchone()==('ok',))
            rollback=snapshot(app)
            if v.conn.in_transaction:raise ValueError('BUSY')
            def progress(status,remaining,total):
                if status in (5,6):raise ValueError('BUSY')
            staged.conn.backup(v.conn,progress=progress)
        finally:
            staged.close()
    return rollback
