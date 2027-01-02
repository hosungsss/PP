"""One Tk heartbeat for all visible streams. Workers only publish masked text."""
import time
import weakref


def paint(app, uid, label, row):
    text = app.previews.get(uid)
    if not text or text == label._pp_last:
        return
    # Keep a bounded preview; verified final replies use the regular renderer.
    label.config(text=text if len(text)<=4096 else '…'+text[-4096:])
    label._pp_last = text
    # Tk submitted the text. This does not measure physical display latency.
    if uid in getattr(app, 'active190', {}):
        row.setdefault('paint240', round(time.monotonic()-app.active190[uid][1], 3))


def watch(app, uid, label, row):
    label._pp_last = None
    label._pp_row = row
    if not hasattr(app, 'visible240'):
        app.visible240 = weakref.WeakValueDictionary()
    app.visible240[uid] = label
    paint(app, uid, label, row)


def flush(app):
    visible = getattr(app, 'visible240', None)
    if visible:
        for uid, label in list(visible.items()):
            if uid not in app.previews or not label.winfo_exists():
                visible.pop(uid, None)
            else:
                paint(app, uid, label, label._pp_row)


def waiting(sent, used):
    return any(uid not in used
               and rec['state'] != '만료' and not rec['state'].endswith('취소')
               for uid,rec in sent.items())


def interval(age, previous):
    # Fast initial checks, then reduce requests for slow external schedules.
    return 3 if age < 30 else min(10, max(5, previous*2))
