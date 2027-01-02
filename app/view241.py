"""Bounded chat pages and non-executing, source-preserving Markdown styles."""
import re

PAGE=16


def bounds(messages,anchor,limit=PAGE):
    end=len(messages)
    start=max(0,end-limit)
    if anchor is not None:
        for idx,item in enumerate(messages):
            if item is anchor:
                start=min(idx,start)
                break
    return start,min(start+limit,end)


def styles(text):
    fenced=False
    for n,line in enumerate(text.split('\n'),1):
        s=line.lstrip()
        if s.startswith('```'):
            fenced=not fenced
            yield n,'code'
        elif fenced:yield n,'code'
        elif re.match(r'#{1,6}\s',s):yield n,'heading'
        elif s.startswith('|') and s.count('|')>=2:yield n,'table'
        elif s.startswith('> '):yield n,'quote'


def decorate(box,text,font):
    box.tag_configure('heading',font=(font,-19,'bold'),spacing1=8,spacing3=5)
    box.tag_configure('code',font='TkFixedFont',background='#243148',foreground='#f1f6ff',lmargin1=8,lmargin2=8)
    box.tag_configure('table',font='TkFixedFont',background='#e5edf7',foreground='#193253')
    box.tag_configure('quote',lmargin1=12,lmargin2=12,foreground='#667c99')
    for n,style in styles(text):
        box.tag_add(style,f'{n}.0',f'{n}.end')


def shift(start,count,visible,direction,limit=PAGE):
    """Move half a window while keeping the first visible message mounted."""
    anchor=start+visible
    step=max(1,limit//2)
    if direction<0:return max(0,start-step,anchor-limit+1)
    return max(0,min(start+step,anchor,count-limit))
