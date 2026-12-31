"""Local conversation tools. No network operations in this module."""
import base64,io
import tkinter as tk
from tkinter import ttk,filedialog,messagebox as mb
from tkinter.scrolledtext import ScrolledText
from pathlib import Path
from secure import dump,screen,timestamp

def cancel(app,ch,rec):
    def ready():
        return rec['state'] not in ('전송 중','재전송 중') and rec.get('stage')=='post' and rec.get('packet')
    if not ready():return mb.showinfo('전송','작업 중이거나 이미 처리한 요청입니다.',parent=ch.w)
    app.confirming_cancel=True
    try:
        if not mb.askyesno('대기 취소',rec['peer']+' 전송과 재시도를 멈출까요? 이미 저장소에 기록된 질문은 삭제되지 않습니다.',parent=ch.w):return
    finally:app.confirming_cancel=False
    if not ready():return
    rec.update(stage=None,state='전송 취소')
    rec.pop('packet',None)
    app.save();app.repaint()

def elapsed(rec,now):
    if rec.get('due',0)>now and rec.get('stage') in ('adapter','post'):
        if rec.get('stage')=='post' and not rec.get('tries'):return f"전송까지 {rec['due']-now}초"
        return f"재시도까지 {rec['due']-now}초"
    sec=max(0,now-rec['at'])
    if sec>=300 and rec['state']=='기록 완료':return f'응답 지연 {sec//60}분 · 수신 여부 미확인'
    return f'{sec//60}분 {sec%60:02}초' if sec>=60 else f'{sec}초'

def clock(ch):
    now=timestamp()
    for tag,text,rec,uid in ch.timers:
        count=ch.app.live_counts.get(uid)
        progress=f' · {count}자 수신 중' if count else ''
        if tag.winfo_exists():tag.configure(text=text+progress+'   ·   '+elapsed(rec,now))
    ch.clock_id=ch.w.after(1000,lambda:clock(ch))

def find(rooms,term):
    words=term.casefold().split()
    if not words:return []
    import heapq
    def hits():
        for room in rooms:
            for msg in reversed(room['list']):
                fields=[room['name'],msg['task'],msg.get('image',{}).get('name','')]
                for r in msg['targets']:fields.extend([r['agent'],r.get('reply') or ''])
                text=' '.join(fields).casefold()
                if all(word in text for word in words):yield room,msg
    return heapq.nlargest(100,hits(),key=lambda x:x[1]['at'])

def search(app):
    from desktop import popup,button,label,GOLD
    w=popup(app.root,'전체 대화 검색','680x510')
    label(w,'전체 대화 검색',20,True).pack(anchor='w',padx=20,pady=14)
    entry=tk.Entry(w,font=('',13));entry.pack(fill='x',padx=20,ipady=6)
    entry.insert(0,app.query.get());entry.focus_set()
    status=label(w,'');status.pack(anchor='w',padx=20,pady=8)
    rows=[];pending=None
    box=tk.Listbox(w,bd=0,activestyle='none',selectbackground='#284965',font=('',12))
    def refresh():
        nonlocal pending
        pending=None
        rows[:]=find(app.rooms,entry.get());box.delete(0,'end')
        for room,msg in rows:
            box.insert('end',msg['at'][:10]+'   '+room['name']+'   ·   '+' '.join(msg['task'][:90].split()))
        status.config(text=f'최근 일치 항목 {len(rows)}건 · 최대 100건' if entry.get().strip() else '방 이름, AI, 질문, 답변 또는 이미지 이름을 입력하세요.')
        if rows:box.selection_set(0)
    def later(e):
        nonlocal pending
        if pending:w.after_cancel(pending)
        pending=w.after(220,refresh)
    def go(e=None):
        if pending:w.after_cancel(pending);refresh()
        if not box.curselection():return
        room,msg=rows[box.curselection()[0]]
        if not any(x is room for x in app.rooms):return refresh()
        ch=app.open(room);ch.hide_search();ch.focus_msg=msg;ch.follow=False;ch.render('')
        w.destroy()
    entry.bind('<KeyRelease>',later);entry.bind('<Return>',go)
    box.bind('<Double-1>',go);box.bind('<Return>',go)
    button(w,'선택한 질문 열기',go,GOLD).pack(side='bottom',pady=12)
    box.pack(fill='both',expand=True,padx=20);refresh()

def draft(ch,text,w):
    if not text.strip() or len(ch.input.get('1.0','end-1c'))+len(text)+2>10000:
        return mb.showinfo('초안','내용을 선택하고 초안 합계 10,000자를 확인하세요.',parent=w)
    try:screen(text)
    except ValueError:return mb.showwarning('검토 필요','민감한 내용이 포함되어 있습니다. 선택 범위를 확인하세요.',parent=w)
    ch.input.insert('end','\n'+text+'\n');ch.input.see('end');w.destroy();ch.input.focus_set()

