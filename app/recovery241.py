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
        expected=json.loads(secure.dump((v.d.get('history') or {}).get('data',[])))
        secure.require(read_history(v,tmp)==expected)
        target=root/('snapshot-2.4.1-'+secure.new_id()+'.vault')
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
    try:rooms=read_history(app.v,Path(path))
    except Exception:return messagebox.showerror('백업 확인 실패','현재 기기의 같은 보관함에서 저장한 정상 백업이 필요합니다.',parent=parent)
    w=popup(parent,'대화 복구 · 읽기 전용','740x530')
    tk.Label(w,text='과거 질문과 답변을 확인하고 필요한 부분을 복사하세요. 기존 설정과 전송 기록은 변경되지 않습니다.').pack()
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
