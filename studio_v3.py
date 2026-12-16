"""Local faculty tools and durable job history."""
import csv
import io
import json
import re
import shutil
import time
import uuid
import zipfile
from copy import deepcopy
from difflib import SequenceMatcher

from fastapi import Body, UploadFile, Response
from docx import Document
import generator
import examplan
import supervisor
from fastapi import Form
import marks
import studio_v2
import wordexport


def clean_pages(pages):
    from collections import Counter
    pages = [p.strip().splitlines() for p in pages]
    edges = Counter(t.strip() for p in pages if p for t in set((p[0],p[-1])))
    for lines in pages:
        if lines and re.fullmatch(r'(index|table of contents|copyright|acknowledgements)',lines[0].strip(),re.I):
            yield ''
            continue
        yield '\n'.join(t for i,t in enumerate(lines) if 0<i<len(lines)-1 or
                        len(lines)<3 or edges[t.strip()]<max(3,len(pages)*.4))


def sets(s):
    return {s.get('active_set','A'):s['rows'], **s.get('other_sets',{})}


def focus(s, target):
    active = s.get('active_set','A')
    if active != target:
        other = s['other_sets']
        other[active] = s['rows']
        s['rows'] = other.pop(target)
        s['active_set'] = target


def prepare(s, mode, indices, answer, replace_edited=False):
    tasks = []
    if mode == 'batch':
        for name in 'ABC':
            if name in sets(s):
                continue
            rows = deepcopy(s['rows'])
            for r in rows:
                for key in ('locked','gen','edited','pending_task','image','formula','answerDiagram'):
                    r.pop(key,None)
                r.update(id=uuid.uuid4().hex[:10], question='',rich='',steps=[],refs=[],issues=[],
                         translations={},rev=0,status='pending',error='')
            s.setdefault('other_sets',{})[name] = rows
    for name, rows in sorted(sets(s).items()):
        if mode not in ('batch','resume') and name != s.get('active_set','A'):
            continue
        for i in dict.fromkeys(indices):
            r = rows[i]
            kind = 'answer' if answer else 'question'
            if mode in ('batch','resume','failed'):
                kind = r.get('pending_task') or ('question' if mode=='batch' and not r.get('question') else '')
            if not kind or r.get('locked') or r.get('status')=='validated':
                continue
            if kind=='question' and ((r.get('edited') and not replace_edited) or r.get('figure')):
                continue
            if kind=='answer' and not r.get('question'):
                raise ValueError(r['label']+' needs question text first.')
            r.update(pending_task=kind,status='queued',error='',rev=r.get('rev',0)+1)
            tasks.append((name,i))
    if not tasks:
        raise ValueError('No eligible tasks. Edited and approved questions are protected.')
    return tasks


def checkpoint(db, pid, job):
    with db() as c:
        c.execute('REPLACE INTO generation_jobs VALUES(?,?,?,?)',
                  (job['uid'],pid,time.time(),json.dumps(job)))
        c.executemany('REPLACE INTO job_tasks VALUES(?,?,?)',
                      [(job['uid'],key,status) for key,status in job['tasks'].items()])


def ranges(s, field):
    totals = {}
    for key in {r.get(field) or 'Unassigned' for r in s['rows']}:
        low = high = offered = 0
        for group, opts in marks.options(s['rows']).items():
            n = s['attempts'].get(group,1)
            values = sorted(sum(r['marks'] for r in rows if (r.get(field) or 'Unassigned')==key)
                            for rows in opts.values())
            low += sum(values[:n])
            high += sum(values[-n:])
            offered += sum(values)
        totals[key] = dict(minimum=low,maximum=high,offered=offered)
    return totals


def compare(s):
    out = {}
    for name in sets(s):
        item = dict(s,other_sets=dict(s.get('other_sets',{})))
        focus(item,name)
        out[name] = dict(studio_v2.report(item), ranges={k:ranges(item,k) for k in
                         ('module','topic','difficulty','bl','co')},
                         complete=sum(bool(r.get('question')) for r in item['rows']))
    return out


def similarity(a,b):
    def signature(p):
        return [(str(r.get('q')),str(r.get('part')),r.get('section'),r.get('choice_kind'),
                 r.get('after_or',False),r.get('marks')) for r in p.get('rows',[])]
    if not a.get('rows') or not b.get('rows'):
        return 0
    return round(80*SequenceMatcher(None,signature(a),signature(b)).ratio()
                 +10*(a.get('attempts')==b.get('attempts'))
                 +10*(a.get('layout',{}).get('paper_style')==b.get('layout',{}).get('paper_style')))


