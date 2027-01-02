"""Native desktop polish. No network access or upload on drop."""
from pathlib import Path
import os,sys,tkinter as tk
from tkinter import ttk,messagebox as mb,filedialog
import re
DARK='#182231';CARD='#253448';PAPER='#e8eff9';ACCENT='#ffdc49'

def dpi():
    if sys.platform=='win32':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:pass
    if sys.platform=='darwin':os.environ.setdefault('TK_SILENCE_DEPRECATION','1')

def init(app):
    root=app.root
    root.factor=min(1.6,max(1,root.winfo_fpixels("1i")/96)) if os.name=="nt" else 1
    root.night=bool(app.h.get('night132'))
    root.drops=False
    try:
        from tkinterdnd2 import TkinterDnD
        TkinterDnD._require(root)
        root.drops=True
    except Exception:pass
    if os.name!='nt':root.iconphoto(True,app.images['rabbit'])
    def onmap(e):
        w=e.widget
        if isinstance(w,tk.Misc) and root.night:paint(w,True)
    root.bind_all('<Map>',onmap,add='+')
    root.bind('<Control-d>',lambda e:toggle(app))
    style(root)

def style(root):
    s=ttk.Style(root)
    if not hasattr(root,'oldtheme'):root.oldtheme=s.theme_use()
    if root.night:
        s.theme_use('clam')
        for name in ['TEntry','Treeview','Treeview.Heading','TCombobox','TNotebook','TNotebook.Tab','TFrame']:
            s.configure(name,background=CARD,foreground=PAPER,fieldbackground=DARK,insertcolor=PAPER)
            s.map(name,background=[('selected','#355681')],foreground=[('selected','white')])
    else:s.theme_use(root.oldtheme)

def paint(w,dark):
    if isinstance(w,ttk.Widget) or not w.winfo_exists():return
    try:
        if not hasattr(w,'daycolors'):
            w.daycolors={k:w[k] for k in ('bg','fg','insertbackground','activebackground','activeforeground') if k in w.keys()}
        colors=w.daycolors.copy()
        if dark:
            gold=str(colors.get('bg','')).lower() in (ACCENT,'#ffdf51','#f5da00')
            for k,v in list(colors.items()):
                if k=='bg':
                    if not gold and v not in ('#ed5265','#dc4735'):colors[k]=CARD if isinstance(w,(tk.Button,tk.Entry,tk.Text,tk.Listbox)) or v in ('#f4f6fa','#f3f5f8') else DARK
                elif k=='activebackground':colors[k]='#405873'
                elif k=='fg' and gold:colors[k]='#182231'
                elif v not in ('#12a67a','#d58b27','#e65b67'):colors[k]=PAPER
        w.configure(**colors)
        if hasattr(w,"redraw_icon"):w.redraw_icon()
        if hasattr(w,'surface'):
            w.surface=w.day_surface if not dark or w.day_surface==ACCENT else CARD
            w.itemconfigure('bg',fill=w.surface)
    except (tk.TclError,AttributeError):pass

def toggle(app):
    root=app.root
    root.night=not root.night;app.h['night132']=root.night
    def walk(w):
        paint(w,root.night)
        for sub in w.winfo_children():walk(sub)
    style(root);walk(root);app.save()
    app.theme_btn.config(text='☀' if root.night else '☾')
    app.repaint()

def fade(w):
    try:
        token=w.animation=object()
        w.attributes('-alpha',.84)
        def step(i):
            if not w.winfo_exists() or w.animation is not token:return
            w.attributes('-alpha',min(1,.84+i*.04))
            if i<4:w._root().after(24,lambda:step(i+1))
        w._root().after(22,lambda:step(1))
    except tk.TclError:pass

def remember(ch):
    if ch.w.state()=='normal' and ch.w.winfo_ismapped():
        ch.d['geo132']=[ch.w.winfo_width(),ch.w.winfo_height(),ch.w.winfo_x(),ch.w.winfo_y()]

def restore(ch):
    w=ch.w;g=ch.d.get('geo132')
    if isinstance(g,list) and len(g)==4 and all(type(x)==int for x in g):
        a,b,x,y=g;sw=w.winfo_screenwidth();sh=w.winfo_screenheight()
        a=min(max(a,405),sw);b=min(max(b,475),sh-65)
        w.geometry(f'{a}x{b}+{max(0,min(sw-a,x))}+{max(0,min(sh-b-55,y))}')
    elif w._root().factor>1:
        scale=w._root().factor
        w.geometry(f'{min(int(510*scale),w.winfo_screenwidth())}x{min(int(710*scale),w.winfo_screenheight()-80)}')
    fade(w)

