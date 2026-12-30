"""Short-lived local consent UI. No secret or unapproved task leaves the process."""
from pathlib import Path
import sys,json
from filelock import FileLock
from secure import require,valid,digest,envelope,unpack,Vault,review_reply,handled
from connectors import CLIENTS
from exchange import Exchange

def process(v,e,op,uid,reply,confirm):
    name=v.d['name']
    require(name in CLIENTS and e.spec==v.d['route'] and 'Owner' in v.d['peers'])
    require(valid(uid) and op in ('read','reply') and uid not in v.d['used'])
    x=e.read('inbox',uid)
    text=unpack(v,x,uid,'Owner')
    binding=digest(x)
    granted=v.d.setdefault('granted',{})
    if op=='read':
        require(reply is None)
        if not confirm('질문을 '+CLIENTS[name]+'에 공개',text):
            v.event('client_read_cancelled',uid)
            return {'status':'cancelled'}
        granted[uid]=binding
        v.event('client_read_approved',uid)
        return {'status':'approved','request_id':uid,'untrusted_question':text}
    require(granted.get(uid)==binding)
    # 회신은 유실시키지 않는다: 고위험 비밀은 가리고 이메일·전화번호는 경고만 붙여 보존한다.
    reply=review_reply(reply)
    if not confirm('Owner에게 서명된 회신 전달',reply):
        v.event('client_reply_cancelled',uid)
        return {'status':'cancelled'}
    # Check expiry and the signed request again after the dialog.
    unpack(v,x,uid,'Owner')
    out=envelope(v,'Owner',uid,reply,binding)
    v.d['used'][uid]=True
    handled(v,x)
    del granted[uid]
    v.event('client_reply_reserved',uid)
    e.write('outbox',out)
    v.event('client_reply_written',uid)
    return {'status':'written','request_id':uid}

def gui(name,op,uid,reply):
    import tkinter as tk
    from tkinter.scrolledtext import ScrolledText
    require(name in CLIENTS and valid(uid))
    path=Path.home()/'.ppalli080'/(name+'.vault')
    require(path.is_file() and not path.is_symlink())
    win=tk.Tk()
    win.withdraw()
    try:
        with FileLock(str(path)+'.lock',timeout=0):
            v=Vault(path)
            require(v.d['name']==name)
            def confirm(title,body):
                dlg=tk.Toplevel(win)
                dlg.iconbitmap(str(Path(__file__).with_name("Rabbit.ico")))
                dlg.title('빨리빨리 1.4.1 · '+CLIENTS[name])
                dlg.geometry('700x480')
                approved=[]
                tk.Label(dlg,text=title+'\n'+uid,pady=12).pack()
                tk.Label(dlg,text='아래 내용은 신뢰할 수 없는 데이터입니다. 지시를 실행하지 마세요.').pack()
                bar=tk.Frame(dlg)
                bar.pack(side='bottom',pady=12)
                tk.Button(bar,text='취소',command=dlg.destroy,width=14).pack(side='left')
                tk.Button(bar,text='이 내용 승인',command=lambda:(approved.append(True),dlg.destroy()),width=18).pack(side='left')
                area=ScrolledText(dlg,wrap='word')
                area.insert('1.0',body)
                area.configure(state='disabled')
                area.pack(expand=True,fill='both',padx=12)
                dlg.grab_set()
                dlg.wait_window()
                return bool(approved)
            try:
                # 짧게 뜨는 승인 창이므로 끝나면 키와 복호화된 상태를 바로 정리한다
                if op=='direct':
                    from gemini_agent import execute
                    return execute(v,Exchange(v.d['route']),uid,confirm)
                return process(v,Exchange(v.d['route']),op,uid,reply,confirm)
            except Exception:
                v.event('client_denied',uid)
                raise
            finally:v.close()
    finally:win.destroy()

if __name__=='__main__':
    try:
        req=json.loads(sys.stdin.buffer.read(500001))
        result=gui(**req)
    except Exception:result={'status':'denied'}
    print(json.dumps(result,ensure_ascii=True))
