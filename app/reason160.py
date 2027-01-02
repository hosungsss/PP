"""Per-room model and effort requests; drafts and process handles stay in memory."""
import json,queue,re,subprocess,tempfile,threading
import tkinter as tk
from tkinter import ttk
from exchange import LinkError

NAMES=('GPT','Claude','Gemini')
LEVELS=('auto','low','medium','high','xhigh','max')
LABEL=dict(zip(LEVELS,('자동','낮음','보통','높음','매우 높음','최대')))
PRESETS={'자동':('auto',)*3,'초고속':('low',)*3,'일반 대화':('medium','medium','low'),
         '프로그래밍':('high','high','medium'),'데이터 분석':('xhigh','high','high'),
         '박사논문 연구':('max',)*3,'교차 검증':('xhigh','max','high')}
DEFAULT='기본 모델'


def valid(name,model):
    if not model:return True
    if name=='Claude':return model in ('opus','sonnet','haiku') or bool(re.fullmatch(r'claude-[a-z0-9.-]+',model))
    pattern=r'gemini-[a-z0-9.-]+' if name=='Gemini' else r'[A-Za-z0-9][A-Za-z0-9._:-]{0,99}'
    return bool(re.fullmatch(pattern,model))


def settings(ch):
    return {**ch.d.get('reason160',{}),**(getattr(ch,'once160',None) or {})}


def reconcile(ch,binding):
    if binding.get('cli')!='Gemini':return
    for settings_map in (ch.d.get('reason160',{}),getattr(ch,'once160',None) or {}):
        previous=settings_map.get('Gemini',{}).get('model','')
        if not binding.get('model156') or (previous and previous not in binding.get('models162',[])):
            settings_map.pop('Gemini',None)
    caption(ch)


def snapshot(ch,row,binding,trial=False):
    n=row['agent']
    if n not in NAMES or not binding or binding.get('cli')!=n:return
    spec=(ch.d.get('reason160',{}) if trial else settings(ch)).get(n,{})
    model=spec.get('model','')
    level=spec.get('level','low' if ch.d.get('fast156',True) and n!='Gemini' else 'auto')
    if n=='Gemini':
        if not binding.get('model156'):model,level='','auto'
        else:model=model or binding['model156']
    if level not in LEVELS or not valid(n,model):raise LinkError('모델 및 추론 설정을 확인하세요.')
    row.update(model160=model,level160=level)


def attach(binding,row):
    if 'level160' not in row:return binding
    level,model=row['level160'],row['model160']
    if level not in LEVELS or not valid(row['agent'],model):raise LinkError('모델 또는 강도 오류')
    b=dict(binding,_level=level,_model=model,_fast=level=='low')
    if row['agent']=='Gemini' and model and b.get('model156'):b['model156']=model
    return b


def consume(ch,rows):
    if getattr(ch,'once160',None):
        for row in rows:
            if 'level160' in row:ch.once160.pop(row['agent'],None)
        ch.once160=ch.once160 or None
        caption(ch)


def caption(ch):
    if hasattr(ch,'reason_button'):
        ch.speed_button.config(text='개별 설정' if settings(ch) else ('속도 우선' if ch.d.get('fast156',True) else '기본 추론'))
        ch.reason_button.config(text='이번만 · 추론' if getattr(ch,'once160',None) else '추론 설정')


class Stop:
    def __init__(self):
        self.lock=threading.Lock()
        self.stopped=False
        self.proc=None
    def request(self):
        with self.lock:
            self.stopped=True
            if self.proc and self.proc.poll() is None:
                try:self.proc.kill()
                except OSError:pass
    def register(self,proc):
        with self.lock:
            self.proc=proc
            if self.stopped:
                proc.kill()
                raise LinkError('사용자 중지')


def cancel(ch,uid):
    control=getattr(ch.app,'stops160',{}).get(uid)
    if control:
        control.request()
        getattr(ch.app,'previews',{}).pop(uid,None)
        ch.render()


