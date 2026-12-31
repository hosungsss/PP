"""Read-only checks and opt-in end-to-end diagnostics."""
from datetime import datetime
import json,queue,threading,time,secrets,platform
import tkinter as tk
from tkinter import ttk,messagebox as mb,filedialog
from pathlib import Path
import delivery,components,login_center,mailbox9
from secure import new_id,timestamp
from exchange import Exchange

NAMES=('GPT','Claude','Gemini','피클','뮤즈')

def check(route):
    result={'version':'1.6.0','os':platform.system(),'tools':{},'login':{}}
    for name in components.NAMES:
        try:ok=components.probe(name)[0]
        except Exception:ok=False
        result['tools'][name]='준비' if ok else '설치·경로 확인'
    for name in NAMES:
        try:result['login'][name]=login_center.check(name)[1]
        except Exception:result['login'][name]='인증 상태 확인 실패'
    result['storage']='교환 폴더 미설정'
    if route:
        try:
            Exchange(route,readonly=True)
            result['storage']=route['type']+' · 조회 성공'
        except Exception:result['storage']='조회 실패 · 네트워크, 로그인, 폴더 권한 확인'
    result['checked']=time.strftime('%Y-%m-%d %H:%M:%S %z')
    return result

def stats(app):
    rows={n:dict(wait=0,failed=0,last=0,seconds=None,test='미시험') for n in NAMES}
    d=app.v.d
    for uid,s in d['sent'].items():
        if s['state'].endswith('취소') or s['peer'] not in rows:continue
        row=rows[s['peer']]
        x=d['used'].get(uid) or {}
        if x.get('received',0)>row['last']:
            row.update(last=x['received'],seconds=max(0,x['received']-s['at']))
        if not x and timestamp()-s['at']<86400:
            row['failed' if s.get('stage')=='failed' or '중단' in s['state'] else 'wait']+=1
        if s.get('test') and app.h.get('last_test',{}).get(s['peer'])==uid:
            row['test']=('일치' if x.get('reply','').strip()==s['test'] else '불일치') if x else (
                '만료' if timestamp()-s['at']>=86400 else '중단' if '중단' in s['state'] else '실패' if s.get('stage')=='failed' else '대기')
            if s.get('plain'):row['test']+=' · 미인증'
    for room in getattr(app,'rooms',[]):
        for m in room['list']:
            for t in m['targets']:
                if not t.get('web') or t['agent'] not in rows:continue
                row=rows[t['agent']]
                if 'elapsed155' in t and t.get('reply'):
                    try:received=int(datetime.fromisoformat(t['time']).timestamp())
                    except (KeyError,ValueError):received=0
                    if received>row['last']:row.update(last=received,seconds=t['elapsed155'])
                if not t.get('reply'):row['wait' if t['id'] in getattr(app,'previews',{}) else 'failed']+=1
                if t.get('trial154'):
                    row['test']=('일치' if t['reply'].strip()==t['trial154'] else '불일치') if t.get('reply') else ('대기' if t['id'] in getattr(app,'previews',{}) else '중단')
    return rows

