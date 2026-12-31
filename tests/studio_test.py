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
import studio as st
import subprocess
subprocess.run([sys.executable,str(Path(__file__).resolve().with_name('studio_samples.py'))],cwd=home,check=True)
for ext in ('docx','pptx','pdf'):
 assert 'Alpha 123' in st.loadfile(str(home/('test.'+ext)))
 print('PASS',ext)
assert '&lt;script&gt;' in st.mobile('a','<script>')
ch=app.direct('GPT')
st.show(ch);w=ch.studio
def walk(t):
 for x in t.winfo_children():yield x;yield from walk(x)
def click(title):
 next(x for x in walk(w) if isinstance(x,tk.Button) and x['text']==title).invoke()
 root.update();assert not errors
body=next(x for x in walk(w) if isinstance(x,st.ScrolledText))
body.insert('1.0','## Study\nAlpha 123')
click('야간 보기');click('서식 갱신');click('노트 저장')
assert len(app.h['studio_notes'])==1
next(x for x in walk(w) if isinstance(x,tk.Entry) and not x.get()).insert(0,'Alpha')
click('검색 근거 묶기')
assert '[1]' in body.get('1.0','end')
click('채팅에 초안 넣기')
assert 'Alpha' in ch.input.get('1.0','end') and not v.d['sent']
st.show(ch);assert w.winfo_viewable() or w.state()=='normal'
ch.d['list'].append(dict(task='review',targets=[dict(agent='GPT',reply='a'),dict(agent='Claude',reply='b')]))
click('교차 검토');assert 'Claude' in body.get('1.0','end')
click('종합 초안');assert '소수 의견' in body.get('1.0','end')
print('PASS notes search draft comparison theme no send')
root.destroy()
import zipfile
from docread import read
with zipfile.ZipFile(home/'test.hwpx','w') as f:f.writestr('Contents/section0.xml','<doc><p><t>자료</t></p></doc>')
assert read(home/'test.hwpx').splitlines()==['## section0','자료']
print('PASS HWPX text')
notes=app.h['studio_notes']
key,data=st.seal(notes)
assert st.unseal(key,data)==notes
for badkey,badtext in [('00'*32,data),(key,data[:-8])]:
 try:st.unseal(badkey,badtext)
 except Exception:pass
 else:raise AssertionError
print('PASS restore and tamper rejection')
room={'auto_review':True,'list':[{'targets':[dict(id='a',reply='one'),dict(id='b')]}]}
assert not st.prepare(room)
room['list'][0]['targets'][1]['reply']='two'
assert st.prepare(room) and not st.prepare(room)
print('PASS group readiness and duplicate suppression')
