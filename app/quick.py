"""Choose recipients before queueing. Probes never send a question."""
import queue
import threading
import tkinter as tk
from tkinter import messagebox as mb
from filelock import FileLock
import connectors, login_center, mailbox9, sessions
from links import address
from secure import Vault, require

CLI = ('GPT', 'Claude', 'Gemini')


def mode(app, room, name):
    route = app.v.d.get('route')
    if not route or name not in app.v.d['peers']:
        return None
    if name in mailbox9.SLUG and app.mail.get(name):
        allowed = room.get('direct') == name or name in room.get('group_mail', [])
        return 'mail' if allowed and route['type'] == 'GitHub' else None
    if app.prefs.get(name) and app.adapters.get(name):
        return 'auto'
    return None


def targets(ch):
    chosen = ch.d.get('quick_targets')
    if chosen is None:
        return None
    return [a for a in ch.names if a in chosen and mode(ch.app, ch.d, a)]


def banner(ch):
    if 'direct154' in ch.d:
        return '보낼 곳  ·  '+' · '.join(list(ch.d['direct154'])+[n+'(평문)' for n in ch.d.get('mail154',[])])+'  ›'
    if len(ch.names)>1 and not ch.d.get('classic152') and 'quick_targets' not in ch.d:return '웹 로그인 · 단체방 대상 선택  ›'
    if ch.d.get('web153'):
        return ch.d['web153']['cli']+' · 바로 대화  |  계정 변경  ›'
    chosen = targets(ch)
    if ch.app.h.get('paused120'):
        return '자동 전달 일시정지  ·  설정 열기'
    if chosen is None and ch.d.get('classic152'):
        return '기존 방식 · 전체 대상  |  간편 연결  ›'
    if chosen is None:
        ready = [a for a in ch.names if mode(ch.app, ch.d, a)]
        return ('웹 로그인 · 바로 대화  ›' if any(n in (*CLI,'ChatGPT') for n in ch.names) else f'간편 연결   ·   자동 전달 설정 {len(ready)}/{len(ch.names)}   ›')
    if len(chosen) != len(ch.d['quick_targets']):
        return '연결 확인 필요  ·  받을 AI 다시 선택  ›'
    if len(chosen)>3:
        plain=sum(mode(ch.app,ch.d,a)=='mail' for a in chosen)
        return f'교환 폴더 {len(chosen)-plain}명 · 평문 {plain}명  |  바로 대화로 전환  ›'
    return '교환 폴더 사용 · 바로 대화로 전환  ›' if any(n in CLI for n in chosen) else '보낼 곳   ' + ' · '.join(a+(' (평문)' if mode(ch.app,ch.d,a)=='mail' else '') for a in chosen)+'  ›'


def pair(app, name):
    path = app.v.path.parent / (name+'.vault')
    with FileLock(str(path)+'.lock', timeout=0):
        agent = Vault(path, new=None if path.exists() else name)
        require(agent.d['name'] == name)
        connectors.pair(app.v, agent)


