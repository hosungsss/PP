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
        return f'자동 전달 {len(chosen)-plain}명 · 평문 예약 {plain}명  |  대상 변경  ›'
    return '보낼 곳   ' + ' · '.join(a+(' (평문)' if mode(ch.app,ch.d,a)=='mail' else '') for a in chosen)+'  ›'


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
                binding = sessions.bind(name) if code in ('ok','info') else None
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
            note.set(login_center.start(name))
            chosen[name].set(True)
            checks.pop(name,None)
            states[name].set('로그인 후 다시 확인하세요')
            w.after(3000,lambda:probe(name))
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
        missing=[n for n in cli if n in pending or not checks.get(n)]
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
            app.adapters[n]=checks[n]
            app.prefs[n]=True
        for n in plain:
            app.mail[n]=True
            app.prefs[n]=False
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
