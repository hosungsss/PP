"""Local extraction in a short-lived child. Never execute embedded objects."""
import re,sys,zipfile,io
from pathlib import Path
from xml.etree import ElementTree as XML

def extract(path):
    path=Path(path)
    if not path.is_file() or path.stat().st_size>16*1024**2:raise ValueError()
    ext=path.suffix.lower()
    data=path.read_bytes()
    if ext in ('.md','.csv','.txt'):
        yield data.decode('utf-8-sig')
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
                for p in XML.fromstring(raw).iter():  # nosec B314 - 위에서 DTD·엔터티 선언을 거부한다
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
