"""Explicit single-provider direct chat via the user's official CLI session."""
import queue, threading, time
from tkinter import messagebox as mb
import login_center, sessions, quick, browser155, fast156, reason160
from secure import screen, new_id, warn_block, review_reply
from exchange import LinkError


def providers(ch):
    return list(dict.fromkeys('GPT' if n=='ChatGPT' else n for n in ch.names if n in (*quick.CLI,'ChatGPT')))


def connect(ch):
    from desktop import popup,button,label,GOLD
    import components
    if len(ch.names)>1 or not providers(ch):return quick.hub(ch)
    old=getattr(ch,'web_window',None)
    if old and old.winfo_exists():return old.lift()
    w=ch.web_window=popup(ch.w,'웹 로그인 · 바로 대화','490x520')
    w.transient(ch.w)
    label(w,'어느 계정으로 대화할까요?',18,True).pack(pady=(22,8))
    draft=ch.input.get('1.0','end-1c')
    label(w,'선택한 AI 한 곳에만 현재 질문과 이후 질문을 보냅니다. 이전 대화·사진·교환 폴더는 사용하지 않습니다. 구독 사용량이 차감될 수 있습니다.',13,wraplength=420).pack(pady=6)
    note=label(w,'로그인된 계정은 그대로 사용합니다.',12,wraplength=420,fg='#17694e')
    note.config(wraplength=424)
    note.pack(pady=8)
    buttons=[]
    if 'Gemini' in providers(ch):
        label(w,'개인 계정은 Antigravity CLI 설치 후 이 창에서 다시 연결하세요. 기존 Gemini CLI는 지원되는 기업 계정용입니다.',12,wraplength=420).pack(pady=5)
        from desktop import frame
        tools=frame(w);tools.pack()
        button(tools,'Google 공식 설치 안내',fast156.google_help,size=12).pack(side='left')
        button(tools,'브라우저 안 열림 · 수동 인증',lambda:note.config(text=login_center.manual_google(w)),size=12).pack(side='left')
    def start(name,installed=False):
        if ch.app.h.get('paused120'):return note.config(text='연결 진단실에서 자동 전달을 재개하세요.')
        if ch.app.installing:return note.config(text='설치가 끝나면 다시 시도하세요.')
        if name=='Gemini' and not login_center.personal_google():
            return note.config(text='Google 공식 설치 안내를 열었습니다. Antigravity CLI 설치 후 로그인 버튼을 다시 누르세요.')
        for b in buttons:b.config(state='disabled')
        note.config(text='계정 확인 중…')
        result=queue.Queue()
        until=time.monotonic()+180
        def check():
            try:
                code,hint=login_center.check(name)
                binding=sessions.bind(name) if code=='ok' else None
                result.put((binding,hint,code))
            except LinkError as err:result.put((None,str(err),'stop'))
            except Exception:result.put((None,'계정 확인 실패','err'))
        def probe():
            try:threading.Thread(target=check,daemon=True).start()
            except RuntimeError:result.put((None,'인증 작업 시작 실패 · 다시 시도하세요.','stop'))
        def stop(msg):
            note.config(text=msg)
            for b in buttons:b.config(state='normal')
        def install():
            tools=['Node.js','Gemini CLI'] if name=='Gemini' else [sessions.LABEL[name]]
            if components.LINUX:return stop('필요한 도구를 설치 및 진단에서 확인하세요.')
            if ch.app.busy or ch.app.installing:return stop('진행 중인 작업이 끝난 후 다시 눌러 주세요.')
            if not mb.askyesno('로그인 도구 설치',', '.join(tools)+' 중 누락된 도구를 설치한 후 로그인을 계속합니다. WinGet 또는 Homebrew와 npm의 패키지 및 저장소 약관에 동의하고 설치할까요?',parent=w):
                return stop('설치를 취소했습니다. 질문은 전송되지 않았습니다.')
            ch.app.installing=True
            note.config(text='필요한 로그인 도구를 설치하고 있습니다…')
            def work():
                try:
                    components.batch(tools,lambda *a:None)
                    return all(components.probe(n)[0] for n in tools)
                except Exception:return False
            def done(ok):
                ch.app.installing=False
                if not w.winfo_exists():return
                if not ok:return stop('설치 실패 · 설치 및 진단에서 확인하세요.')
                if ch.input.get('1.0','end-1c')!=draft:return stop('초안 변경 · 다시 시작하세요.')
                start(name,True)
            if not ch.app.job(work,done,key=('install',name)):done(False)
        def poll(opened=False):
            if time.monotonic()>=until:return stop('인증 시간 만료 · 초안을 유지했습니다.')
            try:binding,hint,code=result.get_nowait()
            except queue.Empty:return w.after(70,lambda:poll(opened))
            if not binding:
                if code=='stop':return stop(hint)
                if name=='Gemini' and hint.endswith('설치 필요'):return stop('개인용 Google 공식 설치 안내를 열어 Antigravity CLI를 설치하세요.')
                if hint.endswith('설치 필요') and not opened and not installed:return install()
                if '설치' in hint or '프로필' in hint:return stop(hint+' · 아래 설치 및 진단을 이용하세요.')
                if time.monotonic()>until:return stop('인증 시간 만료 · 초안을 유지했습니다.')
                if code=='err' and (opened or not browser155.status(name)):return stop(hint)
                if not opened and code!='pending':
                    try:note.config(text=login_center.start(name)+' 완료 후 자동 연결됩니다.')
                    except LinkError as err:return stop(str(err))
                    except Exception:return stop('로그인 실행 실패 · 설치 및 진단을 확인하세요.')
                def again():
                    probe()
                    poll(True)
                return w.after(850,again)
            if ch.app.h.get('paused120') or not ch.w.winfo_viewable() or ch.input.get('1.0','end-1c')!=draft:
                return stop('대화 상태가 바뀌어 전송하지 않았습니다. 창을 닫고 다시 시도하세요.')
            if browser155.pending(name):
                note.config(text='인증 완료 확인 중…')
                def recheck():
                    probe()
                    poll(True)
                return w.after(850,recheck)
            reason160.reconcile(ch,binding)
            ch.d['web153']=binding
            ch.app.save()
            w.destroy()
            ch.render()
            if draft.strip():send(ch,until-180)
        probe()
        w.after(35,poll)
    for name in providers(ch):
        title={'GPT':'ChatGPT','Claude':'Claude','Gemini':'Google · Gemini'}[name]
        buttons.append(button(w,title+' 로그인 후 '+('질문 보내기' if draft.strip() else '시작'),lambda n=name:start(n),GOLD))
        buttons[-1].pack(fill='x',padx=36,pady=4)
    button(w,'설치 및 진단',lambda:components.show(ch.app)).pack(pady=4)
    def exchange():
        w.destroy()
        quick.show(ch)
    button(w,'기존 교환 폴더 · 여러 AI 연결',exchange,size=12).pack()
    button(w,'계정 재인증',lambda:login_center.show(ch.app),size=12).pack()
    if ch.d.get('web153'):
        def off():
            ch.d.pop('web153',None)
            ch.app.save()
            w.destroy()
            ch.render()
        button(w,'이 방의 바로 대화 해제',off,size=12).pack()