def trial(app,name,w):
    d=app.v.d
    def info(t):mb.showinfo('왕복 시험',t,parent=w)
    if app.busy or app.installing or app.h.get('paused120'):return info('작업이 끝나고 자동 처리가 켜진 상태에서 시도하세요.')
    for room in getattr(app,'rooms',[]):
        b=room.get('direct154',{}).get(name) or room.get('web153')
        if b and b.get('cli')==name:
            if not mb.askyesno('직접 연결 시험',name+'에 확인 질문 한 건을 전송합니다. 사용량이 차감될 수 있습니다. 계속할까요?',parent=w):return
            import webchat
            code=secrets.token_hex(5).upper()
            return webchat.one(app.direct(name),name,'다음 코드만 그대로 답해 주세요. '+code,b,code)
    plain=bool(name in mailbox9.SLUG and app.mail.get(name))
    if not d['route'] or (plain and d['route']['type']!='GitHub') or (not plain and not (
        name in d['peers'] and app.prefs.get(name) and app.adapters.get(name))):
        return info('교환 경로와 상대별 자동 응답 또는 1:1 평문 교환을 설정하세요.')
    prev=app.h.get('last_test',{}).get(name)
    if prev in d['sent'] and not d['sent'][prev]['state'].endswith('취소') and prev not in d['used'] and timestamp()-d['sent'][prev]['at']<86400:
        return info('기존 시험 요청이 남아 있습니다. 해당 대화의 회신 또는 복구 상태를 확인하세요.')
    from links import address
    note='GitHub 평문 · 커밋에 남으며 작성자 미인증' if plain else '암호화 · 등록된 응답 프로그램 호출'
    if not mb.askyesno('실제 질문 한 건 전송',name+' · '+note+'\n'+address(d['route'])+'\n무작위 확인 코드가 기록되며 서비스 사용량이 차감될 수 있습니다. 전송할까요?',parent=w):return
    if app.h.get('paused120') or app.busy:return info('상태가 변경되었습니다. 다시 확인하세요.')
    code=secrets.token_hex(5).upper()
    r=dict(agent=name,id=new_id())
    m=dict(task='연결 시험입니다. 다음 코드만 그대로 답해 주세요. '+code,at=datetime.now().astimezone().isoformat(),targets=[r])
    ch=app.direct(name)
    if plain:mailbox9.reserve(app.v,m,r)
    else:app.reserve(m,r)
    if r['id'] not in d['sent']:return info('전송 예약 실패')
    d['sent'][r['id']]['test']=code
    app.h.setdefault('last_test',{})[name]=r['id']
    ch.d['list'].append(m)
    app.save();ch.render();app.refresh()

def show(app):
    from desktop import popup,button,label,frame,GOLD
    old=getattr(app,'monitor',None)
    if old and old.winfo_exists():old.lift();return
    w=app.monitor=popup(app.root,'연결 진단실','830x690')
    w.minsize(735,540)
    label(w,'연결 진단실',22,True).pack(anchor='w',padx=22,pady=14)
    state=label(w,'로그인과 저장소 확인 중…',13)
    state.pack(anchor='w',padx=22)
    cols=['AI','로그인 확인','대기 / 중단','최근 소요','마지막 시험']
    table=ttk.Treeview(w,columns=cols,show='headings',height=5,selectmode='browse')
    for c,width in zip(cols,[78,245,92,90,136]):
        table.heading(c,text=c);table.column(c,width=width,anchor='center')
    for n in NAMES:table.insert('', 'end',iid=n,values=(n,'확인 중'))
    table.pack(fill='x',padx=20,pady=12);table.selection_set('GPT')
    detail=label(w,'',13,wraplength=680,justify='left')
    detail.pack(anchor='w',padx=22)
    label(w,'최근 소요는 질문 예약부터 앱이 회신을 받을 때까지입니다. 코드 일치는 작성자나 무인 실행을 증명하지 않습니다.',12,wraplength=660,justify='left').pack(anchor='w',padx=22,pady=8)
    q=queue.Queue();data={};running=False
    def refresh():
        nonlocal running
        if running or app.installing:return
        running=True;state.config(text='도구와 계정 확인 중…')
        route=app.v.d['route']
        threading.Thread(target=lambda:q.put((route,check(route))),daemon=True).start()
    def pause():
        app.h['paused120']=not app.h.get('paused120')
        app.save();paint()
    def export():
        if not data or running:return mb.showinfo('보고서','진단이 완료된 후 저장하세요.',parent=w)
        path=filedialog.asksaveasfilename(parent=w,defaultextension='.json',initialfile='PP-diagnostics.json')
        if path:
            try:Path(path).write_text(json.dumps(dict(data,agents=stats(app)),ensure_ascii=False,indent=2),encoding='utf8')
            except OSError:mb.showerror('저장 실패','저장 권한을 확인하세요.',parent=w)
    def run():
        if table.selection():trial(app,table.selection()[0],w)
    def versions():
        import updater
        updater.run(w,update)
    top=frame(w);top.pack(fill='x',padx=20,pady=6)
    for t,f in [('전체 진단',refresh),('선택 AI 왕복 시험',run),('보고서 저장',export),('회신 확인',app.scan)]:
        button(top,t,f,GOLD if f==run else '#edf1f7').pack(side='left',padx=3)
    update=button(top,"버전 확인",versions,"#edf1f7");update.pack(side="left",padx=3)
    stop=button(w,'',pause,'#ffeadf');stop.pack(fill='x',padx=22,pady=6)
    label(w,'일시정지는 새 자동 전송과 자동 조회에 적용됩니다. 실행 중인 호출과 외부 예약 작업은 계속됩니다.',12,wraplength=680).pack()
    stream=tk.BooleanVar(w,value=bool(app.h.get('stream150')))
    def toggle_stream():
        app.h['stream150']=stream.get()
        app.save()
    ttk.Checkbutton(w,text='Claude Code 스트리밍 · 글자 수 실시간 표시, 본문은 검증 후 표시',variable=stream,command=toggle_stream).pack()
    enabled=tk.BooleanVar(w,value=bool(app.h.get('check_updates150')))
    def toggle():
        app.h['check_updates150']=enabled.get()
        app.save()
    ttk.Checkbutton(w,text='시작할 때 GitHub 정식 버전 조회 (설치는 직접 승인)',variable=enabled,command=toggle).pack()
    summary=label(w,'',12,True)
    summary.pack()
    def paint():
        summary.config(text=delivery.health(app.v.d,timestamp()))
        stop.config(text='자동 처리 재개' if app.h.get('paused120') else '자동 처리 일시정지')
        for n,r in stats(app).items():
            table.item(n,values=(n,data.get('login',{}).get(n,'확인 중'),f"{r['wait']} / {r['failed']}",'—' if r['seconds'] is None else str(r['seconds'])+'초',r['test']))
    def tick():
        nonlocal running
        if not q.empty():
            route,res=q.get();running=False
            if route==app.v.d['route']:
                data.update(res);state.config(text=res['checked']+'    '+res['storage'])
                detail.config(text='   ·   '.join(k+' '+v for k,v in res['tools'].items()))
            else:data.clear();refresh()
        paint();w.after(1500,tick)
    def poll():
        refresh();w.after(60000,poll)
    poll();tick()