def codex_models(path,env):
    with tempfile.TemporaryDirectory() as tmp,subprocess.Popen(
        [str(path),'app-server','--listen','stdio://'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,env=env,cwd=tmp,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as p:
        timer=threading.Timer(10,p.kill)
        timer.start()
        def send(method,params,i=None):
            o=dict(method=method,params=params)
            if i is not None:o['id']=i
            p.stdin.write(json.dumps(o).encode()+b'\n')
            p.stdin.flush()
            if i is None:return
            for _ in range(64):
                r=json.loads(p.stdout.readline(1000000))
                if r.get('id')==i:return r['result']
            raise ValueError
        try:
            send('initialize',dict(clientInfo=dict(name='ppalli',title='PP',version='2.4.3')),1)
            send('initialized',{})
            result={}
            cursor=None
            for page in range(5):
                params=dict(limit=50,includeHidden=False)
                if cursor:params['cursor']=cursor
                data=send('model/list',params,2+page)
                for item in data['data']:
                    n=item.get('model') or item['id']
                    if not valid('GPT',n) or item.get('hidden'):continue
                    opts=[x['reasoningEffort'] for x in item['supportedReasoningEfforts']]
                    result[n]=tuple(l for l in LEVELS if l=='auto' or l in opts)
                    if item.get('isDefault'):result['']=result[n]
                cursor=data.get('nextCursor')
                if not cursor:break
            return result
        finally:
            timer.cancel()
            if p.poll() is None:p.kill()


def binding_for(ch,n):
    b=ch.d.get('web153',{})
    if b.get('cli')==n:return b
    return ch.d.get('direct154',{}).get(n) or ch.app.adapters.get(n,{})


def claude_models(p,env):
    # Initialize only; no user message or prompt.
    msg=dict(type='control_request',request_id='models160',request=dict(subtype='initialize',hooks={}))
    args=[str(p),'-p','--input-format','stream-json','--output-format','stream-json','--verbose',
          '--no-session-persistence','--tools','','--strict-mcp-config','--setting-sources','']
    with tempfile.TemporaryDirectory() as tmp:
        result=subprocess.run(args,input=json.dumps(msg).encode()+b'\n',cwd=tmp,env=env,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    choices={}
    for line in result.stdout.splitlines():
        if not line.startswith(b'{'):continue
        rec=json.loads(line)
        if rec.get('type')!='control_response':continue
        data=rec['response']
        if data.get('request_id')!='models160' or data.get('subtype')!='success':continue
        for item in data['response'].get('models',[]):
            m=item.get('value')
            if not m or m=='default':m=''
            if not valid('Claude',m):continue
            supported=item.get('supportedEffortLevels') or LEVELS
            if item.get('supportsEffort') is False:supported=[]
            choices[m]=tuple(k for k in LEVELS if k=='auto' or k in supported)
    return choices


def discover(n,b):
    import sessions,login_center,fast156
    if not b or b.get('cli')!=n:return {}
    p=sessions.locate(n)
    if str(p)!=b['path'] or sessions.fp(p)!=b['sha']:return {}
    if n=='Claude':return claude_models(p,login_center.env())
    if n=='GPT':return codex_models(p,login_center.env())
    if b.get('model156') and p==fast156.agy():
        from concurrent.futures import ThreadPoolExecutor
        models=fast156.google_models(p)
        with ThreadPoolExecutor(max_workers=3) as pool:
            limits=dict(zip(models,pool.map(lambda m:fast156.google_levels(p,m,login_center.env()),models)))
        limits['']=limits.get(b['model156'],('auto',))
        return limits
    return {}


def show(ch):
    from desktop import popup,button,label,frame,GOLD
    import webchat
    old=getattr(ch,'reason_window',None)
    if old and old.winfo_exists():return old.lift()
    w=ch.reason_window=popup(ch.w,'추론 설정','560x540')
    w.transient(ch.w)
    names=[n for n in NAMES if n in webchat.providers(ch)]
    label(w,'모델별 추론 강도',19,True).pack(anchor='w',padx=22,pady=(18,4))
    label(w,'강도가 높으면 답변 시간과 사용량이 늘어날 수 있습니다.',13).pack(anchor='w',padx=22)
    top=frame(w);top.pack(fill='x',padx=22,pady=12)
    label(top,'프리셋',13,True).pack(side='left')
    preset=ttk.Combobox(top,values=[*PRESETS,'사용자 지정'],state='readonly',width=20)
    preset.set('사용자 지정');preset.pack(side='left',padx=10)
    table=frame(w);table.pack(fill='x',padx=22)
    for i,t in enumerate(('AI','모델','요청 강도')):label(table,t,12,True).grid(row=0,column=i,sticky='w')
    controls={}
    options={}
    results=queue.Queue()
    pending=set(names)
    hint=tk.StringVar(w,value='연결된 모델을 확인하고 있습니다…')
    def refresh(n,requested=None):
        m,l=controls[n]
        model='' if m.get()==DEFAULT else m.get()
        allowed=options[n].get(model,options[n][''])
        current=requested or next((k for k,v in LABEL.items() if v==l.get()),'auto')
        selected=[k for k in allowed if LEVELS.index(k)<=LEVELS.index(current)][-1]
        l.configure(values=[LABEL[k] for k in allowed])
        l.set(LABEL[selected])
        if selected!=current:hint.set(n+' 지원 범위에 맞춰 '+LABEL[selected]+' 단계로 조정했습니다.')
    def choose(_=None):
        if preset.get() in PRESETS:
            for name in names:refresh(name,PRESETS[preset.get()][NAMES.index(name)])
    preset.bind('<<ComboboxSelected>>',choose)
    def fetch(n,b):
        try:results.put((n,discover(n,b)))
        except Exception:results.put((n,{}))
    for i,n in enumerate(names,1):
        b=binding_for(ch,n)
        spec=settings(ch).get(n,{})
        options[n]={'':LEVELS if n!='Gemini' else ('auto',)}
        label(table,n,14,True).grid(row=i,column=0,sticky='w',padx=(0,12),pady=9)
        model=ttk.Combobox(table,state='readonly',width=26,values=[DEFAULT])
        model.set(spec.get('model') or DEFAULT);model.grid(row=i,column=1,sticky='ew')
        level=ttk.Combobox(table,state='readonly',width=12)
        level.grid(row=i,column=2,padx=8)
        controls[n]=(model,level)
        refresh(n,spec.get('level','low' if ch.d.get('fast156',True) and n!='Gemini' else 'auto'))
        model.bind('<<ComboboxSelected>>',lambda e,k=n:(preset.set('사용자 지정'),refresh(k)))
        level.bind('<<ComboboxSelected>>',lambda e:preset.set('사용자 지정'))
        threading.Thread(target=fetch,args=(n,dict(b)),daemon=True).start()
    table.columnconfigure(1,weight=1)
    label(w,'',12,textvariable=hint,fg='#126646',wraplength=500).pack(pady=6)
    label(w,'Claude 목록 조회 실패 시 별칭을 표시합니다. 계정과 모델에 따라 요청값이 조정되거나 거부될 수 있습니다. 기존 Gemini CLI와 피클·뮤즈는 자체 설정을 사용합니다.',12,wraplength=495,justify='left').pack(padx=20,pady=6)
    def poll():
        while not results.empty():
            n,opts=results.get()
            pending.discard(n)
            if n=='Claude' and not opts:opts={a:LEVELS for a in ('sonnet','opus','haiku')}
            options[n].update(opts)
            m,l=controls[n]
            m.configure(values=[DEFAULT]+[k for k in options[n] if k])
            if m.get()!=DEFAULT and m.get() not in options[n]:
                if n=='Gemini':m.set(DEFAULT)
                else:m.configure(values=(*m['values'],m.get()))
            if not pending:hint.set('목록이 없는 경우 기본 모델을 사용하세요. 답변에 요청 강도가 표시됩니다.')
            requested=None
            if n=='Gemini':
                requested=PRESETS[preset.get()][NAMES.index(n)] if preset.get() in PRESETS else settings(ch).get(n,{}).get('level','auto')
                if not opts:hint.set('Gemini 지원 단계를 확인하지 못해 자동만 표시합니다.')
            refresh(n,requested)
        if pending:w.after(120,poll)
    def save(once):
        if 'Gemini' in pending:return hint.set('Gemini 지원 단계 확인 중입니다.')
        config={}
        for n,(m,l) in controls.items():
            model='' if m.get()==DEFAULT else m.get()
            level=next(k for k in LEVELS if LABEL[k]==l.get())
            if not valid(n,model):return hint.set('모델을 다시 선택하세요.')
            config[n]=dict(model=model,level=level)
        if once:ch.once160=config
        else:
            ch.d['reason160']=config
            ch.once160=None
            ch.app.save()
        caption(ch)
        w.destroy()
    button(w,'이 방에 저장',lambda:save(False),GOLD).pack(fill='x',padx=22,pady=5)
    button(w,'다음 질문 한 번만 적용',lambda:save(True),'#eaf4ff').pack(fill='x',padx=22)
    if getattr(ch,'once160',None):
        def reset():
            ch.once160=None
            caption(ch)
            w.destroy()
        button(w,'일회 설정 취소',reset).pack()
    poll()
