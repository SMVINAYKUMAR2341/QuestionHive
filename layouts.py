import fitz,re,io,json
from docx import Document
from pathlib import Path
def slot(label,m,marks,original,**kw):
    return dict(label=label,module=str(m),marks=int(marks or 0),original=original,topic='',outcome='',bl='',hold=False,**{k:v for k,v in kw.items() if k not in ('bl','hold')}) | {k:v for k,v in kw.items() if k in ('bl','hold')}
def paragraphs(d):
    yield from d.paragraphs
    seen=set()
    for tb in d.tables:
        for r in tb.rows:
            for cell in r.cells:
                if cell._tc not in seen:
                    seen.add(cell._tc);yield from cell.paragraphs
def wordslots(data):
    rows=[]
    for i,p in enumerate(paragraphs(Document(io.BytesIO(data)))):
        for a in re.finditer(r'\{\{([^|{}]+)\|([^|{}]+)\|(\d+)(?:\|([^{}]+))?\}\}',p.text):
            rows.append(slot(a[1],a[2],a[3],a[0],para=i,bl=a[4] or ''))
    return rows
def frame(page,box):
    x,y,r,b=box
    words=[s for z in page.get_text('dict')['blocks'] for l in z.get('lines',[]) for s in l['spans'] if x<=s['origin'][0]<r and y<s['origin'][1]<b and s['text'].strip()]
    if not words:return {}
    first=words[0]
    return dict(page=page.number,box=list(box),x=first['origin'][0],baseline=first['origin'][1],font=first['font'],size=first['size'])
