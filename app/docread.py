"""Local extraction in a short-lived child. Never execute embedded objects."""
import re,sys,zipfile,io
from pathlib import Path
from xml.etree import ElementTree as XML

def spreadsheet(data):
    # Read stored values only. No formulas, hyperlinks, macros or external references.
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts=[n for n in z.namelist() if re.fullmatch(r'xl/(sharedStrings|worksheets/sheet[0-9]+)\.xml',n)]
        if len(set(parts))!=len(parts) or len(parts)>101 or sum(z.getinfo(n).file_size for n in parts)>16*1024**2:
            raise ValueError()
        def tree(name):
            raw=z.read(name)
            if b'<!' in raw or b'\0' in raw:raise ValueError()
            return XML.fromstring(raw)
        def text(node):
            return ''.join(x.text or '' for x in node.findall('.//{*}t'))
        shared='xl/sharedStrings.xml'
        pool=[text(si) for si in tree(shared).findall('{*}si')] if shared in parts else []
        for name in sorted(set(parts)-{shared},key=lambda n:int(re.search('[0-9]+',n)[0])):
            yield '## '+Path(name).stem+' (원시 값)'
            for cell in tree(name).iter():
                if cell.tag.split('}')[-1]!='c':continue
                kind=cell.get('t')
                value=cell.findtext('{*}v') or ''
                if cell.find('{*}f') is not None:value='[수식 생략]'
                elif kind=='inlineStr':value=text(cell)
                elif kind=='s':
                    if not value.isdecimal() or int(value)>=len(pool):raise ValueError()
                    value=pool[int(value)]
                if value:yield cell.get('r','?')+' '+value

def extract(path):
    path=Path(path)
    if not path.is_file() or path.stat().st_size>16*1024**2:raise ValueError()
    ext=path.suffix.lower()
    data=path.read_bytes()
    if ext in ('.md','.csv','.txt'):
        yield data.decode('utf-8-sig')
    elif ext=='.xlsx':yield from spreadsheet(data)
    elif ext=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(data))
        for i,page in enumerate(reader.pages):
            if i>=100:
                yield '… 100쪽 이후 생략'
                break
            yield f'\n## {i+1}쪽\n'+(page.extract_text() or '[텍스트 없음]')
    else:
        pattern={'.docx':r'word/document.xml','.pptx':r'ppt/slides/slide[0-9]+.xml','.hwpx':r'Contents/section[0-9]+.xml'}[ext]
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            parts=[n for n in z.namelist() if re.fullmatch(pattern,n)]
            if not parts or len(parts)>300 or sum(z.getinfo(n).file_size for n in parts)>24*1024**2:raise ValueError()
            for n in sorted(parts,key=lambda n:int((re.findall('[0-9]+',n) or ['0'])[0])):
                raw=z.read(n)
                if b'<!' in raw or b'\x00' in raw:raise ValueError()
                if ext!='.docx':yield '## '+Path(n).stem
                for p in XML.fromstring(raw).iter():
                    if p.tag.split('}')[-1]=='p':
                        yield ''.join(x.text or '' for x in p.iter() if x.tag.split('}')[-1]=='t')

def read(path):
    chunks=[];size=0
    for s in extract(path):
        chunks.append(s[:120000-size]);size+=len(s)+1
        if size>=120000:
            chunks.append('… 길이 제한으로 생략');break
    text='\n'.join(chunks).strip()
    if not text or '\0' in text:raise ValueError()
    return text

if __name__=='__main__':
    sys.stdout.buffer.write(read(sys.argv[1]).encode())