def show(ch):
    from desktop import popup, button, label, frame, GOLD
    import components
    app = ch.app
    old = getattr(ch, 'quick_window', None)
    if old and old.winfo_exists():
        old.lift()
        return
    route = app.v.d.get('route')
    if not route:
        ch.persist_draft()
        app.config('교환 폴더')
        dialog = app.dialog
        app.note.set('링크를 저장하면 AI 선택으로 이어집니다. 초안은 유지됩니다.')
        def resume():
            if app.v.d.get('route'):
                show(ch)
            elif dialog.winfo_exists():
                ch.w.after(400,resume)
        ch.w.after(400,resume)
        return
    w = ch.quick_window = popup(ch.w,'간편 연결','560x600')
    w.transient(ch.w)
    w.lift()
    w.protocol('WM_DELETE_WINDOW',w.destroy)
    label(w,'답변을 받을 AI 선택',19,True).pack(anchor='w',padx=20,pady=(18,5))
    label(w,address(route),12,wraplength=510).pack(anchor='w',padx=20)
    note = tk.StringVar(w, value='선택한 상대만 이 방에 저장합니다. 이전 질문은 다시 보내지 않습니다.')
    label(w,'',12,textvariable=note,wraplength=510,fg='#225b65').pack(padx=15,pady=10)
    chosen, states, checks, pending = {}, {}, {}, set()
    results = queue.Queue()
    group = not ch.d.get('direct')
    names = list(dict.fromkeys(a for a in ch.names if a in CLI or a in mailbox9.SLUG))
    selected = ch.d.get('quick_targets', names)

    def probe(name):
        if name in pending:return
        pending.add(name)
        def run():
            try:
                code, text = login_center.check(name)
                binding = sessions.bind(name) if code=='ok' else None
                results.put((name,text,binding))
            except Exception:
                results.put((name,'설치 및 로그인 확인 필요',None))
        threading.Thread(target=run,daemon=True).start()

    def poll():
        while not results.empty():
            name,text,binding = results.get()
            pending.discard(name)
            checks[name] = binding
            states[name].set(text)
        w.after(250,poll)

    def login(name):
        try:
            if name=='Gemini' and not login_center.personal_google():
                return note.set('Antigravity CLI 설치 후 로그인을 다시 누르세요.')
            note.set(login_center.start(name))
            chosen[name].set(True)
            checks.pop(name,None)
            states[name].set('로그인 후 다시 확인하세요')
            w.after(1000,lambda:probe(name))
        except Exception:note.set('설치 및 진단에서 해당 도구를 먼저 설치하세요.')

    def guide(name):
        if route['type']!='GitHub':return note.set('예약 전달은 비공개 GitHub에서만 사용할 수 있습니다.')
        w.clipboard_clear()
        w.clipboard_append(mailbox9.instruction(name,route['repo']))
        note.set(name+' 앱에 붙여넣어 반복 작업을 등록하세요. 이미 등록했다면 생략하세요.')

    for a in names:
        row=frame(w,'#f4f6fa')
        row.pack(fill='x',padx=18,pady=3,ipady=5)
        chosen[a]=tk.BooleanVar(w,value=a in selected and bool(mode(app,ch.d,a)))
        tk.Checkbutton(row,text=a,variable=chosen[a],bg=row['bg'],width=9,anchor='w').pack(side='left')
        local=a in mailbox9.SLUG
        states[a]=tk.StringVar(w,value=('암호화 연결' if mode(app,ch.d,a)=='auto' else 'GitHub 평문 · 외부 예약 필요') if local else '계정 확인 중…')
        button(row,'지시문 복사' if local else '로그인',lambda n=a:guide(n) if n in mailbox9.SLUG else login(n),'#e3eaf3',size=12).pack(side='right',padx=5)
        label(row,'',12,textvariable=states[a],wraplength=230).pack(side='left')
        if not local:probe(a)
    if 'ChatGPT' in ch.names:
        label(w,'ChatGPT는 수동 웹 항목입니다. 자동 응답은 GPT를 선택하세요.',12,wraplength=500).pack(pady=5)
        if 'GPT' not in ch.names:button(w,'GPT 채팅 열기',lambda:(w.destroy(),app.direct('GPT'))).pack()

    original=ch.input.get('1.0','end-1c')
    def save(send):
        if app.v.d.get('route')!=route or app.installing or app.busy:
            return note.set('경로와 실행 중인 작업을 확인한 뒤 다시 시도하세요.')
        picks=[n for n in names if chosen[n].get()]
        if not picks:return note.set('답변을 받을 AI를 선택하세요.')
        cli=[n for n in picks if n in CLI]
        missing=[n for n in cli if n in pending or login_center.browser155.pending(n) or not checks.get(n)]
        if missing:
            for n in missing:probe(n)
            return note.set(', '.join(missing)+' 계정을 확인 중입니다. 로그인 후 다시 시도하거나 선택을 해제하세요.')
        plain=[n for n in picks if n in mailbox9.SLUG and mode(app,ch.d,n)!='auto']
        if plain and route['type']!='GitHub':return note.set('피클·뮤즈는 암호화 연결 프로그램 또는 비공개 GitHub가 필요합니다.')
        if app.h.get('paused120'):return note.set('자동 전달이 일시정지 상태입니다. 연결 진단실에서 재개하세요.')
        text=address(route)+'\n이 방에서 보낼 상대  '+', '.join(picks)
        if cli:
            text+='\n\n로컬 키 등록 및 개인·단체방 자동 전달을 켭니다. 대화 문맥이 포함될 수 있고 구독 사용량이 차감됩니다.\n'+'\n'.join(n+' · '+checks[n]['path'] for n in cli)
        if plain:
            text+='\n\n'+', '.join(plain)+'의 1:1(문맥 포함)'+(' 및 이 단체방' if group else '')+' 평문 전달을 켭니다. 저장소 접근자가 질문과 회신을 읽을 수 있고 커밋에 남습니다. 외부 예약 필요 · 작성자 미인증. 단체방은 현재 질문만 전달합니다.'
        if send and ch.input.get('1.0','end-1c')!=original:return note.set('초안이 바뀌었습니다. 창을 닫고 다시 시도하세요.')
        if send:text+='\n\n현재 입력한 질문을 바로 전송합니다.'
        if not mb.askyesno('연결 및 자동 전달 동의',text,parent=w):return
        if not w.winfo_exists() or app.busy or app.v.d.get('route')!=route:return
        if app.h.get('paused120') or any(n not in plain and mode(app,ch.d,n)!='auto' for n in picks if n in mailbox9.SLUG):
            return note.set('설정이 변경됐습니다. 창을 다시 열어 주세요.')
        try:
            for n in cli+plain:pair(app,n)
        except Exception:return note.set('키 등록 실패 · 이전 계정 또는 실행 중인 앱을 확인하세요. 전송하지 않았습니다.')
        for n in cli:
            __import__('reason160').reconcile(ch,checks[n])
            app.adapters[n]=checks[n]
            app.prefs[n]=True
        for n in plain:
            app.mail[n]=True
            app.prefs[n]=False
        ch.d.pop('direct154',None);ch.d.pop('mail154',None)
        ch.d.pop('web153',None)
        ch.d.pop('classic152',None)
        ch.d['quick_targets']=picks
        ch.d['group_mail']=plain if group else []
        app.save()
        w.destroy()
        app.repaint()
        ch.input.focus_set()
        if send and ch.input.get('1.0','end-1c')==original:ch.send()

    def manual():
        ch.d.pop('direct154',None);ch.d.pop('mail154',None)
        ch.d.pop('web153',None)
        ch.d['classic152']=True
        ch.d.pop('quick_targets',None)
        ch.d.pop('group_mail',None)
        app.save()
        w.destroy()
        ch.render()

    bar=frame(w)
    bar.pack(pady=6)
    button(bar,'다시 확인',lambda:[probe(n) for n in names if n in CLI]).pack(side='left')
    button(bar,'설치 및 진단',lambda:components.show(app)).pack(side='left')
    button(bar,'연결 진단실',lambda:__import__('monitor').show(app)).pack(side='left')
    if names:
        send=bool(ch.input.get('1.0','end-1c').strip())
        button(w,'연결하고 질문 보내기' if send else '이 방에 연결 저장',lambda:save(send),GOLD).pack(fill='x',padx=20,pady=6)
    button(w,'기존 방식 사용 · 다음 전송부터 전체 대상에 적용',manual,size=12).pack()
    poll()


