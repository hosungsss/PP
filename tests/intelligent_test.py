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
import workbench as wb,updater as up,hashlib,time,connectors,mailbox9
def widgets(w):
 for child in w.winfo_children():
  yield child
  yield from widgets(child)
def click(w,text):
 next(x for x in widgets(w) if isinstance(x,tk.Button) and x['text']==text).invoke()
def spin(sec):
 stop=time.monotonic()+sec
 while time.monotonic()<stop:root.update();time.sleep(.012)
app.h['paused120']=True
a=Vault(home/'test/피클.vault',new='피클')
v.d['route']=dict(type='GitHub',repo='demo/test',repo_id=123)
connectors.pair(v,a)
app.prefs['피클']=True
ch=app.direct('피클')
premium.preview(ch,str(Path('rabbit.png').absolute()))
click(ch.w,'축소본을 다음 질문에 보관')
assert ch.d['pending_image']['name']=='rabbit.png'
ch.input.insert('1.0','미리보기 시험');ch.send()
msg=ch.d['list'][-1];r=msg['targets'][0];rec=v.d['sent'][r['id']]
assert msg['image'] and 'pending_image' not in ch.d
assert secure.unpack(a,rec['packet'],r['id'],'Owner')==msg['task']
wb.view(ch,msg['image'])
print('PASS local photo not included in encrypted question')
app.h['paused120']=False
with patch.object(app,'job') as job:
 app.pump();assert not job.called
 assert '전송까지' in wb.elapsed(rec,rec['at'])
 with patch.object(mb,'askyesno',return_value=False):click(ch.w,'전송 취소')
 assert rec['stage']=='post'
 with patch.object(mb,'askyesno',return_value=True):click(ch.w,'전송 취소')
 app.pump();assert not job.called and 'packet' not in rec and rec['state']=='전송 취소'
print('PASS grace time, rejected and confirmed cancellation')
app.h['paused120']=True
group=app.rooms[-1];g=app.open(group)
g.input.insert('1.0','세부 분석');g.send()
m=group['list'][-1]
for i,t in enumerate(m['targets']):t.update(reply='분석 결과 '+str(i),source='시험')
g.render()
with patch.object(mb,'askyesno',return_value=True):
 click(g.w,'답변 비교 및 통합');click(g.w,'통합 질문 초안 만들기')
assert len(group['list'])==1 and all(t['reply'] in g.input.get('1.0','end') for t in m['targets'])
print('PASS two column comparison and unsent merge draft')
for i in range(200):
 group['list'].append(dict(at=now(),task='기록 '+str(i),targets=[]))
assert wb.find(app.rooms,'분석 결과')[0][1] is m and len(wb.find(app.rooms,'기록'))==100
app.query.set('세부 분석');wb.search(app);click(root,'선택한 질문 열기');spin(.35)
assert g.marks[0][0] is m and len(g.marks)==g.limit==16
g.render();assert g.marks[0][0] is m
g.reset_search();assert g.marks[-1][0] is group['list'][-1]
print('PASS search navigation, bounded pages and return')
path=home/'example.txt';path.write_text('본문 선택 예제',encoding='utf8')
with patch.object(filedialog,'askopenfilename',return_value=str(path)):wb.document(g)
spin(.65)
body=next(x for x in widgets(g.w) if isinstance(x,tk.Text) and x.get('1.0','end-1c')=='본문 선택 예제')
body.tag_add('sel','1.0','1.2');click(g.w,'선택한 본문만 초안에 넣기')
assert g.input.get('1.0','end-1c').endswith('본문\n')
print('PASS separate document process and selected text')
sample=dict(peer='뮤즈',at=timestamp(),hash=secure.digest('A\nANSWER\n'))
data=dict(sent={'x':sample,'y':sample})
with patch.object(mailbox9,'endpoint',return_value='mock'),patch.object(mailbox9,'read',side_effect=[LinkError('offline'),'A\nANSWER\n답변']):
 result=mailbox9.scan(None,data,['x','y'])
assert data['mail_errors']==['x'] and result[0]['id']=='y'
print('PASS partial network failure preserves other reply')
for mac,name in [(False,'PpalliPpalli-Setup-2.4.3-x64.exe'),(True,'PpalliPpalli-2.4.3-macOS.zip')]:
 asset=dict(name=name,size=3,id=19,digest='sha256:'+hashlib.sha256(b'abc').hexdigest())
 release=dict(tag_name='v2.4.3',assets=[asset])
 assert up.select(release,mac)==asset
 assert up.select(dict(release,tag_name='v2.4.2'),mac) is None
 for bad in [dict(release,prerelease=True),dict(release,assets=[dict(asset,name='../bad')]),dict(release,assets=[dict(asset,digest='')])]:
  try:up.select(bad,mac)
  except ValueError:pass
  else:raise AssertionError()
 def mock_download(args,stdout,**kw):
  assert args[-1]=='repos/hosungsss/PP/releases/assets/19'
  stdout.write(b'abc')
 with patch.object(up,'binary',return_value='gh'),patch.object(up.subprocess,'run',side_effect=mock_download):
  path=up.download(asset)
  path.write_bytes(b'xyz')
  try:up.verify(path,asset)
  except ValueError:pass
  else:raise AssertionError()
 print('PASS update checks with simulated asset',name)
for i in range(15):ch.render()
assert not ch.timers
task=ch.clock_id;ch.close();assert task not in root.tk.call('after','info')
assert not errors
print('PASS timer cleanup and repeat render')
root.destroy()
