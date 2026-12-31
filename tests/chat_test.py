import sys,os,tempfile,types
from pathlib import Path
from unittest.mock import patch
folder=tempfile.TemporaryDirectory()
home=Path(folder.name)
for name in ("HOME","USERPROFILE","CODEX_HOME","APPDATA","LOCALAPPDATA"):
 os.environ[name]=str(home/name)
os.environ["CODEX_HOME"]=str(home/".codex")
os.environ["USERPROFILE"]=os.environ["HOME"]=str(home)
assert Path.home()==home
import desktop as d,secure
from desktop import *
sounds=[]
d.notify=lambda v:sounds.append(1)
clip=['']
tk.Misc.clipboard_clear=lambda self:clip.__setitem__(0,'')
tk.Misc.clipboard_append=lambda self,x:clip.__setitem__(0,clip[0]+x)
tk.Misc.clipboard_get=lambda self:clip[0]

store={}
def fake(h,create=False):
 if create:store[h['account']]=os.urandom(32)
 return store[h['account']]
secure.device=fake
(home/'test').mkdir();v=Vault(home/'test/Owner.vault',new='Owner')
root=tk.Tk()
app=App(root,v)
errors=[]
def fail(t,e,tb):
 import traceback
 traceback.print_exception(t,e,tb);errors.append(e)
root.report_callback_exception=fail
root.update()
print('PASS main window',flush=True)
import time,subprocess
def spin(sec=.85):
 until=time.monotonic()+sec
 while time.monotonic()<until:root.update();time.sleep(.012)
 assert not errors
ch=app.direct('GPT');ch.d["classic152"]=True;ch.w.geometry('480x680');ch.input.focus_force()
ch.input.insert('1.0','초안\n두 번째 줄');spin(1.2)
assert ch.d['draft']=='초안\n두 번째 줄' and int(ch.input['height'])==4
print('PASS autosave and multiline')
ch.input.delete('1.0','end')
for i in range(12):
 ch.d['list'].append(dict(task=f'{i+1}. 다음 연구 질문을 정리해 줘',at=now(),targets=[dict(agent='GPT',id=new_id(),reply='연구 가설과 검증 방법을 먼저 구분하세요.\n실험 조건과 평가 기준을 기록해 두면 결과를 비교하기 쉽습니다.',source='시험 회신',time=now())]))
ch.render();spin()
ch.canvas.yview_moveto(.25);spin()
y=ch.canvas.canvasy(0)
r=ch.d['list'][-1]['targets'][0];r['unread']=True
ch.render();spin()
assert abs(ch.canvas.canvasy(0)-y)<4 and app.unread(ch.d)==1,(y,ch.canvas.canvasy(0),app.unread(ch.d))
assert ch.down.winfo_ismapped()
print('PASS preserve scroll and unread')
ch.search();ch.findtext.insert(0,'12.');ch.filter_now();spin()
app.repaint();spin()
assert ch.query=='12.' and len(ch.marks)==1 and app.unread(ch.d)==1
ch.input.focus_force();ch.newest();spin(1.5)
assert not ch.query and not app.unread(ch.d)
print('PASS persistent search and jump')
ch.input.insert('1.0','이 내용을 간단한 표로 만들어 줘.');spin()
if os.getenv('PP_CAPTURE'):subprocess.run(['import','-window',str(ch.w.winfo_id()),'../preview.png'],check=True)
ch.send()
assert not ch.input.get('1.0','end-1c')
# Tk schedules reflow after idle. Check the final scroll once geometry settles.
deadline=time.monotonic()+2
spin(.1)
while (ch.frozen or ch.canvas.yview()[1]<.995) and time.monotonic()<deadline:spin(.05)
assert not ch.frozen and ch.canvas.yview()[1]>=.995,ch.canvas.yview()
ch.d['safe_enter']=True;ch.input.focus_force();ch.input.insert('1.0','확인')
ch.input.event_generate('<Return>');spin()
assert ch.input.get('1.0','end-1c')=='확인\n'
ch.input.event_generate('<Control-Return>');spin()
assert not ch.input.get('1.0','end-1c')
print('PASS safe enter')
ch.close();spin()
print('PASS send and close')
root.destroy()