def register(api,h):
    with h.db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS generation_jobs(uid TEXT PRIMARY KEY,pid TEXT,updated REAL,data TEXT);
        CREATE TABLE IF NOT EXISTS job_tasks(uid TEXT,slot TEXT,status TEXT,PRIMARY KEY(uid,slot));
        CREATE TABLE IF NOT EXISTS revisions(id INTEGER PRIMARY KEY,pid TEXT,created REAL,state TEXT);
        CREATE TABLE IF NOT EXISTS question_bank(uid TEXT PRIMARY KEY,data TEXT);
        CREATE TABLE IF NOT EXISTS question_usage(uid TEXT,pid TEXT,slot TEXT,used REAL);
        CREATE TABLE IF NOT EXISTS glossaries(name TEXT PRIMARY KEY,terms TEXT);
        CREATE TABLE IF NOT EXISTS reviews(pid TEXT,created REAL,data TEXT);
        """)
        for uid, raw in c.execute("SELECT uid,data FROM generation_jobs WHERE json_extract(data,'$.running')=1").fetchall():
            job = json.loads(raw)
            job.update(running=False,interrupted=True)
            c.execute('UPDATE generation_jobs SET data=? WHERE uid=?',(json.dumps(job),uid))

    def idle(id):
        if h.JOBS.get(id,{}).get('running'):
            raise ValueError('Wait for generation to finish.')

    @api.post('/api/p/{id}/duplicate')
    def duplicate(id:str):
        with h.lock(id):
            idle(id)
            s = h.load(id)
            if not s.get('processing',{}).get('done'):
                raise ValueError('Wait for document analysis.')
            target = uuid.uuid4().hex
            s.update(id=target,title=s['title']+' (copy)',events=[],created=time.strftime('%Y-%m-%d %H:%M'))
            s['paper']['workflow']='Draft'
            shutil.copytree(h.DATA/id,h.DATA/target)
            with h.db() as c:
                c.execute('INSERT INTO projects VALUES(?,?,?)',(target,s['title'],json.dumps(s)))
                c.execute('INSERT INTO chunks SELECT ?,source,content FROM chunks WHERE id=?',(target,id))
        return dict(id=target)

    @api.get('/api/p/{id}/generation/jobs')
    def jobs(id:str):
        with h.db() as c:
            return [json.loads(x) for x, in c.execute('SELECT data FROM generation_jobs WHERE pid=? ORDER BY updated DESC LIMIT 50',(id,))]

    @api.post('/api/p/{id}/sets/generate')
    def batch(id:str):
        return h.generate(id,dict(mode='batch'))

    @api.get('/api/p/{id}/sets/compare')
    def comparison(id:str):
        return compare(h.load(id))

    @api.get('/api/p/{id}/pattern/match')
    def match(id:str):
        s = h.load(id)
        pattern = studio_v2.blueprint(s)
        if not pattern['rows']:
            pattern['rows'] = s.get('template',{}).get('items',[])
        with h.db() as c:
            entries = [json.loads(x) for x, in c.execute('SELECT entry FROM templates')]
        hits = [dict(e,score=similarity(pattern,e['pattern'])) for e in entries]
        return sorted([e for e in hits if e['score']>=40],key=lambda e:-e['score'])[:5]

    @api.get('/api/p/{id}/agents')
    def agents(id:str):
        h.load(id)
        latest=h.JOBS.get(id)
        if not latest:
            with h.db() as c:
                raw=c.execute('SELECT data FROM generation_jobs WHERE pid=? ORDER BY updated DESC LIMIT 1',(id,)).fetchone()
                latest=json.loads(raw[0]) if raw else {}
        return dict(roles=supervisor.ROLES,defaults=supervisor.DEPTH,job=latest)

    @api.get('/api/p/{id}/textbook')
    def textbook(id:str):
        s=h.load(id)
        index=h.gen_context(s)['index']
        return supervisor.chapter_index(index.rows,s.get('analysis'))

    @api.post('/api/p/{id}/coverage/notes')
    def add_notes(id:str,file:UploadFile,module:str=Form(...),topic:str=Form(...)):
        with h.lock(id):
            idle(id)
            s=h.load(id)
            if topic not in s['analysis'].get(module,{}).get('topics',[]):
                raise ValueError('Choose a current syllabus topic.')
            name=re.split(r'[\\/]',file.filename or '')[-1]
            ext=h.Path(name).suffix.lower()
            if ext not in h.EXT or any(f['original']==name for f in s['files']):
                raise ValueError('Use a supported file with a new name.')
            target=h.DATA/id/('source'+str(uuid.uuid4().int)+ext)
            with target.open('xb') as out:
                shutil.copyfileobj(file.file,out)
            try:
                rows=[]
                chapter=''
                for page,text in enumerate(clean_pages(h.text_pages(target)),1):
                    match=re.search(r'(?im)^\s*((?:chapter|unit|module)\s+[\dIVX]+\b[^\n]{0,80})',text[:500])
                    if match:
                        chapter=' · '+match[1].strip()
                    tokens=text.split()
                    for i in range(0,len(tokens),185):
                        rows.append((id,f'{name} - page {page}'+chapter,' '.join(tokens[i:i+220])))
                if not rows:
                    raise ValueError('No readable content. Check OCR and retry.')
                s['files'].append(dict(name=target.name,original=name,role='source'))
                s['chunks']=s.get('chunks',0)+len(rows)
                s['paper'].setdefault('topic_preferences',{})[module+'|'+topic]=name
                with h.db() as c:
                    c.executemany('INSERT INTO chunks VALUES(?,?,?)',rows)
                    c.execute('UPDATE projects SET state=? WHERE id=?',(json.dumps(s),id))
            except Exception:
                target.unlink(missing_ok=True)
                raise
        return h.get_project(id)

    @api.get('/api/p/{id}/coverage')
    def coverage(id:str):
        s = h.load(id)
        index = h.gen_context(s)['index']
        topics = []
        for module, data in s['analysis'].items():
            for topic in data.get('topics',[]):
                hits = examplan.retrieve(index,topic,module)
                topics.append(dict(module=module,topic=topic,best=hits[0] if hits else None))
        sources = {}
        for label,_ in index.rows:
            match = re.match(r'(.+) - page (\d+)',label)
            if match:
                sources.setdefault(match[1],set()).add(int(match[2]))
        documents = []
        for f in s.get('files',[]):
            if f.get('role')!='source':
                continue
            name=f['original']
            pages=sources.get(name,set())
            total=None
            path=h.DATA/id/f['name']
            if path.suffix.lower()=='.pdf' and path.exists():
                with h.fitz.open(path) as doc:
                    total=len(doc)
            documents.append(dict(name=name,indexed=len(pages),total=total,
                missing=sorted(set(range(1,(total or 0)+1))-pages)))
        return dict(passages=len(index.rows),topics=topics,documents=documents)

    @api.get('/api/p/{id}/history/analysis')
    def previous(id:str):
        return examplan.history(h.load(id))

    @api.get('/api/p/{id}/evidence/{i}')
    def evidence(id:str,i:int):
        s=h.load(id)
        if not 0<=i<len(s['rows']):
            raise ValueError('Select a question first.')
        row=s['rows'][i]
        trace=row.get('gen') or {}
        try:
            spec=examplan.plan(s,row)
            error=''
        except ValueError as e:
            spec=None
            error=str(e)
        return dict(plan=spec,error=error,trace=trace,
                    stale=bool(trace.get('fingerprint')) and
                    (trace['fingerprint']!=examplan.fingerprint(row) or not spec or
                     any(trace.get('plan',{}).get(k)!=v for k,v in spec.items())),
                    syllabus=s.get('mods',{}).get(row.get('module'),''),
                    links=row.get('po',[]),refs=row.get('refs',[]),steps=row.get('steps',[]))

    @api.get('/api/p/{id}/audit/final')
    def audit(id:str):
        s = h.load(id)
        return dict(errors=list(dict.fromkeys(h.export_problems(s,'paper')+h.export_problems(s,'key'))),
                    **studio_v2.report(s))

    @api.get('/api/p/{id}/revisions')
    def history(id:str):
        with h.db() as c:
            return [dict(id=k,created=t) for k,t in c.execute('SELECT id,created FROM revisions WHERE pid=? ORDER BY id DESC',(id,))]

    @api.post('/api/p/{id}/revisions')
    def revision(id:str,body:dict=Body(...)):
        with h.lock(id), h.db() as c:
            idle(id)
            s = h.load(id)
            c.execute('INSERT INTO revisions(pid,created,state) VALUES(?,?,?)',(id,time.time(),json.dumps(s)))
            if body.get('restore'):
                row = c.execute('SELECT state FROM revisions WHERE pid=? AND id=?',(id,body['restore'])).fetchone()
                if not row:
                    raise ValueError('Revision unavailable.')
                c.execute('UPDATE projects SET state=?,title=? WHERE id=?',(row[0],json.loads(row[0])['title'],id))
        return history(id)

    @api.get('/api/question-bank')
    def bank(q:str='',archived:bool=False):
        with h.db() as c:
            rows = c.execute('SELECT data,(SELECT count(*) FROM question_usage u WHERE u.uid=b.uid) FROM question_bank b ORDER BY rowid DESC')
            return [dict(json.loads(raw),uses=count) for raw,count in rows if q.casefold() in raw.casefold()
                    and bool(json.loads(raw).get('archived'))==archived]

    @api.post('/api/question-bank/import')
    def preview(file:UploadFile):
        if file.filename.lower().endswith('.csv'):
            return list(csv.DictReader(io.TextIOWrapper(file.file,encoding='utf-8-sig')))
        if file.filename.lower().endswith('.docx'):
            return [dict(question=p.text.strip()) for p in Document(file.file).paragraphs if p.text.strip()]
        raise ValueError('Use CSV with a question column or DOCX with one question per paragraph.')

    @api.post('/api/question-bank')
    def save(body:dict=Body(...)):
        with h.db() as c:
            for entry in body['entries']:
                if not entry.get('question','').strip():
                    raise ValueError('Missing question.')
                uid = entry.get('uid') or uuid.uuid4().hex
                entry['uid'] = uid
                c.execute('REPLACE INTO question_bank VALUES(?,?)',(uid,json.dumps(entry,ensure_ascii=False)))
        return dict(saved=len(body['entries']))

    @api.post('/api/p/{id}/reuse')
    def reuse(id:str,body:dict=Body(...)):
        with h.lock(id):
            idle(id)
            with h.db() as c:
                raw = c.execute('SELECT data FROM question_bank WHERE uid=?',(body['uid'],)).fetchone()
                if not raw:
                    raise ValueError('Question unavailable.')
                entry = json.loads(raw[0])
                s = h.load(id)
                r = s['rows'][body['index']]
                if entry.get('archived') or r.get('locked') or r.get('status')=='validated':
                    raise ValueError('Archived or protected question.')
                if entry.get('marks') and int(entry['marks'])!=r['marks']:
                    raise ValueError('Choose a slot with matching marks.')
                r.update(question=entry['question'],rich='',steps=entry.get('steps',[]),refs=entry.get('refs',[]),
                         translations=entry.get('translations',{}),status='review',edited=True,formula='',image='',
                         rev=r.get('rev',0)+1,error='',issues=[])
                r.pop('pending_task',None)
                r.pop('answerDiagram',None)
                r.pop('gen',None)
                c.execute('UPDATE projects SET state=? WHERE id=?',(json.dumps(s),id))
                c.execute('INSERT INTO question_usage VALUES(?,?,?,?)',(entry['uid'],id,r['id'],time.time()))
        return h.get_project(id)

    @api.post('/api/p/{id}/translations/review')
    def review(id:str,body:dict=Body(...)):
        s = h.load(id)
        with h.db() as c:
            if body.get('name'):
                c.execute('REPLACE INTO glossaries VALUES(?,?)',(body['name'],body['terms']))
            issues = h.export_problems(s,'paper')
            c.execute('INSERT INTO reviews VALUES(?,?,?)',(id,time.time(),json.dumps(issues)))
            return dict(issues=issues,glossaries=dict(c.execute('SELECT name,terms FROM glossaries')))

    @api.post('/api/p/{id}/export/bundle')
    def bundle(id:str,body:dict=Body(...)):
        idle(id)
        s = h.load(id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr('analysis.json',json.dumps(compare(s),indent=2,ensure_ascii=False))
            if body.get('facultyEvidence'):
                z.writestr('previous-papers.json',json.dumps(examplan.history(s),indent=2,ensure_ascii=False))
            for name in dict.fromkeys(body['sets']):
                if name not in sets(s) or name not in 'ABC':
                    raise ValueError('Unknown set.')
                focus(s,name)
                if body.get('facultyEvidence'):
                    z.writestr(f'{name}/evidence.json',json.dumps([
                        dict(label=r['label'],trace=r.get('gen'),sources=r.get('refs',[]),
                             stale=bool((r.get('gen') or {}).get('fingerprint')) and
                             r['gen']['fingerprint']!=examplan.fingerprint(r)) for r in s['rows']
                    ],indent=2,ensure_ascii=False))
                for lang in dict.fromkeys(body['languages']):
                    if lang not in ('en','gu','hi','gu-en','hi-en'):
                        raise ValueError('Unknown language.')
                    s['paper']['language'] = lang
                    for view in dict.fromkeys(body['views']):
                        if view not in ('paper','key','scheme','mapping','refs'):
                            raise ValueError('Unknown view.')
                        issues = h.export_problems(s,view)
                        path = f'{name}/{lang}/{view}'
                        if issues and not body.get('draft'):
                            raise ValueError(path+' — '+' | '.join(issues[:4]))
                        if body.get('draft'):
                            z.writestr(path+'-DRAFT.txt','DRAFT\n'+'\n'.join(issues))
                            path += '-DRAFT'
                        if body.get('word',True):
                            z.writestr(path+'.docx',wordexport.build(dict(s,draft_export=body.get('draft')),view))
                        if body.get('pdf'):
                            html = body['pages'][f'{name}/{lang}/{view}']
                            response = h.render_pdf(s,dict(html=html,view=view,draft=body.get('draft')))
                            z.writestr(path+'.pdf',response.body)
        return Response(buf.getvalue(),media_type='application/zip')