def color(state):
    if any(s in state for s in ('실패','중단','차단','만료')):return '#e65b67'
    if re.search(r'회신 [0-9]|서명 확인',state):return '#12a67a'
    if any(s in state for s in ('처리 중','전송 중','대기','자동 기록')):return '#d58b27'
    return '#8193ac'

def pulse(widget,text):
    def tick(i):
        if not widget.winfo_exists():return
        widget.config(text=text+'  '+('● ○ ○','○ ● ○','○ ○ ●')[i%3])
        widget._root().after(400,lambda:tick(i+1))
    tick(0)

def enable_drop(ch):
    if not ch.app.root.drops:return
    def dropped(e):
        paths=ch.w.tk.splitlist(e.data)
        if len(paths)!=1:return 'refuse_drop'
        preview(ch,paths[0]);return 'copy'
    for w in (ch.w,ch.input,ch.canvas):
        w.drop_target_register('DND_Files')
        w.dnd_bind('<<Drop>>',dropped)

def preview(ch,path=None):
    from desktop import popup,label,button,GOLD
    if not path:path=filedialog.askopenfilename(parent=ch.w,filetypes=[('이미지','*.png *.jpg *.jpeg *.webp *.gif')])
    if not path:return
    try:
        from PIL import Image,ImageTk,ImageOps
        f=Path(path)
        if not f.is_file() or f.stat().st_size>16*1024**2:raise ValueError()
        with Image.open(f,formats=['PNG','JPEG','WEBP','GIF']) as im:
            a,b=im.size
            if a*b>24000000:raise ValueError()
            im.thumbnail((460,380))
            import workbench
            preview_image=ImageOps.exif_transpose(im).convert('RGBA')
            photo=ImageTk.PhotoImage(preview_image,master=ch.w)
            item=workbench.image_data(preview_image,f.name)
    except Exception:
        return mb.showerror('이미지 열기 실패','PNG, JPEG, WebP, GIF 한 장만 지원합니다. 최대 16 MiB · 2,400만 화소',parent=ch.w)
    w=popup(ch.w,'이미지 미리보기','510x550')
    w.photo=photo
    label(w,f.name[:44]+f'   {a} × {b}',14,True).pack(pady=12)
    label(w,'',image=photo).pack(expand=True)
    label(w,'로컬 미리보기 · AI에 이미지가 전송되지 않습니다.',13).pack(pady=6)
    button(w,'축소본을 다음 질문에 보관',lambda:workbench.attach(ch,item,w),GOLD).pack(pady=3)
    button(w,'닫기',w.destroy).pack(pady=2)

def message(ch,widget,text):
    def selected():
        try:return widget.get('sel.first','sel.last')
        except tk.TclError:return ''
    def copy(e=None):
        ch.copy(selected() or text)
        return 'break'
    def menu(e):
        m=tk.Menu(widget,tearoff=0)
        m.add_command(label='선택 복사' if selected() else '전체 복사',command=copy)
        m.add_command(label='인용하기',command=lambda:ch.input.insert('insert','> '+(selected() or text).replace('\n','\n> ')+'\n'))
        m.add_command(label='모두 선택',command=lambda:widget.tag_add('sel','1.0','end-1c'))
        m.tk_popup(e.x_root,e.y_root)
        return 'break'
    widget.bind('<Button-3>',menu)
    if sys.platform=='darwin':widget.bind('<Button-2>',menu)
    widget.bind('<<Copy>>',copy)
    widget.bind('<Control-c>',copy)

def profile(app,name):
    from desktop import popup,label,button,GOLD
    w=popup(app.root,name+' · 프로필','360x360')
    label(w,'',image=app.images.get(name,app.images['rabbit'])).pack(pady=(30,8))
    label(w,name,20,True).pack()
    state=app.status_for(name)
    label(w,'●  '+state,13,True,color(state),wraplength=310).pack(pady=8)
    label(w,'최근 회신  '+app.h.get('receipt',{}).get(name,'기록 없음'),12).pack()
    label(w,'표시는 전달 설정과 회신 기록 기준입니다.',12).pack(pady=8)
    button(w,'채팅 열기',lambda:(w.destroy(),app.direct(name)),GOLD).pack(fill='x',padx=30,pady=4)
    button(w,'연결 설정',lambda:(w.destroy(),app.config('AI 연결',name)),'#e6eff9').pack(fill='x',padx=30)
    fade(w)

def reader(ch,text):
    from desktop import popup,FONT
    from tkinter.scrolledtext import ScrolledText
    w=popup(ch.w,'메시지 전체 보기','580x640')
    box=ScrolledText(w,wrap='word',padx=16,pady=16,font=(FONT,-16),relief='flat',exportselection=False)
    import view241
    box.insert('1.0',text)
    view241.decorate(box,text,FONT)
    box.config(state='disabled')
    box.pack(fill='both',expand=True)
    message(ch,box,text)
    w.bind('<Escape>',lambda e:w.destroy())
