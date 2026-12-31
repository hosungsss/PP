"""Process bounded JSON events. Only masked previews enter the UI."""
import json,subprocess,threading,time
from secure import review_reply,require
from exchange import LinkError


TIMEOUT=150

def events(lines,name,preview):
    total=0
    text=''
    final=None
    last=0
    for line in lines:
        total+=len(line)
        require(total<=2000000)
        line=line.strip().removeprefix(b'\xef\xbb\xbf')
        if not line or not line.startswith(b'{'):continue
        obj=json.loads(line)
        kind=obj.get('type')
        if name=='GPT' and kind=='error' and str(obj.get('message','')).lower().startswith('reconnecting'):continue
        if kind in ('error','tool_use','tool_result','turn.failed'):
            raise LinkError(name+' 응답 중단 · 로그인과 사용량을 확인하세요.')
        if name=='Antigravity':
            if obj.get('event')=='step_update':
                step=obj['step_update']
                if step.get('step_type')=='agent_response':text+=step.get('text_delta','')
            elif obj.get('event')=='result':
                result=obj['result']
                require(result['status']=='SUCCESS' and final is None)
                final=result['response']
        elif name=='Gemini':
            if kind=='message' and obj.get('role')=='assistant':
                text+=obj['content']
            if kind=='result':
                require(obj['status']=='success' and final is None)
                final=text
        elif name=='Claude':
            if kind=='stream_event':
                delta=obj['event'].get('delta',{})
                if delta.get('type')=='text_delta':text+=delta['text']
            if kind=='result':
                require(not obj.get('is_error') and final is None)
                final=obj['result']
        elif kind=='turn.completed' and text:
            final=text
        elif kind=='item.completed' and obj['item'].get('type')=='agent_message':
            text=obj['item']['text']
        require(len(text)<=50000)
        if text and time.monotonic()-last>=.05:
            last=time.monotonic()
            # Withhold the unfinished token so split credentials stay hidden.
            end=max(text.rfind(' '),text.rfind('\n'))
            if end>0:preview(str(review_reply(text[:end]))[-1400:])
    if final is not None:require(isinstance(final,str) and len(final)<=50000)
    return final


def run(args,msg,tmp,env,name,preview,out=None):
    control=getattr(preview,'control',None)
    if control and control.stopped:raise LinkError('사용자 중지')
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,cwd=tmp,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        expired=threading.Event()
        def expire():
            if proc.poll() is None:
                expired.set()
                try:proc.kill()
                except OSError:pass
        timer=threading.Timer(TIMEOUT,expire)
        timer.start()
        try:
            if control:control.register(proc)
            proc.stdin.write(msg)
            proc.stdin.close()
            result=events(iter(lambda:proc.stdout.readline(2000001),b''),name,preview)
            code=proc.wait()
            if expired.is_set():raise LinkError(name+' 응답 시간 초과 · 자동 재전송하지 않았습니다.')
            if code!=0:raise LinkError(name+' 실행 실패 · 로그인과 CLI 버전을 확인하세요.')
            if out and out.is_file() and out.stat().st_size:
                require(out.stat().st_size<=400000)
                result=out.read_text(encoding='utf8').strip()
            require(isinstance(result,str) and result.strip())
            return review_reply(result)
        finally:
            timer.cancel()
            if proc.poll() is None:proc.kill()