def attach(ch):
    path=filedialog.askopenfilename(parent=ch.w,filetypes=[('UTF-8 문서','*.txt *.md *.csv')])
    if not path:return
    try:
        with open(path,'rb') as f:text=f.read(40001).decode('utf-8-sig')
        if not text.strip() or '\0' in text or len(ch.input.get('1.0','end-1c'))+len(text)+1>10000:raise ValueError()
        from secure import screen
        screen(text)
    except (OSError,ValueError):return mb.showerror('불러오기 실패','UTF-8 형식, 민감정보, 합계 10,000자 제한을 확인하세요.',parent=ch.w)
    ch.input.insert('end','\n'+text)

def archive(ch):
    from desktop import popup,button,frame
    from tkinter.scrolledtext import ScrolledText
    w=popup(ch.w,'대화 검색과 답변 비교','720x560')
    row=frame(w);row.pack(fill='x',padx=14,pady=12)
    q=tk.Entry(row);q.pack(side='left',expand=True,fill='x')
    allrooms=tk.BooleanVar(w)
    box=ScrolledText(w,wrap='word',padx=15,pady=10)
    def refresh(*_):
        key=q.get().strip().casefold()
        box.config(state='normal');box.delete('1.0','end')
        for room in (ch.app.rooms if allrooms.get() else [ch.d]):
            for m in reversed(room['list']):
                lines=[room['name']+' · '+m['at'],'질문  '+m['task']]
                for r in m['targets']:
                    lines.append(r['agent']+'  '+r.get('source','')+'\n'+(r.get('reply') or '회신 없음'))
                s='\n\n'.join(lines)
                if key in s.casefold():box.insert('end',s+'\n\n────────────────────────\n\n')
        box.config(state='disabled')
    def save():
        if not mb.askyesno('평문 저장','현재 검색 결과 전체를 암호화 없이 저장할까요?',parent=w):return
        path=filedialog.asksaveasfilename(parent=w,defaultextension='.txt')
        if path:
            try:Path(path).write_text(box.get('1.0','end-1c'),encoding='utf8')
            except OSError:mb.showerror('저장 실패','경로와 권한을 확인하세요.',parent=w)
    tk.Checkbutton(row,text='모든 방',variable=allrooms,command=refresh).pack(side='left')
    for t,f in [('검색',refresh),('결과 저장',save)]:button(row,t,f,'#ffdf51').pack(side='left')
    box.pack(fill='both',expand=True);q.bind('<Return>',refresh);refresh();q.focus_set()
