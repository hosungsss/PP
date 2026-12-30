import tkinter as tk
from pathlib import Path
ROOT=Path(__file__).parent/'glyphs'
aliases={'＋ 추가':'친구 추가','×':'검색어 지우기','☆':'즐겨찾기 추가','★':'즐겨찾기 해제','⋯':'채팅방 메뉴','☺':'이모티콘','♡':'공감','♥':'공감 취소','연결':'통합 로그인 센터','요청':'요청 보내기  Enter','편집':'프로필 편집'}
def art(p,name):
 root=p._root()
 if not hasattr(root,'glyphs'):root.glyphs={}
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
 btn.selecticon=select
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
 def draw(e):
  w,h=e.width,e.height
  k=min(r,w//2,h//2)
  c.delete('bg')
  c.create_polygon(k,0,w-k,0,w,0,w,k,w,h-k,w,h,w-k,h,k,h,0,h,0,h-k,0,k,0,0,smooth=True,splinesteps=22,fill=color,outline='',tags='bg')
  c.tag_lower('bg')
 c.bind('<Configure>',draw)
 return c
def bubble(p,t,me,col,font):
 c=rounded(p,col,15)
 l=tk.Label(c,text=t,fg='#1a2331',font=(font,-15),bg=col,bd=0,padx=0,pady=0,justify='left',wraplength=300)
 c.create_window(15,10,anchor='nw',window=l)
 def resize(e=None):c.config(width=l.winfo_reqwidth()+30,height=l.winfo_reqheight()+20)
 l.bind('<Configure>',resize)
 resize();c.pack(anchor='e' if me else 'w',padx=18,pady=5)
 return l