def hub(ch):
    from desktop import popup,button,label,frame,GOLD
    import components,webchat
    from links import resolve,login
    app=ch.app
    old=getattr(ch,'hub154',None)
    if old and old.winfo_exists():return old.lift()
    w=ch.hub154=popup(ch.w,'웹 로그인과 응답 확인','580x620')
    w.transient(ch.w)
    label(w,'이번 방에서 답변받을 AI',18,True).pack(anchor='w',padx=20,pady=(16,5))
    label(w,'GPT·Claude·Gemini는 웹 인증 후 바로 대화합니다. 현재 질문만 전송하며 ChatGPT는 GPT로 통합됩니다.',12,wraplength=530).pack(anchor='w',padx=20)
    draft=ch.input.get('1.0','end-1c')
    note=tk.StringVar(w,value='사용량이 차감될 수 있습니다. 이전 질문은 다시 보내지 않습니다.')
    label(w,'',12,textvariable=note,wraplength=530,fg='#185976').pack(pady=10)
    queue_out=queue.Queue()
    choices,states,ready={},{},{}
    pending=set()
    names=webchat.providers(ch)
    external=[n for n in mailbox9.SLUG if n in ch.names]
    route=app.v.d.get('route')
    github=route and route['type']=='GitHub'
    def probe(n):
        if n in pending:return
        pending.add(n)
        ready.pop(n,None)
        def work():
            try:
                code,hint=login_center.check(n)
                b=sessions.bind(n) if code=='ok' else None
                queue_out.put((n,hint,b))
            except __import__('exchange').LinkError as err:queue_out.put((n,str(err),None))
            except Exception:queue_out.put((n,'도구 및 로그인 확인 필요',None))
        threading.Thread(target=work,daemon=True).start()
    def poll():
        while not queue_out.empty():
            n,hint,b=queue_out.get()
            pending.discard(n)
            states[n].set(hint)
            if b and not login_center.browser155.pending(n):ready[n]=b
        w.after(200,poll)
    def auth(n):
        if n=='Gemini' and not login_center.personal_google():
            return note.set('Antigravity CLI 설치 후 웹 로그인을 다시 누르세요.')
        try:note.set(login_center.start(n))
        except Exception:return note.set('로그인 실행 실패 · 설치 및 진단을 확인하세요.')
        if n in external:return
        choices[n].set(True)
        ready.pop(n,None)
        def again(left):
            if n not in ready and left:
                probe(n)
                w.after(3500,lambda:again(left-1))
        w.after(900,lambda:again(50))
    def copy(n):
        if not github:return note.set('먼저 비공개 GitHub를 연결하세요.')
        w.clipboard_clear()
        w.clipboard_append(mailbox9.instruction(n,route['repo']))
        note.set(n+'에 붙여 넣어 반복 작업과 GitHub 쓰기 권한을 확인하세요.')
    for n in names+external:
        row=frame(w,'#f3f6fb')
        row.pack(fill='x',padx=18,pady=3,ipady=5)
        choices[n]=tk.BooleanVar(w,value=n in ch.d.get('direct154',{}) or (n in ch.d.get('mail154',[]) and mode(app,ch.d,n)=='mail'))
        tk.Checkbutton(row,text=n,variable=choices[n],bg=row['bg'],width=8,anchor='w').pack(side='left')
        states[n]=tk.StringVar(w,value='계정 확인 중…' if n in names else '예약 작업 미확인')
        button(row,'웹 로그인' if n in names else '공식 사이트',lambda a=n:auth(a),size=12).pack(side='right',padx=4)
        if n in external:button(row,'예약 지시문',lambda a=n:copy(a),size=12).pack(side='right')
        else:probe(n)
        label(row,'',12,textvariable=states[n],wraplength=220).pack(side='left')
    def repository():
        if not github:
            app.config('교환 폴더')
            note.set('비공개 저장소 링크를 저장한 뒤 이 창을 다시 여세요.')
            w.destroy()
            return
        def verify():
            try:
                try:resolve(address(route),route)
                except Exception:
                    login('GitHub')
                    resolve(address(route),route)
                return 'GitHub 비공개 저장소 및 쓰기 권한 확인 · 외부 예약은 별도입니다.'
            except Exception:return 'GitHub 인증 실패 · 저장소 접근 권한을 확인하세요.'
        note.set('저장소를 확인합니다. 필요하면 브라우저에서 인증하세요.')
        app.job(verify,lambda s:note.set(s) if w.winfo_exists() else None,key=('repo154',))
    if 'Gemini' in names:
        button(w,'Google 개인 계정 · Antigravity 설치 안내',__import__('fast156').google_help,size=12).pack()
    if external:
        button(w,'GitHub 웹 인증 및 권한 확인' if github else '비공개 GitHub 연결',repository).pack()
        label(w,'피클·뮤즈는 각 서비스에서 GitHub 연결과 반복 작업 등록이 필요합니다. 로그인만으로 자동 회신되지 않습니다.',12,wraplength=510).pack(pady=6)
    def save():
        picked=[n for n in names if choices[n].get()]
        mail=[n for n in external if choices[n].get()]
        if not (picked or mail):return note.set('답변받을 AI를 선택하세요.')
        missing=[n for n in picked if n not in ready or login_center.browser155.pending(n)]
        if missing:
            for n in missing:probe(n)
            return note.set(', '.join(missing)+' 로그인 필요 · 인증 후 다시 누르거나 선택을 해제하세요.')
        if app.h.get('paused120'):return note.set('연결 진단실에서 자동 전달을 재개하세요.')
        if mail:
            if not github:return note.set('피클·뮤즈는 비공개 GitHub 연결이 필요합니다.')
            if any(mode(app,ch.d,n)=='auto' for n in mail):return note.set('암호화 어댑터가 활성화되어 있습니다. 기존 교환 연결을 이용하세요.')
            if not mb.askyesno('GitHub 평문 전달 동의',address(route)+'\n'+', '.join(mail)+'의 1:1 및 이 방 평문 전달을 켭니다. 저장소 접근자가 내용을 읽을 수 있고 커밋에 남습니다. 외부 답변 작성자는 인증되지 않습니다. 계속할까요?',parent=w):return
        if app.h.get('paused120'):return note.set('자동 전달이 일시정지 상태입니다.')
        if not w.winfo_exists() or not ch.w.winfo_viewable() or app.v.d.get('route')!=route or ch.input.get('1.0','end-1c')!=draft:
            return note.set('초안이나 연결이 변경되었습니다. 다시 열어 주세요.')
        try:
            for n in mail:pair(app,n)
        except Exception:return note.set('등록 키를 확인하세요. 전송하지 않았습니다.')
        for n in picked:__import__('reason160').reconcile(ch,ready[n])
        for n in mail:app.mail[n]=True;app.prefs[n]=False
        ch.d.update(direct154={n:ready[n] for n in picked},mail154=mail,group_mail=mail if not ch.d.get('direct') else [])
        for k in ('web153','classic152','quick_targets'):ch.d.pop(k,None)
        app.save()
        w.destroy()
        ch.render()
        if draft.strip():webchat.send(ch)
    button(w,'선택한 AI에 질문 보내기' if draft.strip() else '이 방에 저장',save,GOLD).pack(fill='x',padx=20,pady=8)
    bar=frame(w)
    bar.pack()
    button(bar,'다시 확인',lambda:[probe(n) for n in names]).pack(side='left')
    button(bar,'설치 및 진단',lambda:components.show(app)).pack(side='left')
    button(bar,'진단실',lambda:__import__('monitor').show(app)).pack(side='left')
    button(bar,'기존 교환 연결',lambda:(w.destroy(),show(ch))).pack(side='left')
    poll()