def inflight(app,text,names):
    from secure import timestamp
    live=getattr(app,'previews',{})
    d=app.v.d
    for room in app.rooms:
        for m in reversed(room['list']):
            if m['task'].strip()!=text.strip():continue
            for t in m['targets']:
                uid=t['id']
                if t['agent'] not in names or t.get('reply'):continue
                if uid in live:return True
                rec=d['sent'].get(uid)
                if rec and uid not in d['used'] and not rec['state'].endswith('취소') and rec.get('stage')!='failed' and timestamp()-rec['at']<86400:return True
    return False


def reserve_group(v,posts,text):
    import mailbox9
    ids={r['id'] for r in posts}
    sent=v.d['sent']
    if len(ids)!=len(posts) or not ids.isdisjoint(sent) or not ids.isdisjoint(v.d.get("used",{})):return False
    try:
        for r in posts:
            mailbox9.reserve(v,dict(task=text),r,grace=5,defer=True)
            if r.get('blocked') or r['id'] not in sent:raise ValueError
    except Exception:
        for uid in ids:sent.pop(uid,None)
        return False
    return True


def space_ok(ch):
    import shutil
    from pathlib import Path
    from tkinter import messagebox
    path = getattr(ch.app.v,'path',None)
    if isinstance(path,(str,Path)):
        try:
            if shutil.disk_usage(Path(path).parent).free < 8*1024*1024:
                messagebox.showwarning('저장 공간 부족','여유 공간을 8 MiB 이상 확보한 뒤 다시 보내세요.',parent=ch.w)
                return False
        except OSError:
            pass  # Actual save still gates delivery.
    return True


