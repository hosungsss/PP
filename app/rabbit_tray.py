import queue, threading
from pathlib import Path
class Tray:
    def __init__(self):
        self.q=queue.Queue()
        self.ready=False
        threading.Thread(target=self.run,daemon=True).start()
    def action(self):
        try:return self.q.get_nowait()
        except queue.Empty:return None
    def notice(self,count):
        if not self.ready:return
        try:
            import win32gui as g
            g.Shell_NotifyIcon(g.NIM_MODIFY,(self.hwnd,1,g.NIF_INFO,0,0,'',f'새 답변 {count}개가 도착했습니다.',5000,'빨리빨리',1))
        except Exception:return
    def close(self):
        if self.ready:
            import win32gui as g
            g.PostMessage(self.hwnd,16,0,0)
    def run(self):
        import win32gui as g,win32con as c,win32api
        msg=c.WM_USER+80
        def callback(h,m,w,l):
            if m==msg:
                if l in (c.WM_LBUTTONUP,0x405):self.q.put('show')
                if l==c.WM_RBUTTONUP:
                    menu=g.CreatePopupMenu()
                    try:
                        g.AppendMenu(menu,0,1,'빨리빨리 열기')
                        g.AppendMenu(menu,0,2,'완전히 종료')
                        g.SetForegroundWindow(h)
                        opt=g.TrackPopupMenu(menu,256|2,*win32api.GetCursorPos(),0,h,None)
                        if opt:self.q.put('quit' if opt==2 else 'show')
                    finally:g.DestroyMenu(menu)
                return 0
            if m==c.WM_DESTROY:
                g.Shell_NotifyIcon(g.NIM_DELETE,(h,1));g.PostQuitMessage(0);return 0
            return g.DefWindowProc(h,m,w,l)
        wc=g.WNDCLASS()
        wc.lpszClassName='Ppalli080Tray'
        wc.hInstance=win32api.GetModuleHandle(None)
        wc.lpfnWndProc=callback
        atom=g.RegisterClass(wc)
        self.hwnd=g.CreateWindow(atom,'',0,0,0,0,0,0,0,wc.hInstance,None)
        icon=g.LoadImage(0,str(Path(__file__).with_name('Rabbit.ico')),c.IMAGE_ICON,16,16,c.LR_LOADFROMFILE)
        g.Shell_NotifyIcon(g.NIM_ADD,(self.hwnd,1,g.NIF_ICON|g.NIF_MESSAGE|g.NIF_TIP,msg,icon,'빨리빨리 2.4.2 · 열기 / 우클릭 종료'))
        self.ready=True
        g.PumpMessages()
