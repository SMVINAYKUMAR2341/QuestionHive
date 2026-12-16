from layouts import *
from fastapi import Response
from academic import totals
import shutil,tempfile,subprocess,base64
def fields(raw,rows):
    out=[]
    for p in fitz.open(stream=raw,filetype='pdf'):
        sub=[r for r in rows if r.get('page')==p.number]
        top=min((r['box'][1] for r in sub),default=0)
        for b in p.get_text('dict')['blocks']:
            for line in b.get('lines',[]):
                for sp in line['spans']:
                    t=sp['text'].strip();x,y=sp['origin'];box=sp['bbox']
                    if not t:continue
                    k=next((i for i,r in enumerate(rows) if r.get('page')==p.number and r['box'][1]<y<r['box'][3] and x>=r['box'][2]-1),None)
                    if k!=None and re.fullmatch('L[1-6]|[0-9]+',t):role='bl' if t.startswith('L') else 'marks'
                    elif y<top-12 or y>p.rect.height-44:
                        role='duration' if re.search(r'(?i)time|duration',t) else 'total' if re.search(r'(?i)(?:max|total).*marks',t) else 'text'
                    else:continue
                    out.append(dict(page=p.number,role=role,row=k,text=t,rect=box,origin=sp['origin'],size=sp['size'],bold='Bold' in sp['font']))
    return out
def render(root,s,final=False):
    raw=(root/s['id']/('template'+s['kind'])).read_bytes()
    pairs=[(v,v['question']) for v in s['rows'] if v['question'].strip()]
    if s['kind']=='.docx':
        b=fillword(raw,pairs)
        exe=shutil.which('soffice') or r'C:\Program Files\LibreOffice\program\soffice.exe'
        if not Path(exe).exists():raise ValueError('Install LibreOffice for Word preview or use the A4 layout.')
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'paper.docx';f.write_bytes(b)
            subprocess.run([exe,'-env:UserInstallation='+(Path(tmp)/'profile').as_uri(),'--headless','--convert-to','pdf','--outdir',tmp,str(f)],check=True,timeout=45)
            return f.with_suffix('.pdf').read_bytes()
    fs=fields(raw,s['rows']);ex=s['exam']
    doc=fitz.open(stream=fillpdf(raw,pairs) if pairs else raw,filetype='pdf')
    for p in doc:
        changes=[]
        for j,a in enumerate(fs):
            if a['page']!=p.number:continue
            t=a['text'];r=a['role']
            if r in ('marks','bl'):
                v=s['rows'][a['row']];new=str(v[r]).zfill(len(t)) if r=='marks' else v[r]
            elif r=='total':new=re.sub(r'\d+\s*$',str(ex['total']),t)
            elif r=='duration':new=t.split(':')[0]+': '+ex['duration']
            else:new=ex.get('edits',{}).get(str(j),t)
            if t==new:continue
            x,y=a['origin'];rect=fitz.Rect(a['rect']);font='tibo' if a['bold'] else 'tiro'
            size=min(a['size'],(p.rect.width-x-5)/max(.1,fitz.get_text_length(new,fontname=font,fontsize=1)))
            if size<a['size']*.76 or fitz.get_text_length(new,fontname=font,fontsize=size)>max(rect.width+12,rect.width*1.35):raise ValueError('Shorten the template field '+t)
            p.add_redact_annot(fitz.Rect(rect.x0+1,y-a['size']*.5,rect.x1-1,y-1),fill=False,cross_out=False)
            changes.append(((x,y),new,font,size))
        if changes:
            p.apply_redactions(images=0,graphics=0)
            for xy,new,font,size in changes:p.insert_text(xy,new,fontname=font,fontsize=size)
    return doc.tobytes(garbage=4,deflate=True)
def register(app,root,get,update):
    @app.get('/fields/{id}')
    def getfields(id:str):
        s=get(id)
        return fields((root/id/'template.pdf').read_bytes(),s['rows']) if s['kind']=='.pdf' else []
    @app.post('/preview/{id}')
    def preview(id:str,state:dict,page:int=0,download:bool=False,original:bool=False):
        s=update(id,state)
        if download:
            if any(not v['question'].strip() for v in s['rows']) or totals(s['rows'],s['attempts'])!=s['exam']['total']:raise ValueError('Review all marks and questions')
        raw=(root/id/'template.pdf').read_bytes() if original and not download else render(root,s)
        if download:return Response(raw,media_type='application/pdf')
        doc=fitz.open(stream=raw,filetype='pdf');p=doc[min(page,len(doc)-1)]
        return dict(count=len(doc),png=base64.b64encode(p.get_pixmap(matrix=fitz.Matrix(1.65,1.65)).tobytes('png')).decode())