def send(ch,connected_at=None):
    if not space_ok(ch):return
    from desktop import now,notify
    app=ch.app
    bindings=ch.d.get('direct154')
    if bindings is None:
        one=ch.d['web153']
        bindings={one['cli']:one}
    mail=ch.d.get('mail154',[])
    if app.h.get('paused120') or not (bindings or mail):return connect(ch)
    if any(n not in providers(ch) or b.get('cli')!=n for n,b in bindings.items()):return connect(ch)
    if any(n not in ch.names or quick.mode(app,ch.d,n)!='mail' for n in mail):return connect(ch)

    text=ch.input.get('1.0','end-1c').strip()
    if not text:return
    if any(fast156.busy(ch,n)>=2 for n in bindings):
        return mb.showinfo('답변 작성 중','동일 AI에 두 건이 진행 중입니다. 초안은 유지됩니다.',parent=ch.w)
    if inflight(app,text,set(bindings)|set(mail)):
        return mb.showinfo('중복 전송 방지','같은 질문의 답변을 기다리고 있습니다.',parent=ch.w)
    if any((browser155.status(n) or ('',))[0]=='pending' for n in bindings):return mb.showinfo('인증 중','웹 인증을 마친 후 다시 전송하세요. 초안은 유지됩니다.',parent=ch.w)
    if ch.d.get('pending_image'):return mb.showinfo('텍스트 전용','사진을 제거한 뒤 질문하세요.',parent=ch.w)
    try:
        if len(text)>10000:raise ValueError
        screen(text)
    except ValueError:return mb.showwarning('전송 보류','민감 정보와 질문 길이(최대 10,000자)를 확인하세요.',parent=ch.w)
    if len(set(mail))!=len(mail) or set(mail).intersection(bindings):
        return mb.showwarning('전송 보류','한 AI에 두 전송 경로가 지정됐습니다.',parent=ch.w)
    rows=[dict(agent=n,id=new_id(),web=True) for n in bindings]
    for row in rows:reason160.snapshot(ch,row,bindings[row['agent']])
    posts=[dict(agent=n,id=new_id()) for n in mail]
    ids={r['id'] for r in rows+posts}
    if len(ids)!=len(rows+posts) or ids.intersection(app.v.d['sent']) or ids.intersection(app.v.d['used']) or ids.intersection(getattr(app,'previews',{})):
        return mb.showwarning('전송 보류','중복된 요청 번호입니다.',parent=ch.w)
    if not reserve_group(app.v,posts,text):
        return mb.showwarning('전송 보류','예약을 모두 취소했습니다. 교환 경로와 질문 구분자를 확인하세요.',parent=ch.w)
    msg=dict(task=text,at=now(),targets=rows+posts)
    ch.d['list'].append(msg)
    restored=ch.d.pop('restored163',None)
    original=ch.input.get('1.0','end-1c')
    ch.input.delete('1.0','end')
    try:app.save()
    except Exception:
        for row in posts:app.v.d['sent'].pop(row['id'],None)
        ch.d['list'].pop()
        if restored:ch.d['restored163']=restored
        ch.d['draft']=original
        ch.input.insert('1.0',original)
        return mb.showerror('저장 실패','질문을 보내지 않았습니다.',parent=ch.w)
    reason160.consume(ch,rows)
    previews=app.__dict__.setdefault('previews',{})
    for row in rows:previews[row['id']]=''
    for row in rows:launch(ch,row,bindings[row['agent']],text,notify,connected_at)
    ch.reset_search()
    app.refresh()


def launch(ch,r,binding,text,notify,connected_at=None):
    from desktop import now
    app=ch.app
    name,uid=r['agent'],r['id']
    key=('web',id(ch.d),name,uid)
    control=reason160.Stop()
    app.__dict__.setdefault('stops160',{})[uid]=control
    binding=reason160.attach(binding,r)
    previews=app.previews
    started=time.monotonic()
    app.__dict__.setdefault("active190",{})[uid]=(name,started)
    dispatch=[]
    first=[]
    def preview(t):
        if control.stopped or uid not in previews:return
        if t and not first:first.append(round(time.monotonic()-started,3))
        previews[uid]=t
    preview.control=control
    def work():
        if control.stopped:return None,'사용자 중지'
        dispatch.append(round(time.monotonic()-started,3))
        try:return sessions.run(dict(binding,_preview=preview),name,text),None
        except sessions.AuthRequired as e:return None,e
        except LinkError as e:return None,str(e)
        except FileNotFoundError:return None,'실행 파일을 찾지 못했습니다. 설치 및 진단을 확인하세요.'
        except ValueError:return None,'응답 형식 또는 질문 검사 실패 · CLI 버전을 확인하세요.'
        except Exception:return None,'답변 확인 실패 · 로그인과 CLI 버전을 확인하세요.'
    def finish(out):
        app.active190.pop(uid,None)
        partial=previews.pop(uid,'')
        app.stops160.pop(uid,None)
        answer,error=out
        restore=isinstance(error,sessions.AuthRequired) and not control.stopped
        if error:error=str(error)
        if control.stopped:answer,error=None,'사용자 중지'
        r['elapsed155']=round(time.monotonic()-started,2)
        if dispatch:
            r['dispatch240']=dispatch[0]
            r['provider250']=round(max(0,r['elapsed155']-dispatch[0]),3)
        if first:r['first155']=first[0]
        if not error:r['first170']=first[0] if first else r['elapsed155']
        if not error and connected_at is not None:
            r['connect163']=round(started-connected_at+(first[0] if first else r['elapsed155']),2)
        if error:
            r['failure']=error
            if partial and not control.stopped and not restore and not r.get('trial154'):
                r['partial200']=str(review_reply(partial[-1400:]))
            if restore and not r.get('trial154') and len(ch.names)==1 and ch.d['list'] and ch.d['list'][-1]['targets']==[r]:
                # Never overwrite newer input or duplicate a group delivery.
                ch.d['restored163']=uid
                window=app.windows.get(id(ch.d))
                if window and window.w.winfo_exists():
                    if not window.input.get('1.0','end-1c'):window.input.insert('1.0',text)
                elif not ch.d.get('draft'):ch.d['draft']=text
        else:
            answer=review_reply(answer)
            r.update(reply=str(answer),source='계정 직접 응답',time=now(),unread=True)
            if warn_block(answer.flags):r['warn']=warn_block(answer.flags)
        try:app.save()
        except Exception:
            import performance250
            performance250.retry_save(app)
        dirty=app.__dict__.setdefault('dirty170',set())
        dirty.add(id(ch.d))
        if not getattr(app,'paint170',None):
            def paint():
                app.paint170=None
                pending=dirty.copy()
                dirty.clear()
                for key in pending:
                    window=app.windows.get(key)
                    if window and window.w.winfo_exists():window.render()
                app.refresh()
            app.paint170=app.root.after(12,paint)
        if not error:notify(app.sound)
    if not app.job(work,finish,key=key):return finish((None,'이미 작업 중입니다.'))
    app.status.set(name+' 답변 작성 중…')


