import re,fitz,unicodedata
from docx import Document
from collections import defaultdict
def norm(x):
    roman='I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX'.split()
    return str(roman.index(x.upper())+1) if x.upper() in roman else x
def modules(text):
    result={}
    parts=re.split(r'(?im)^\s*(?:module|unit|block)\s*[-–.:]?\s*(\d+|[ivx]+)\b',text)
    for m,t in zip(parts[1::2],parts[2::2]):result[norm(m)]=result.get(norm(m),'')+' '+t.strip()
    return result or {'1':text}
meta=re.compile(r'(?i)\b(?:hours?|hrs?|credits?|semester|syllabus|marks?|course code|exam(?:ination)? type|no of|page \d+|annexure|teaching.learning|pedagogy|university|institute of|lecture plan|tutorials?|duration)\b|^(?:date|printed|copyright|approved|department|branch|faculty|academic year|prepared by|version|effective from|regulation|scheme|subject code|subject name|course title|course objectives?|www|https?|of)\b|\b\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}\b|\bpage\s*[:.-]|\b\d+\s+of\s+\d+|^(@|#|CO\d|PO\d|PSO\d|\d{6})')
def clean(t):return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',t).casefold()))
def valid(t,source):
    return len(re.findall(r'[^\W\d_]',t))>=2 and not meta.search(t.strip()) and ' '+clean(t)+' ' in ' '+clean(source)+' '
def analysis(mods):
    result={}
    for m,source in mods.items():
        t=re.split(r'(?im)^\s*(?:assessment methods|course outcomes?|text\s*books?|reference books?|assessment details|web links|teaching.learning process|CIE\s+marks|program outcomes?)\b',source)[0]
        topics=[];refs=[]
        for line in t.splitlines():
            line=re.sub(r'(?i)(?:@#\s*\d+|\bpage\s*[:.-]?\s*\d+(?:\s*(?:of|/)\s*\d+)?|\b\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}\b).*','',line).strip()
            if re.match(r'(?i)^(?:no\.?\s*of\s*hours?|credits?|course code|total hours?|teaching hours?|page\b|date\b|semester|examination marks|department|university|academic year|©|www\.|https?:|printed|subject code)',line):continue
            if re.match(r'(?i)^\s*(chapter|text\s*book|ref\.? book|sections?)\b',line):
                refs.append(line);continue
            line=re.sub(r'(?i)(?:(?:no\.?\s*)?of\s+|teaching\s+|total\s+)?(?:hours?|hrs?)\s*[:.-]?\s*\d*','',line)
            for x in re.split('[,;:•]|\\.\\s+',line):
                x=x.strip(' .–-\t()')
                if 2<=len(x)<160 and valid(x,source) and x not in topics:topics.append(x)
        h=re.search(r'(?i)(?:hours?|hrs?)\s*[:.-]?\s*(\d+)|(\d+)\s*(?:hours?|hrs?)',source)
        topics=list({clean(x):x for x in topics}.values())
        topics=[x for x in topics if x.casefold() not in ('introduction','no','of','the','and','no.','overview','course','chapter','general instructions') ]
        result[m]=dict(title=next(iter(topics),''),topics=topics,subtopics=topics[1:],hours=(h[1] or h[2]) if h else '',references=refs)
    return result
def outcomes(text,path):
    names={};matrix={}
    for code,desc in re.findall(r'(?im)^\s*((?:PSO|PO|CO)\s*\d+)\s*[:.\-–]?\s*([^\n]*)',text):
        key=code.replace(' ','').upper()
        if re.search('[A-Za-z]{3}',desc):names.setdefault(key,desc.strip())
    tables=[]
    if path and path.suffix=='.pdf':
        for p in fitz.open(path):tables.extend(t.extract() for t in p.find_tables().tables)
    if path and path.suffix=='.docx':
        tables=[[[c.text for c in r.cells] for r in t.rows] for t in Document(path).tables]
    for table in tables:
        headers={}
        for row in table:
            cells=[re.sub(r'\s+','',x or '').upper() for x in row]
            cols={i:x for i,x in enumerate(cells) if re.fullmatch(r'(?:PSO|PO|PS)\d+',x)}
            if cols:headers=cols if len(set(cols.values()))==len(cols) else {};continue
            co=next((x for x in cells if re.fullmatch(r'CO\d+',x)),None)
            if co and headers:
                names.setdefault(co,'')
                for i,x in headers.items():
                    names.setdefault(x,'')
                    if i<len(cells) and cells[i] in ['1','2','3','Y','X','✓']:matrix.setdefault(co,[]).append(x)
    return dict(names=names,matrix={k:list(dict.fromkeys(v)) for k,v in matrix.items()},tables=tables)
def totals(rows,attempts):
    groups=defaultdict(lambda:defaultdict(int))
    for i,v in enumerate(rows):
        if type(v['marks'])!=int or v['marks']<1:raise ValueError('Every part needs positive whole marks')
        groups[v.get('group') or str(i)][v.get('branch') or 'A']+=v['marks']
    total=0
    for g,b in groups.items():
        n=attempts.get(g,1)
        if type(n)!=int or not 1<=n<=len(b):raise ValueError('Check attempts for '+g)
        if n<len(b) and len(set(b.values()))!=1:raise ValueError(g+' has unequal options '+str(dict(b)))
        total+=sum(list(b.values())[:n])
    return total
