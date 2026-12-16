from academic import *
from layouts import slot,pdfslots,wordslots
from pathlib import Path
import os,subprocess,shutil,unicodedata,json
from collections import Counter
def ocr(page,height=1850):
    from docengine import tesseract_exe
    exe=tesseract_exe()
    if not exe:raise ValueError('Tesseract OCR not found. Set TESSERACT_EXE (RUN.bat uses D:\\AI\\Tesseract\\tesseract.exe).')
    k=height/page.rect.height
    return subprocess.run([exe,'stdin','stdout','-l','eng'],input=page.get_pixmap(matrix=fitz.Matrix(k,k)).tobytes('png'),env=dict(os.environ,OMP_THREAD_LIMIT='1'),capture_output=True,timeout=180,check=True).stdout.decode('utf8','replace')
def syllabus(pages):
    lines=[[l.strip() for l in t.splitlines() if l.strip()] for t in pages]
    counts=Counter(x for page in lines for x in set(page[:3]+page[-3:]))
    return '\n'.join(x for page in lines for i,x in enumerate(page) if not ((i<3 or i>=len(page)-3) and counts[x]>1 and not re.match(r'(?i)^(module|unit|block)',x)))
def match_topic(topic,topics,local=None,model=''):
    if not topic.strip() or meta.search(topic):return None
    for t in topics:
        if clean(topic)==clean(t):return t
    words=set(clean(topic).split())
    if len(words)>=2:
        hits=[t for t in topics if words==set(clean(t).split())]
        if len(hits)==1:return hits[0]
    if not topics or not local:return None
    # Only accept a single high-margin embedding match. Use the actual source phrase for retrieval.
    try:
        import numpy as np
        models=[x['name'] for x in local('tags')['models'] if 'embed' in x['name']]
        if not models and model and model!='extractive':models=[model]
        if not models:return None
        a=np.array(local('embed',dict(model=models[0],input=[topic]+topics))['embeddings'])
        a/=np.maximum(np.linalg.norm(a,axis=1,keepdims=True),1e-9)
        sim=a[1:]@a[0];i=int(np.argmax(sim))
        if sim[i]>=.79 and (len(sim)==1 or sim[i]-sorted(sim)[-2]>=.055):return topics[i]
    except Exception:pass
    return None
def distribute(rows,details):
    used=defaultdict(Counter)
    pending=[]
    for r in rows:
        m=r['module'];topics=details.get(m,{}).get('topics',[])
        t=match_topic(r.get('topic',''),topics)
        if r.get('question') or r.get('manual') or t:
            if t:used[m][t]+=1
        else:pending.append(r)
    for r in pending:
        m=r['module'];topics=details.get(m,{}).get('topics',[])
        r['topic']=min(topics,key=lambda t:used[m][t],default='')
        used[m][r['topic']]+=1
def extractive(v,refs,avoid):
    # Source-grounded short answers. Require the canonical topic in a contiguous reference span.
    topic=v['topic'];n=v['marks']
    candidates=[]
    for src,text in refs:
        for line in re.split(r'(?<=[.!?])\s+(?=[‘“A-Z0-9])|\n+',text):
            if not 28<=len(line)<=550 or '?' in line:continue
            if ' '+clean(topic)+' ' not in ' '+clean(line)+' ':continue
            if line not in [x[1] for x in candidates]:candidates.append((src,line))
    if not candidates:raise ValueError('No complete reference sentence for '+topic+'. Choose another topic or use Ollama.')
    count=min(len(candidates),n,max(1,(n+2)//3))
    q=next((t for t in [f'Explain {topic} using {count} key points from the course material.' if count>1 else f'Explain the term “{topic}” in your own words.',f'Write a brief note on {topic}.'] if t not in avoid),None)
    if not q:raise ValueError('Choose another topic to avoid duplicates.')
    return q,[dict(answer=re.sub(r'(?i)\s+\d+\s*(?:marks?\b|M\s*[-–]\s*(?:explanation|diagram|mapping))','',line).strip('‘’ '),marks=n//count+int(j<n%count),source=src,quote=line) for j,(src,line) in enumerate(candidates[:count])]
def scan_rows(pages):
    rows=[];q=m='';part=0
    for i,t in enumerate(pages):
        if re.search(r'(?im)^\s*(?:scheme\s*(?:&|and)\s*solution|answer key|solutions?|marking scheme)\b',t):break
        for l in t.splitlines():
            h=re.search(r'(?i)\b(?:m[o0e]dule|unit|block)\s*[-–—.:]*\s*(\d+|[ivx]+)\b',l)
            if h:m=norm(h[1]);continue
            h=re.match(r'(?i)^\s*Q\s*[. -]?\s*(\d+)\b',l)
            if h:q='Q'+h[1];part=0
            if not q:continue
            a=re.search(r"""(?i)(?<!\d)(\d{1,2})\s*[|/)}\]"' ]+\s*[L1]([1-6])\b""",l)
            if not a:
                a=re.search(r'\[(\d{1,2})\]\s*$',l) if h else None
            if not a:continue
            part+=1
            rows.append(dict(label=q+' '+(chr(96+part) if part<27 else str(part)),module=m,marks=int(a[1]),original=l,bl='L'+a[2] if a.lastindex==2 else '',group='M'+m if m else q,branch=q,page=i))
    return rows
def review_template(path):
    if not path:return None
    note='';items=[];n=0
    if path.suffix=='.pdf':
        d=fitz.open(path);n=len(d)
        def texts():
            for p in d:
                t=p.get_text()
                if len(t.strip())<25:
                    t=ocr(p)
                    if re.search(r'(?im)^Q[. ]*\d+',t):
                        alt=ocr(p,1800)
                        if len(scan_rows([alt]))>len(scan_rows([t])):t=alt
                if re.search(r'(?i)\b(?:scheme\s*modifications|answer key|scheme\s*&\s*solution)\b',t):break
                yield t
        try:items=scan_rows(texts())
        except Exception as err:note=str(err)
    return dict(items=items,count=n,note=note,file=path.name)
def accept_scan(s):
    rows=[]
    for x in s['review']['items']:
        m=x['module'] if x['module'] in s['mods'] else list(s['mods'])[len(rows)%len(s['mods'])]
        r=slot(x['label'],m,x['marks'],x['original'],bl=x['bl'],group=x['group'],branch=x['branch'])
        r.update(question='',steps=[],refs=[]);rows.append(r)
    if not rows:raise ValueError('No recognized rows. Choose a manual layout.')
    distribute(rows,s['analysis']);return rows
