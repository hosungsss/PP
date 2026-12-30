import tkinter as tk
from pathlib import Path
ROOT=Path(__file__).parent/'glyphs'
aliases={'＋ 추가':'친구 추가','×':'검색어 지우기','☆':'즐겨찾기 추가','★':'즐겨찾기 해제','⋯':'채팅방 메뉴','☺':'이모티콘','♡':'공감','♥':'공감 취소','연결':'통합 로그인 센터','요청':'요청 보내기  Enter','편집':'프로필 편집'}
def art(p,name):
 root=p._root()
 if not hasattr(root,'glyphs'):root.glyphs={}
 if getattr(root,'night',False) and name not in ('send','sendhover') and not name.startswith('nav'):
  try:
   from PIL import Image,ImageTk
   key='night-'+name
   if key not in root.glyphs:
    with Image.open(ROOT/(name+'.png')) as source:
     alpha=source.convert('RGBA').getchannel('A')
     icon=Image.new('RGBA',source.size,'#ffd744' if name.endswith('hover') else '#d6e4ff')
     icon.putalpha(alpha);root.glyphs[key]=ImageTk.PhotoImage(icon,master=root)
   return root.glyphs[key]
  except ImportError:pass
 if name not in root.glyphs:root.glyphs[name]=tk.PhotoImage(master=root,file=str(ROOT/(name+'.png')))
 return root.glyphs[name]
def glyph(p,title,key,action,nav=False):
 base=p['bg']
 btn=tk.Button(p,text=title,command=action,bg=base,bd=0,padx=0,pady=0,highlightthickness=0,relief='flat',overrelief='flat',activebackground=base,takefocus=True,cursor='hand2')
 btn.selected=False;btn.hover=False;btn.tip=None;btn.timer=None
 def paint():
  if nav:k='nav'+key+('on' if btn.selected else 'hover' if btn.hover else 'off')
  else:k=key+('hover' if btn.hover and not key.endswith('filled') else '')
  btn.config(image=art(p,k))
 def select(value):
  btn.selected=value;paint()
 btn.selecticon=select;btn.redraw_icon=paint
 def hide(e=None):
  if btn.timer:btn.after_cancel(btn.timer);btn.timer=None
  if btn.tip:btn.tip.destroy();btn.tip=None
  if e and e.type!=tk.EventType.Destroy:btn.hover=False;paint()
 def show():
  btn.timer=None
  if not btn.winfo_viewable():return
  w=btn.tip=tk.Toplevel(btn);w.withdraw();w.overrideredirect(True)
  tk.Label(w,text=aliases.get(title,title),font=('Malgun Gothic' if btn.tk.call('tk','windowingsystem')=='win32' else 'Noto Sans CJK KR',-12),bg='#222d40',fg='white',padx=10,pady=6).pack()
  w.update_idletasks()
  if not w.winfo_exists():return
  x=btn.winfo_rootx()+(btn.winfo_width()+6 if nav else 0)
  y=btn.winfo_rooty()+(6 if nav else btn.winfo_height()+3)
  if y+w.winfo_reqheight()>btn.winfo_screenheight():y=btn.winfo_rooty()-w.winfo_reqheight()-3
  w.geometry('+%d+%d'%(max(0,min(x,btn.winfo_screenwidth()-w.winfo_reqwidth()-5)),max(0,y)))
  w.deiconify();w.lift()
 def enter(e):
  hide();btn.hover=True;paint();btn.timer=btn.after(350,show)
 for seq in ('<Enter>','<FocusIn>'):btn.bind(seq,enter)
 for seq in ('<Leave>','<FocusOut>','<Destroy>','<ButtonPress-1>','<Unmap>'):btn.bind(seq,hide)
 btn.bind('<Return>',lambda e:btn.invoke())
 paint()
 return btn
def rounded(p,color,r=12):
 c=tk.Canvas(p,height=1,width=1,bg=p['bg'],highlightthickness=0,bd=0)
 c.surface=c.day_surface=color
 def draw(e):
  w,h=e.width,e.height
  k=min(r,w//2,h//2)
  c.delete('bg')
  c.create_polygon(k,0,w-k,0,w,0,w,k,w,h-k,w,h,w-k,h,k,h,0,h,0,h-k,0,k,0,0,smooth=True,splinesteps=22,fill=c.surface,outline='',tags='bg')
  c.tag_lower('bg')
 c.bind('<Configure>',draw)
 return c
def bubble(p,t,me,col,font):
 from tkinter.font import Font
 c=rounded(p,col,15);c.config(height=45)
 ft=Font(root=p,family=font,size=-round(15*p._root().factor))
 l=tk.Text(c,fg='#1a2331',font=ft,bg=col,bd=0,padx=0,pady=0,highlightthickness=0,
           height=1,width=1,wrap='word',exportselection=False,selectbackground='#4278bd',
           selectforeground='white',inactiveselectbackground='#4278bd',cursor='xterm')
 l.insert('1.0',t);l.config(state='disabled')
 win=c.create_window(15,10,anchor='nw',window=l)
 widest=max([20]+[ft.measure(line[:120])+6 for line in t.splitlines()[:100]])
 if len(t)>500:widest=max(widest,440)
 def fit(maxwidth):
  width=min(widest,maxwidth)
  if getattr(l,'pixels',None)==width:return
  l.pixels=width
  c.itemconfigure(win,width=width);c.config(width=width+30)
 def adjust(e):
  if e.width!=l.pixels or getattr(l,'measured',None)==e.width:return
  l.measured=e.width
  h=int(l.tk.call(l._w,'count','-update','-ypixels','1.0','end'))
  h=max(h,ft.metrics('linespace'))+2
  c.itemconfigure(win,height=h);c.config(height=h+20)
 l.fit=fit
 l.bind('<Configure>',adjust)
 fit(300);c.pack(anchor='e' if me else 'w',padx=18,pady=5)
 return l