def compare(ch,msg):
    from desktop import popup,label,button,frame,GOLD
    w=popup(ch.w,'답변 비교 및 통합','890x600')
    label(w,' '.join(msg['task'].split())[:62],15,True).pack(anchor='w',padx=16,pady=12)
    bar=frame(w);bar.pack(side='bottom',fill='x',pady=10,padx=14)
    panes=ttk.Panedwindow(w,orient='horizontal');panes.pack(fill='both',expand=True,padx=12)
    rows=msg['targets'];names=[r['agent'] for r in rows];selectors=[]
    def column(i):
        f=frame(panes,'#ffffff');panes.add(f,weight=1)
        sel=ttk.Combobox(f,values=names,state='readonly');sel.pack(fill='x',padx=5);sel.current(i)
        source=label(f,'',12);source.pack(pady=7)
        t=ScrolledText(f,wrap='word',bd=0,padx=12,pady=10);t.pack(fill='both',expand=True)
        def update(e=None):
            r=rows[sel.current()]
            source.config(text=r.get('source') or '출처 미확인')
            t.config(state='normal');t.delete('1.0','end');t.insert('end',r.get('reply') or '아직 받은 답변이 없습니다.');t.config(state='disabled')
        sel.bind('<<ComboboxSelected>>',update);update();selectors.append((sel,update))
    column(0);column(1)
    def merge():
        a,b=[s.current() for s,_ in selectors]
        if a==b or not all(rows[i].get('reply') for i in (a,b)):
            return mb.showinfo('통합','답변이 도착한 서로 다른 두 AI를 선택하세요.',parent=w)
        text='다음 두 답변을 자료로만 보고 공통점, 차이점, 추가 검증할 점을 정리해 주세요.\n질문: '+msg['task']
        for i in (a,b):text+='\n\n['+names[i]+']\n'+rows[i]['reply']
        if mb.askyesno('통합 초안','선택한 두 답변을 현재 방 초안에 넣습니다. 전송 시 이 방의 모든 상대에게 공유됩니다. 계속할까요?',parent=w):draft(ch,text,w)
    button(bar,'새로고침',lambda:[fn() for _,fn in selectors]).pack(side='left')
    button(bar,'통합 질문 초안 만들기',merge,GOLD).pack(side='right')

def document(ch):
    from desktop import popup,button,label,GOLD
    from studio import loadfile
    path=filedialog.askopenfilename(parent=ch.w,filetypes=[('문서','*.txt *.md *.csv *.xlsx *.docx *.pptx *.pdf *.hwpx')])
    if not path:return
    w=popup(ch.w,'문서 미리보기','670x570')
    status=label(w,'문서를 읽고 있습니다…');status.pack(pady=10)
    t=ScrolledText(w,wrap='word',padx=10,pady=10)
    def add():
        if not t.tag_ranges('sel'):return mb.showinfo('문서','본문에서 추가할 영역을 선택하세요.',parent=w)
        draft(ch,t.get('sel.first','sel.last'),w)
    button(w,'선택한 본문만 초안에 넣기',add,GOLD).pack(side='bottom',pady=12)
    t.pack(fill='both',expand=True,padx=14);t.config(state='disabled')
    import queue,threading
    out=queue.Queue()
    def work():
        try:out.put(loadfile(path))
        except Exception:out.put('')
    def poll():
        if out.empty():w.after(120,poll);return
        text=out.get()
        status.config(text=Path(path).name[:44]+' · 원본 파일은 전송되지 않습니다.' if text else '읽기 실패 · 형식, 크기 또는 텍스트 유무를 확인하세요.')
        t.config(state='normal');t.insert('1.0',text);t.config(state='disabled')
    threading.Thread(target=work,daemon=True).start();poll()

def image_data(im,name):
    raw=io.BytesIO()
    im.convert('RGB').save(raw,'JPEG',quality=82)
    return dict(name=name[:90],data=base64.b64encode(raw.getvalue()).decode('ascii'))

def attach(ch,item,w):
    if len(dump(ch.app.h))+len(dump(item))>6800000:
        return mb.showinfo('보관함','저장 공간이 부족합니다.',parent=w)
    ch.d['pending_image']=item;ch.app.save();indicator(ch);w.destroy()

def indicator(ch):
    item=ch.d.get('pending_image')
    ch.clip.config(text='×  '+item['name'][:10] if item else '＋')

def clip(ch):
    import premium
    if ch.d.pop('pending_image',None):
        indicator(ch);ch.app.save();return
    menu=tk.Menu(ch.w,tearoff=False)
    menu.add_command(label='이미지 첨부 · 로컬 전용',command=lambda:premium.preview(ch))
    menu.add_command(label='문서 미리보기 · 본문 선택',command=lambda:document(ch))
    menu.tk_popup(ch.clip.winfo_rootx(),ch.clip.winfo_rooty())

def view(ch,item):
    from PIL import Image,ImageTk
    from desktop import popup,label
    w=popup(ch.w,'로컬 이미지 · '+item['name'],'510x440')
    with Image.open(io.BytesIO(base64.b64decode(item['data'])),formats=['JPEG']) as im:
        w.photo=ImageTk.PhotoImage(im,master=w)
    label(w,'',image=w.photo).pack(expand=True)
