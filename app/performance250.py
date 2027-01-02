"""Tk-owned dispatch lanes, local recovery and encrypted archive browsing."""
from collections import deque
from datetime import date
import threading
import os
import sqlite3
import json


def enqueue(app,key,run,finish):
    lane=app.__dict__.setdefault('lanes250',{}).setdefault(key[2],deque())
    lane.append((key,run,finish))
    if len(lane)<=2:
        try:threading.Thread(target=run,daemon=True).start()
        except RuntimeError:
            lane.pop()
            raise


def advance(app,key):
    lane=getattr(app,'lanes250',{}).get(key[2])
    if not lane:return
    for pos,item in enumerate(lane):
        if item[0]==key:
            del lane[pos]
            break
    else:return
    if len(lane)>=2:
        following,run,finish=lane[1]
        if app.h.get('paused120'):
            app.done.put((following,finish,(None,'자동 전달 정지 · 미전송'),None))
            return
        try:threading.Thread(target=run,daemon=True).start()
        except RuntimeError:
            app.done.put((following,finish,(None,'작업 시작 실패 · 미전송'),None))


def health(app):
    lanes=getattr(app,'lanes250',{})
    counts=[f'{name} {max(0,len(lane)-2)}' for name,lane in lanes.items() if len(lane)>2]
    return '대기 '+(' · '.join(counts) or '0')+' · '+getattr(app,'backup250','백업 대기' if app.h.get('daily250') else '자동 백업 꺼짐')


def recover(rooms):
    count=0
    for room in rooms:
        for msg in reversed(room['list']):
            for row in msg['targets']:
                if row.get('web') and not row.get('reply') and not row.get('failure'):
                    row['failure']='이전 실행 중단 · 전송 결과 확인 필요'
                    count+=1
                    if len(msg['targets'])==1 and not room.get('draft') and msg is room['list'][-1]:
                        room['draft']=msg['task']
    return count


def retry_save(app,attempt=0):
    if getattr(app,'saving250',False):return
    app.saving250=True
    app.status.set('답변 저장 재시도 중 · 질문을 다시 보내지 마세요.')
    def persist():
        app.saving250=False
        try:app.save()
        except Exception:
            if attempt<2:return retry_save(app,attempt+1)
            from tkinter import messagebox
            messagebox.showerror('저장 실패','저장 공간을 확인하고 답변을 복사해 보관하세요.',parent=app.root)
        else:app.status.set('답변 저장 복구 완료')
    app.root.after(1000*2**attempt,persist)


def maintain(app,schedule=True):
    if schedule:app.root.after(900000,lambda:maintain(app))
    if not app.h.get('daily250') or app.busy or app.installing:return
    import recovery241
    try:
        folder=app.v.path.parent/'update-backups'
        prefix='daily-'+app.v.h['account']+'-'
        dest=folder/(prefix+date.today().isoformat()+'.vault')
        if folder.is_symlink():raise ValueError
        if not dest.exists():
            source=recovery241.snapshot(app)
            os.replace(source,dest)
            for old in sorted(folder.glob(prefix+'????-??-??.vault'),reverse=True)[7:]:
                if old!=dest and not old.is_symlink() and old.is_file():
                    date.fromisoformat(old.stem[len(prefix):])
                    old.unlink()
        app.backup250='백업 '+date.today().isoformat()
    except Exception:
        app.backup250='백업 확인 필요'
        app.status.set('일일 백업 실패 · 저장 공간과 권한을 확인하세요.')


def saved_rows(v,query):
    """Only decrypt candidate records as the viewer asks for them."""
    from storage import query_hashes,unseal
    q=query.strip().casefold()
    hashes=sorted(query_hashes(q))[:32]
    sql='SELECT m.room_key,m.idx,m.task FROM message m '
    args=()
    if hashes and v._fts:
        sql+='JOIN msg_fts ON msg_fts.rowid=m.id WHERE msg_fts MATCH ? '
        args=(' AND '.join('"'+x+'"' for x in hashes),)
    sql+='ORDER BY m.id DESC'
    try:cursor=v.conn.execute(sql,args)
    except sqlite3.OperationalError:
        cursor=v.conn.execute('SELECT room_key,idx,task FROM message ORDER BY id DESC')
    names={}
    try:
        for rk,idx,task in cursor:
            task=unseal(v.body_key,'message.task',(rk,idx),task).decode()
            answers=[]
            for pos,reply,meta in v.conn.execute('SELECT pos,reply,meta FROM target WHERE room_key=? AND msg_idx=? ORDER BY pos',(rk,idx)):
                if reply is None:continue
                agent=json.loads(unseal(v.body_key,'target.meta',(rk,idx,pos),meta)).get('agent','') if meta else ''
                answers.append((agent,unseal(v.body_key,'target.reply',(rk,idx,pos),reply).decode()))
            if q not in task.casefold() and not any(q in s.casefold() for _,s in answers):continue
            if rk not in names:
                body=v.conn.execute('SELECT body FROM room WHERE room_key=?',(rk,)).fetchone()[0]
                names[rk]=json.loads(unseal(v.body_key,'room',(rk,),body)).get('name','')
            yield names[rk],idx,task,answers
    finally:
        try:cursor.close()
        except sqlite3.ProgrammingError:pass


def viewer(app,parent):
    import tkinter as tk
    from tkinter.scrolledtext import ScrolledText
    from desktop import popup,button,frame
    from itertools import islice
    if not hasattr(app.v,'conn'):return
    w=popup(parent,'저장된 대화 · 질문과 답변 검색','720x540')
    bar=frame(w);bar.pack(fill='x',padx=16,pady=12)
    entry=tk.Entry(bar);entry.pack(side='left',expand=True,fill='x')
    box=ScrolledText(w,wrap='word',padx=14,pady=12)
    box.pack(fill='both',expand=True)
    rows=None
    def close(*_):
        if rows is not None:rows.close()
    def page(reset=False):
        nonlocal rows
        if reset:
            close()
            rows=saved_rows(app.v,entry.get())
        box.configure(state='normal')
        box.delete('1.0','end')
        try:
            batch=list(islice(rows,16))
            for name,idx,task,answers in batch:
                box.insert('end',f'{name} · #{idx+1}\n나  {task}\n')
                for agent,answer in answers:box.insert('end',agent+'  '+answer+'\n')
                box.insert('end','\n')
            if not batch:box.insert('end','더 이상 검색 결과가 없습니다.')
            more.config(state='normal' if len(batch)==16 else 'disabled')
        except Exception:
            close()
            box.insert('end','저장된 기록을 확인할 수 없습니다. 다시 검색하세요.')
        finally:box.configure(state='disabled')
    button(bar,'검색',lambda:page(True),'#ffdf51').pack(side='left')
    more=button(bar,'다음 16건',page,'#edf1f7');more.pack(side='left')
    entry.bind('<Return>',lambda e:page(True))
    w.bind('<Destroy>',lambda e:close() if e.widget==w else None)
    page(True)
