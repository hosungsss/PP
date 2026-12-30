"""Generate disposable test documents in an empty test directory before studio_test."""
from pathlib import Path
import fitz,docx,pptx
for ext in ('docx','pptx','pdf'):
    if Path('test.'+ext).exists():raise FileExistsError(ext)
d=fitz.open()
d.new_page().insert_text((55,55),'Alpha 123')
d.save('test.pdf')
w=docx.Document()
w.add_paragraph('Alpha 123')
w.save('test.docx')
s=pptx.Presentation()
s.slides.add_slide(s.slide_layouts[0]).shapes.title.text='Alpha 123'
s.save('test.pptx')