def pdfslots(data):
    doc=fitz.open(stream=data,filetype='pdf');rows=[];m='';q=''
    for p in doc:
        tables=p.find_tables().tables
        tb=max(tables,key=lambda t:t.row_count*t.col_count,default=None)
        start=len(rows)
        if tb and tb.col_count>=3:
            for rr,cs in zip(tb.rows,tb.extract()):
                cs=[(s or '').strip() for s in cs]
                mm=re.search(r'\b(?:module|unit)\s*[-:]?\s*(\w+)',cs[0],re.I)
                if mm:m=mm[1];continue
                if re.fullmatch(r'(?:Q[. -]*)?\d+[.]?',cs[0],re.I):q=cs[0]
                col=max(range(len(cs)),key=lambda i:len(cs[i]))
                if not q or col==0 or len(cs[col])<10 or not rr.cells[col]:continue
                marks=next((s for s in reversed(cs[col+1:]) if s.isdigit()),0)
                bl=next((s for s in cs[col+1:] if re.fullmatch('L[1-6]',s,re.I)),'')
                box=rr.cells[col];a=frame(p,box)
                if not a:continue
                hold=box[3]-box[1]>70 or bool(re.search('following data|following graph|given graph|below instance|directed graph|below figure',cs[col],re.I))
                rows.append(slot(q+(' '+cs[1] if col>1 else ''),m,marks,cs[col],bl=bl,hold=hold,**a))
        if start!=len(rows):continue
        # Numbered / lettered questions in unruled digital papers.
        q='';part=[];count=0;total=0;prev=None
        for z in p.get_text('rawdict')['blocks']:
            for l in z.get('lines',[]):
                for s in l['spans']:
                    txt=''.join(c['c'] for c in s['chars'])
                    h=re.match(r'^\s*Q[. -]*(\d+)',txt,re.I)
                    if h:q='Q'+h[1];prev=None;continue
                    if not q:continue
                    if 'any' in txt.lower() and not re.match(r'^\s*(?:[a-zA-Z]|\d+)[.)]?\s+',txt):
                        match=re.search(r'any\s*(\d+)',txt,re.I);count=int(match[1]) if match else 0
                    a=re.fullmatch(r'\s*\[(\d+)\]\s*',txt)
                    if a:
                        if prev is None:total=int(a[1])
                        elif abs(prev['baseline']-s['origin'][1])<2:prev['marks']=int(a[1])
                    mat=re.match(r'^\s*(\d+|[a-zA-Z])[.)]?\s+(.{5,})',txt)
                    if mat:
                        x,y=s['chars'][mat.start(2)]['origin'];size=s['size']
                        prev=slot(q+' '+mat[1],m,total//count if count else 0,mat[2],choose=count,page=p.number,box=[x-1,y-size*.8,p.rect.width*.90,y+size*.24],x=x,baseline=y,size=size,font=s['font'])
                        rows.append(prev)
                    elif prev and len(txt.strip())>4 and 'Bold' not in s['font'] and 0<s['origin'][1]-prev['baseline']<prev['size']*1.4 and abs(s['origin'][0]-prev['x'])<16:
                        prev['box'][3]=s['origin'][1]+prev['size']*.24;prev['original']+=' '+txt.strip()
    return rows
def fillword(data,pairs):
    d=Document(io.BytesIO(data));ps=list(paragraphs(d))
    for v,q in pairs:
        p=ps[v['para']];r=next((r for r in p.runs if v['original'] in r.text),None)
        if r is None:raise ValueError('Keep each Word placeholder in a single formatting run.')
        r.text=r.text.replace(v['original'],q,1)
    b=io.BytesIO();d.save(b);return b.getvalue()
def fillpdf(data,pairs):
    import numpy as np
    doc=fitz.open(stream=data,filetype='pdf')
    def pix(p):
        pm=p.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False)
        return np.frombuffer(pm.samples,np.uint8).reshape(pm.height,pm.width,3).copy()
    for p in doc:
        active=[(v,q) for v,q in pairs if v['page']==p.number]
        if not active:continue
        ops=[];fonts={}
        for v,q in active:
            x,y,r,b=v['box'];size=v['size'];base=v['baseline']
            matches=[f for f in p.get_fonts() if f[3].split('+')[-1]==v['font']]
            matches.sort(key=lambda f:f[5]!='Identity-H')
            if not matches:raise ValueError('Unsupported font. Use reflow.')
            fid,_,_,_,tag,encoding=matches[0];fonts[tag]=fid
            if encoding=='Identity-H':
                stream=doc.xref_stream(int(doc.xref_get_key(fid,'ToUnicode')[1].split()[0])).decode('latin1')
                enc={chr(int(u,16)):a for a,u in re.findall(r'<(....)> <(....)>',stream)}
                if ' ' not in enc and '\t' in enc:enc[' ']=enc['\t']
            else:
                start=int(doc.xref_get_key(fid,'FirstChar')[1]);ws=list(map(float,re.findall(r'[\d.]+',doc.xref_get_key(fid,'Widths')[1])))
                enc={chr(start+i):f'{start+i:02x}' for i,w in enumerate(ws) if w}
            q=' '.join(q.split());missing=set(q)-enc.keys()
            if missing:raise ValueError(f"{v['label']} missing font characters {missing}. Shorten or edit, or use reflow.")
            lines=['']
            for word in q.split():
                s=(lines[-1]+' '+word).strip()
                if fitz.get_text_length(s,fontname='tiro',fontsize=size)>r-v['x']-6:lines.append(word)
                else:lines[-1]=s
            for i,s in enumerate(lines):
                yy=base+i*size*1.14
                if not s or yy>b-1:raise ValueError(v['label']+' overflows. Shorten or use reflow.')
                ops.append(f'BT /{tag} {size} Tf 0 Tc 0 Tw 1 0 0 1 {v["x"]} {p.rect.height-yy} Tm <{"".join(enc[a] for a in s)}> Tj ET')
            p.add_redact_annot(fitz.Rect(x+.3,y+size*.36,r-.5,b-size*.32),fill=False,cross_out=False)
        p.apply_redactions(images=0,graphics=0);p.clean_contents()
        for tag,fid in fonts.items():doc.xref_set_key(p.xref,'Resources/Font/'+tag,f'{fid} 0 R')
        i=p.get_contents()[0];doc.update_stream(i,b'q\n'+doc.xref_stream(i)+b'\nQ\nq 0 g\n'+'\n'.join(ops).encode()+b'\nQ')
    result=doc.tobytes(garbage=4,deflate=True)
    orig=fitz.open(stream=data,filetype='pdf');out=fitz.open(stream=result,filetype='pdf')
    for p in out:
        diff=np.any(pix(orig[p.number])!=pix(p),axis=2)
        for v,q in pairs:
            if v['page']!=p.number:continue
            x,y,r,b=v['box'];diff[int(y*2):int(b*2)+1,int(x*2):int(r*2)+1]=False
            actual=''.join(w[4] for w in p.get_text('words') if x<(w[0]+w[2])/2<r and y<(w[1]+w[3])/2<b)
            if ''.join(actual.split())!=''.join(q.split()):raise ValueError(v['label']+' text mismatch. Use reflow.')
        if diff.any():raise ValueError('Unexpected layout change. Use reflow.')
    return result