def one(ch,name,text,binding,trial=None):
    from desktop import now,notify
    app=ch.app
    if browser155.pending(name):
        return mb.showinfo('인증 중','인증 완료 후 다시 시도하세요. 전송하지 않았습니다.',parent=ch.w)
    if inflight(app,text,{name}):return mb.showinfo('중복 전송 방지','같은 질문의 답변을 기다리고 있습니다.',parent=ch.w)
    if app.h.get('paused120') or fast156.busy(ch,name):
        return mb.showinfo('전송 보류','자동 전달 상태와 진행 중인 질문을 확인하세요.',parent=ch.w)
    if not binding or binding.get('cli')!=name or name not in providers(ch):
        return mb.showinfo('연결 필요','웹 로그인에서 대상을 다시 선택하세요.',parent=ch.w)
    try:screen(text)
    except ValueError:return mb.showwarning('전송 보류','질문 내용을 확인하세요.',parent=ch.w)
    row=dict(agent=name,id=new_id(),web=True)
    reason160.snapshot(ch,row,binding,trial=bool(trial))
    if trial:row['trial154']=trial
    restored=ch.d.get('restored163')
    clear=not trial and restored and ch.input.get('1.0','end-1c')==text and any(
        m['task']==text and any(t['id']==restored and t['agent']==name for t in m['targets']) for m in ch.d['list'])
    if clear:
        ch.input.delete('1.0','end')
        ch.d.pop('restored163',None)
    ch.d['list'].append(dict(task=text,at=now(),targets=[row]))
    try:app.save()
    except Exception:
        ch.d['list'].pop()
        if clear:
            ch.input.insert('1.0',text)
            ch.d['restored163']=restored
        return mb.showerror('저장 실패','전송하지 않았습니다.',parent=ch.w)
    if not trial:reason160.consume(ch,[row])
    app.__dict__.setdefault('previews',{})[row['id']]=''
    launch(ch,row,binding,text,notify)
    ch.render()


def retry(ch,name,text):
    if browser155.pending(name):return mb.showinfo('인증 중','인증이 끝나면 다시 질문하세요.',parent=ch.w)
    if mb.askyesno('한 곳에만 다시 질문',name+'에 새 요청으로 한 번 더 보냅니다. 사용량이 중복 차감될 수 있습니다. 계속할까요?',parent=ch.w):
        one(ch,name,text,ch.d.get('direct154',{}).get(name) or ch.d.get('web153'))

def continue_draft(ch,name,question,partial):
    if len(ch.names)!=1 or ch.names[0]!=name or ch.input.get('1.0','end-1c').strip():
        return mb.showinfo('이어쓰기','같은 AI의 빈 1:1 입력창에서만 초안을 만들 수 있습니다.',parent=ch.w)
    draft=question+'\n\n이전 답변이 중단됐습니다. 아래는 참고용 마지막 부분입니다. 이어서 답해 주세요.\n'+partial
    if len(draft)>10000:return mb.showinfo('이어쓰기','질문과 미리보기의 합이 10,000자를 넘습니다.',parent=ch.w)
    ch.input.insert('1.0',draft)
    ch.input.focus_set()
