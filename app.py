"""Question Hive exam studio - local FastAPI backend."""
import base64, hashlib, io, json, logging, os, re, shutil, sqlite3, subprocess, sys, tempfile, threading, time, traceback, uuid, webbrowser
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

import fitz
from fastapi import FastAPI, Request, UploadFile, Form, Body
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

import llm, docengine, coengine, generator, languages
from academic import modules as split_modules
from layouts import paragraphs, wordslots
from repair import syllabus as clean_syllabus, ocr as legacy_ocr

DATA = Path(os.environ.get('QH_DATA_DIR', ROOT / 'data')); DATA.mkdir(exist_ok=True)
LOGS = ROOT / 'logs'; LOGS.mkdir(exist_ok=True)
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                    handlers=[logging.FileHandler(LOGS / 'app.log', encoding='utf8'), logging.StreamHandler()])
log = logging.getLogger('qh')
fitz.TOOLS.mupdf_display_errors(False)

app = FastAPI(title='Question Hive')
ALLOWED = {'127.0.0.1:8765', 'localhost:8765', '0.0.0.0:8765'}


@contextmanager
def db():
    connection = sqlite3.connect(DATA / 'studio.db', timeout=30)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


with db() as c:
    c.execute('create table if not exists projects(id text primary key,title text,state text)')
    c.execute('create table if not exists chunks(id text,source text,content text)')
    c.execute('create index if not exists project on chunks(id)')

LOCKS = {}
JOBS = {}
import studio_v3 as v3
import examplan
import supervisor
generation_gate = threading.RLock()


def lock(id):
    return LOCKS.setdefault(id, threading.RLock())


def load(id):
    if not re.fullmatch(r'[0-9a-f]{32}', id):
        raise ValueError('Invalid project id')
    with db() as c:
        r = c.execute('select state from projects where id=?', (id,)).fetchone()
    if not r:
        raise LookupError('Project not found')
    return json.loads(r[0])


def store(s):
    with db() as c:
        c.execute('insert or replace into projects values(?,?,?)', (s['id'], s.get('title', ''), json.dumps(s)))
    return s


@contextmanager
def edit(id):
    with lock(id):
        s = load(id)
        yield s
        store(s)


@app.middleware('http')
async def guard(r: Request, call_next):
    host = r.headers.get('host', '')
    origin = r.headers.get('origin')
    hostname = host.split(':', 1)[0].lower()
    tunnel_host = hostname.endswith('.trycloudflare.com')
    allowed_origin = not origin or origin in {'http://' + host, 'https://' + host}
    if (host not in ALLOWED and not tunnel_host) or not allowed_origin:
        return Response('Forbidden host', status_code=403)
    try:
        return await call_next(r)
    except LookupError as e:
        return JSONResponse({'detail': str(e)}, 404)
    except (ValueError, llm.OllamaError, RuntimeError) as e:
        log.warning('%s %s: %s', r.method, r.url.path, e)
        return JSONResponse({'detail': str(e)[:800]}, 400)
    except Exception as e:
        log.error('%s %s failed\n%s', r.method, r.url.path, traceback.format_exc())
        return JSONResponse({'detail': 'Server error: ' + str(e)[:500]}, 500)


@app.get('/')
def home():
    return FileResponse(ROOT / 'index.html', headers={'Cache-Control': 'no-store'})


app.mount('/assets', StaticFiles(directory=ROOT / 'public'), name='assets')


# ------------------------------------------------------------------ status
@app.get('/api/health')
def health():
    s = llm.status()
    exe = docengine.tesseract_exe()
    s['tesseract'] = dict(found=bool(exe), path=exe or '')
    s['ollama_models_dir'] = os.environ.get('OLLAMA_MODELS', '')
    return s


@app.post('/api/health/test')
def health_test(body: dict = Body(default={})):
    return llm.test_inference(body.get('model'))


@app.post('/api/model')
def set_model(body: dict = Body(...)):
    name = body.get('name', '')
    if name not in llm.models():
        raise ValueError(f'Model {name} is not installed in Ollama. Installed: ' + ', '.join(llm.models()))
    llm.STATE['selected'] = name
    threading.Thread(target=llm.test_inference, args=(name,), daemon=True).start()
    return dict(selected=name)


# ---------------------------------------------------------------- projects
@app.get('/api/projects')
def projects():
    out = []
    with db() as c:
        for (row,) in c.execute('select state from projects order by rowid desc'):
            s = json.loads(row)
            rows = s.get('rows', [])
            out.append(dict(id=s['id'], title=s.get('title', ''), subject=s.get('paper', {}).get('subject', ''), code=s.get('paper', {}).get('code', ''),
                            rows=len(rows), done=sum(1 for r in rows if r.get('question')), failed=sum(1 for r in rows if r.get('status') == 'failed'),
                            stage=s.get('paper',{}).get('workflow') or s.get('processing', {}).get('stage', ''), confirmed=s.get('template', {}).get('confirmed', False),
                            chunks=s.get('chunks', 0), files=s.get('files', []), events=s.get('events', [])[-20:], version=s.get('version', 1)))
    return out


EXT = {'.txt', '.docx', '.pdf', '.png', '.jpg', '.jpeg'}


def text_pages(path):
    """Text of each page/block. Native text first, Tesseract for image-only pages."""
    path = Path(path)
    if path.suffix == '.txt':
        yield path.read_text('utf-8-sig', errors='replace'); return
    if path.suffix == '.docx':
        from docx import Document
        yield '\n'.join(p.text for p in paragraphs(Document(path))); return
    doc = fitz.open(path)
    for p in doc:
        t = p.get_text()
        if len(t.strip()) < 30 and (p.get_images() or path.suffix != '.pdf'):
            try:
                t = legacy_ocr(p)
            except Exception as e:
                log.warning('OCR failed on %s page %d: %s', path.name, p.number + 1, e)
        yield t


def set_processing(id, stage, message, done=False, error=''):
    with edit(id) as s:
        s['processing'] = dict(stage=stage, message=message, done=done, error=error, at=time.strftime('%H:%M:%S'))


@app.post('/api/projects')
def create(title: str = Form(...), syllabus: UploadFile = ..., sources: list[UploadFile] = ..., template: UploadFile | None = None,
           outcomes: UploadFile | None = None, history: list[UploadFile] | None = None):
    if not title.strip():
        raise ValueError('Enter a paper title.')
    id = uuid.uuid4().hex
    folder = DATA / id; folder.mkdir()
    files = []

    def put(f, name):
        ext = Path(f.filename or '').suffix.lower()
        if ext not in EXT:
            raise ValueError(f'Unsupported file {f.filename}. Use PDF, DOCX, TXT, PNG or JPG.')
        p = folder / (name + ext)
        with p.open('wb') as out:
            shutil.copyfileobj(f.file, out)
        files.append(dict(name=p.name, original=f.filename, role=re.sub(r'\d+$', '', name)))
        return p
    try:
        put(syllabus, 'syllabus')
        for i, f in enumerate(sources):
            put(f, 'source%d' % i)
        if template and template.filename:
            put(template, 'template')
        if outcomes and outcomes.filename:
            put(outcomes, 'outcomes')
        for i, f in enumerate(history or []):
            if f.filename:
                put(f, 'past%d' % i)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    s = dict(id=id, version=2, title=title.strip(), files=files, created=time.strftime('%Y-%m-%d %H:%M'), rows=[], chunks=0,
             paper=dict(university='', heading=title.strip(), subject='', code='', semester='', date='', duration='', max_marks=None, instructions='', scheme=''),
             layout=dict(logo='', usn_boxes=10, show_usn=True, font_family='Times New Roman', font_size=12, align='center', margin_mm=15,
                         footer='', page_numbering='Page {n} of {total}', columns=dict(m='M', l='L', c='C')),
             pattern={}, attempts={}, template=dict(status='pending'), catalog={}, approved=False, events=[],
             processing=dict(stage='queued', message='Waiting to analyse documents', done=False))
    store(s)
    threading.Thread(target=process_project, args=(id,), daemon=True).start()
    return s


def process_project(id):
    try:
        s = load(id); folder = DATA / id
        names = {f['name'] for f in s['files']}
        set_processing(id, 'syllabus', 'Reading syllabus and modules')
        syl_path = next(folder.glob('syllabus.*'))
        syl_text = clean_syllabus(text_pages(syl_path))
        mods = split_modules(syl_text)
        with edit(id) as s:
            s['syllabus_text'] = syl_text[:60000]
            s['mods'] = mods
            s['rawMods'] = dict(mods)
            s['analysis'] = generator.analyze_modules(mods)
            s['preamble'] = syl_text.split(next(iter(mods.values())).strip()[:40])[0][:3500] if mods else ''
        set_processing(id, 'indexing', 'Indexing textbooks and notes')
        n = 0
        with db() as c:
            c.execute('delete from chunks where id=?', (id,))
            for f in sorted(folder.glob('source*')):
                chapter = ''
                orig = next((x['original'] for x in s['files'] if x['name'] == f.name), f.name)
                for j, t in enumerate(v3.clean_pages(text_pages(f))):
                    heading = re.search(r'(?im)^\s*((?:chapter|unit|module)\s+[\dIVX]+\b[^\n]{0,80})', t[:500])
                    if heading:
                        chapter = heading[1].strip()
                    sub = re.search(r'(?im)^\s*((?:\d+(?:\.\d+)+\s+|definition\b|example\b|exercises\b)[^\n]{0,65})',t)
                    if sub:
                        t = sub[1]+' — '+t
                    words = t.split()
                    for k in range(0, len(words), 185):
                        c.execute('insert into chunks values(?,?,?)', (id, f'{orig} - page {j + 1}' + (' · ' + chapter if chapter else ''), ' '.join(words[k:k + 220])))
                        n += 1
        with edit(id) as s:
            s['chunks'] = n
        set_processing(id, 'outcomes', 'Extracting course outcomes and CO-PO-PSO matrices')
        out_path = next(folder.glob('outcomes.*'), None)
        out_text = '\n'.join(text_pages(out_path)) if out_path else ''
        cat = coengine.outcome_catalog(syl_text, out_text, out_path)
        with edit(id) as s:
            s['outcome_text'] = out_text[:20000]
            s['catalog'] = cat
        tpl = next(folder.glob('template.*'), None)
        if tpl:
            run_template(id, tpl)
        else:
            with edit(id) as s:
                s['template'] = dict(status='none', confirmed=False, log=['No template uploaded. Define the paper structure manually.'], pages=[], items=[], warnings=[])
        past_examples(id)
        set_processing(id, 'ready', 'Documents analysed', done=True)
    except Exception as e:
        log.error('Processing %s failed\n%s', id, traceback.format_exc())
        set_processing(id, 'failed', 'Document analysis failed', done=True, error=str(e)[:500])


def llm_extract(prompt):
    data, _ = llm.generate_json(prompt, num_predict=300, temperature=0)
    return data


def run_template(id, tpl, pages=None, retry_ocr=False):
    set_processing(id, 'template', 'Analysing question paper template (OCR at 300 DPI for scanned pages)')
    cache = DATA / id / 'ocr_cache.json'
    if retry_ocr and cache.exists():
        cache.unlink()
    use_llm = None
    try:
        if llm.status()['connected']:
            use_llm = llm_extract
    except Exception:
        pass
    if tpl.suffix.lower() == '.docx':
        ph = wordslots(tpl.read_bytes())
        if ph:
            res = docengine.analyze(tpl)
            res['items'] = [dict(q=re.sub(r'\D', '', r['label'][:4]) or str(i + 1), part='', label=r['label'], module=r['module'], marks=r['marks'], bl=r['bl'], co='',
                                 text=r['original'], page=0, bbox=[0, 0, 0, 0], cells={}, confidence=99, method='placeholder', para=r['para']) for i, r in enumerate(ph)]
            res['structure'] = docengine.structure(res['items'], [], res['header'])
            res['status'] = 'detected'
            res['log'].append(f'{len(ph)} Word placeholders found')
        else:
            res = docengine.analyze(tpl)
    else:
        res = docengine.analyze(tpl, cache_path=cache, llm=use_llm, pages_override=pages)
    res['confirmed'] = False
    res['analysed_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    with edit(id) as s:
        prev = s.get('template', {})
        s['template'] = res
        h = res.get('header', {})
        p = s['paper']
        if not s.get('rows'):
            for k_src, k_dst in [('university', 'university'), ('exam_heading', 'heading'), ('subject', 'subject'), ('code', 'code'), ('semester', 'semester'),
                                 ('date', 'date'), ('duration', 'duration'), ('max_marks', 'max_marks'), ('scheme', 'scheme')]:
                if h.get(k_src) and not p.get(k_dst + '_edited'):
                    p[k_dst] = h[k_src]
            if h.get('instructions'):
                p['instructions'] = '\n'.join(h['instructions'])
            if h.get('usn_boxes'):
                s['layout']['usn_boxes'] = h['usn_boxes']
            s['layout']['show_usn'] = bool(h.get('usn', True))
            if h.get('page_numbering'):
                s['layout']['page_numbering'] = re.sub(r'\d+\s*(of|/)\s*\d+', '{n} \\1 {total}', h['page_numbering'])
            s['pattern'] = pattern_from(res, p)
    log.info('Template %s: %s, %d items', id, res['status'], len(res.get('items', [])))


def pattern_from(res, paper):
    st = res.get('structure', {}) or {}
    rule = st.get('rule', {}) or {}
    qt = st.get('question_totals', {}) or {}
    kind = rule.get('kind') or ''
    grouped = any(it.get('choice_kind') for it in res.get('items', []))
    if kind == 'per_module' and not st.get('modules'):
        kind = 'any_n'
    return dict(max_marks=paper.get('max_marks') or st.get('printed_total'), duration=paper.get('duration', ''), modules=len(st.get('modules', [])),
                questions=st.get('questions', 0), parts=st.get('parts', 0), rule=kind or 'custom', attempt_n=rule.get('attempt'), per_module_n=rule.get('per_module') or 1,
                compulsory=[], question_marks={} if grouped else {k: v for k, v in qt.items() if v}, difficulty=dict(Easy=30, Medium=50, Hard=20),
                bloom=dict(L1=10, L2=50, L3=30, L4=10, L5=0, L6=0), detected=True)


def past_examples(id):
    s = load(id); folder = DATA / id
    tpl = next(folder.glob('template.*'), None)
    tdig = hashlib.sha1(tpl.read_bytes()).hexdigest() if tpl else ''
    records = []
    for f in sorted(folder.glob('past*')):
        if f.suffix.lower() not in ('.pdf','.docx','.txt','.jpg','.jpeg','.png'):
            continue
        items = []
        year = ''
        try:
            if tpl and hashlib.sha1(f.read_bytes()).hexdigest() == tdig:
                items = s.get('template',{}).get('items',[])
                date=s.get('template',{}).get('header',{}).get('date','')
            elif f.suffix.lower() in ('.pdf','.docx'):
                parsed = docengine.analyze(f, cache_path=folder/(f.stem+'_ocr.json'))
                date=parsed.get('header',{}).get('date','')
                items=parsed.get('items',[])
            else:
                date=''
            found=re.search(r'\b(?:19|20)\d{2}\b',str(date))
            year=found[0] if found else ''
        except Exception as e:
            log.warning('Past paper %s: %s',f.name,e)
        try:
            if not items:
                items = [dict(text=l,page=i) for i,t in enumerate(text_pages(f)) for l in t.splitlines() if len(l)>25]
            for item in items:
                if item.get('text'):
                    name=next((x['original'] for x in s['files'] if x['name']==f.name),f.name)
                    records.append(dict(source=name,year=year,text=item['text'],page=item.get('page'),marks=item.get('marks'),
                                        kind=item.get('qtype'),level=item.get('bl'),group=item.get('group'),
                                        choice=item.get('choice_kind'),alternative=bool(item.get('after_or'))))
        except Exception as e:
            log.warning('Past paper text %s: %s',f.name,e)
    with edit(id) as s:
        s['past_records']=records
        s['past_lines']=list(dict.fromkeys(x['text'] for x in records))


@app.get('/api/p/{id}')
def get_project(id: str):
    s = load(id)
    s.pop('syllabus_text', None)
    s['job'] = JOBS.get(id)
    if not (s['job'] or {}).get('running'):
        for rows in v3.sets(s).values():
            for r in rows:
                if r.get('pending_task') and r.get('status') in ('queued','retrieving','generating','reviewing','answering'):
                    r['status']='review' if r.get('question') else 'pending'
    return s


EDITABLE = {'title', 'paper', 'layout', 'pattern', 'attempts', 'mods', 'approved', 'groups_note'}


@app.put('/api/p/{id}')
def update(id: str, body: dict = Body(...)):
    with edit(id) as s:
        if body.get('active_set','A') != s.get('active_set','A'):
            raise ValueError('The active set changed. Reopen this paper before editing.')
        if 'paper' in body:
            languages.target(body['paper'])
        for k in EDITABLE & body.keys():
            s[k] = body[k]
        if 'mods' in body:
            s['analysis'] = generator.analyze_modules(s['mods'])
        if 'statements' in body:
            s['catalog']['statements'] = body['statements']
        if 'matrix' in body:
            m = next((t for t in s['catalog'].get('tables', []) if t['type'] == 'mapping' and not t['duplicate']), None)
            if m is None:
                m = dict(type='mapping', title='Faculty entered CO-PO-PSO mapping', meta=[], columns=body['matrix']['columns'], rows=[], duplicate=False, page=None, section='')
                s['catalog'].setdefault('tables', []).insert(0, m)
            m['columns'] = body['matrix']['columns']
            m['po'] = [c for c in m['columns'] if c.startswith('PO')]
            m['pso'] = [c for c in m['columns'] if c.startswith('PSO')]
            m['rows'] = body['matrix']['rows']
            m['edited'] = True
        if 'rows' in body:
            busy = {i for i in (JOBS.get(id) or {}).get('pending', [])} if (JOBS.get(id) or {}).get('running') else set()
            srv = s.get('rows', [])
            if len(body['rows']) != len(srv) and busy:
                raise ValueError('Generation is running. Wait or cancel it before adding or removing questions.')
            new = []
            for i, r in enumerate(body['rows']):
                old = srv[i] if i < len(srv) else None
                if old and (i in busy or old.get('rev', 0) > r.get('rev', 0)):
                    new.append(old)       # server holds a newer generated version
                else:
                    new.append(r)
            s['rows'] = new
        if ('pattern' in body or 'rows' in body) and s.get('rows') and (s.get('pattern', {}).get('rule') or 'custom') != 'custom':
            keep = dict(s.get('attempts', {}))
            regroup(s)
            if 'attempts' in body:
                s['attempts'].update({k: v for k, v in keep.items() if k in s['attempts'] and not k.startswith(('Module ', 'All questions'))})
        for r in s.get('rows', []):
            codes = [c.strip() for c in (r.get('co') or '').split(',') if c.strip()]
            r['po'] = coengine.links_for(s.get('catalog', {}), codes, s.get('approved'))
        for other in s.get('other_sets',{}).values():
            if len(other)!=len(s['rows']):
                raise ValueError('Set sizes differ. Keep the shared structure unchanged.')
            for src,dest in zip(s['rows'],other):
                for key in ('marks','topic','module','bl','difficulty','difficulty_manual','qtype','scenario','mcq_style','group','option','co','po'):
                    if key in src and src[key]!=dest.get(key):
                        dest[key]=src[key]
                        if dest.get('question'):
                            dest.update(status='review',issues=['Shared pattern changed. Verify this draft and its answer.'])
        s['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
    return dict(ok=True, rows=s.get('rows', []), attempts=s.get('attempts', {}), analysis=s.get('analysis'), catalog=s.get('catalog'))


@app.delete('/api/p/{id}')
def delete_project(id: str):
    load(id)
    if JOBS.get(id,{}).get('running'):
        raise ValueError('Stop generation before deleting a paper.')
    with db() as c:
        c.execute('DELETE FROM job_tasks WHERE uid IN (SELECT uid FROM generation_jobs WHERE pid=?)',(id,))
        for table in ('generation_jobs','revisions','reviews','question_usage'):
            c.execute(f'DELETE FROM {table} WHERE pid=?',(id,))
        c.execute('delete from projects where id=?', (id,)); c.execute('delete from chunks where id=?', (id,))
    shutil.rmtree(DATA / id, ignore_errors=True)
    return dict(ok=True)


@app.get('/api/p/{id}/file/{name}')
def file(id: str, name: str):
    load(id)
    if not re.fullmatch(r'(?:source|template|syllabus|outcomes|past)\d*\.\w{3,4}', name):
        raise ValueError('Invalid file name')
    return FileResponse(DATA / id / name, filename=name)


def doc_path(id, name):
    load(id)
    if not re.fullmatch(r'(?:source|template|syllabus|outcomes|past)\d*\.\w{3,4}', name):
        raise ValueError('Invalid file name')
    p = DATA / id / name
    if not p.exists():
        raise LookupError('File not found')
    return p


def to_pdf(p):
    """Word/image to PDF for page rendering."""
    if p.suffix.lower() == '.pdf':
        return fitz.open(p)
    if p.suffix.lower() in ('.png', '.jpg', '.jpeg'):
        return fitz.open('pdf', fitz.open(p).convert_to_pdf())
    exe = shutil.which('soffice') or r'C:\Program Files\LibreOffice\program\soffice.exe'
    if Path(exe).exists():
        out = DATA / p.parent.name / (p.stem + '_render.pdf')
        if not out.exists():
            with tempfile.TemporaryDirectory(dir=ROOT / 'temp') as tmp:
                subprocess.run([exe, '--headless', '--convert-to', 'pdf', '--outdir', tmp, str(p)], check=True, timeout=90)
                shutil.copy(Path(tmp) / (p.stem + '.pdf'), out)
        return fitz.open(out)
    return None


@app.get('/api/p/{id}/pages/{name}')
def page_count(id: str, name: str):
    d = to_pdf(doc_path(id, name))
    if d is None:
        return dict(count=0, note='Install LibreOffice to render Word pages. Structure detection still reads the DOCX tables.')
    return dict(count=len(d), sizes=[[round(p.rect.width, 1), round(p.rect.height, 1)] for p in d])


@app.get('/api/p/{id}/page/{name}/{n}')
def page_image(id: str, name: str, n: int, dpi: int = 110, boxes: bool = False):
    d = to_pdf(doc_path(id, name))
    if d is None:
        raise ValueError('Cannot render this Word file without LibreOffice. Upload a PDF version to preview pages.')
    p = d[max(0, min(n, len(d) - 1))]
    if boxes and name.startswith('template'):
        t = load(id).get('template', {})
        for it in t.get('items', []):
            if it.get('page') == p.number:
                p.draw_rect(fitz.Rect(it.get('row_bbox') or it['bbox']), color=(0.15, 0.39, 0.92), width=1.1)
                for k, b in it.get('cells', {}).items():
                    if k in ('marks', 'bl', 'co'):
                        p.draw_rect(fitz.Rect(b), color=(0.05, 0.6, 0.35), width=0.8)
        for m in t.get('markers', []):
            if m.get('page') == p.number:
                p.draw_rect(fitz.Rect(m['bbox']), color=(0.85, 0.45, 0.05), width=1.1)
    return Response(p.get_pixmap(dpi=max(40, min(dpi, 200))).tobytes('png'), media_type='image/png', headers={'Cache-Control': 'no-store'})


# ----------------------------------------------------------------- template
@app.post('/api/p/{id}/template/analyze')
def template_analyze(id: str, body: dict = Body(default={})):
    tpl = next((DATA / id).glob('template.*'), None)
    load(id)
    if not tpl:
        raise ValueError('No template uploaded for this paper. Define the structure manually under Pattern.')
    pages = body.get('pages')
    if pages is not None:
        pages = sorted({int(x) for x in pages})
    def run():
        try:
            run_template(id, tpl, pages=pages, retry_ocr=bool(body.get('retry_ocr')))
            set_processing(id, 'ready', 'Template re-analysed', done=True)
        except Exception as e:
            log.error(traceback.format_exc())
            set_processing(id, 'failed', 'Template analysis failed', done=True, error=str(e)[:400])
    threading.Thread(target=run, daemon=True).start()
    return dict(started=True)


@app.post('/api/p/{id}/template/region')
def template_region(id: str, body: dict = Body(...)):
    tpl = next((DATA / id).glob('template.*'), None)
    if not tpl:
        raise ValueError('No template file')
    d = to_pdf(tpl)
    tmp = ROOT / 'temp' / (id + '_region.pdf')
    d.save(tmp)
    try:
        text = docengine.region_text(tmp, int(body['page']), [float(x) for x in body['bbox']])
    finally:
        tmp.unlink(missing_ok=True)
    return dict(text=text)


@app.post('/api/p/{id}/template/logo')
def template_logo(id: str, body: dict = Body(...)):
    tpl = next((DATA / id).glob('template.*'), None)
    d = to_pdf(tpl)
    page = d[int(body['page'])]
    rect = fitz.Rect(body['bbox']) & page.rect
    if rect.is_empty:
        raise ValueError('Select a region inside the page.')
    pix = page.get_pixmap(dpi=200, clip=rect)
    png = pix.tobytes('png')
    url = 'data:image/png;base64,' + base64.b64encode(png).decode()
    if body.get('kind') == 'panel':
        panel = dict(src=url, width=pix.width, height=pix.height)
        with edit(id) as s:
            s['layout'].update(custom_panel=panel, paper_style='exam', use_panel=True)
        return dict(panel=panel)
    with edit(id) as s:
        s['layout']['logo'] = url
    return dict(logo=url)


def group_of(rule, r, compulsory):
    q = 'Q' + str(r['q'])
    if str(r['q']) in [str(c).lstrip('Qq') for c in compulsory]:
        return 'Compulsory ' + q, q
    if rule == 'per_module' and r.get('module'):
        return 'Module ' + r['module'], q
    if rule == 'any_n':
        return 'All questions', q
    if rule == 'section' and r.get('section'):
        return 'Section ' + r['section'], q
    return q, q


def regroup(s):
    p = s.get('pattern', {})
    rule = p.get('rule') or 'custom'
    comp = p.get('compulsory', [])
    att = {}
    for r in s['rows']:
        if rule == 'custom' and r.get('group'):
            continue
        r['group'], r['option'] = group_of(rule, r, comp)
    for r in s['rows']:
        g = r['group']
        if g in att:
            continue
        if g.startswith('Module '):
            att[g] = int(p.get('per_module_n') or 1)
        elif g == 'All questions':
            att[g] = int(p.get('attempt_n') or len({x['option'] for x in s['rows']}))
        else:
            att[g] = s.get('attempts', {}).get(g, 1)
    s['attempts'] = att


def apply_choices(s, items):
    """Rebuild groups from the edited part numbers and OR checkboxes."""
    s['pattern']['rule'] = 'custom'
    s['pattern']['question_marks'] = {}
    s['attempts'] = {}
    branches = {}
    for row, it in zip(s['rows'], items):
        kind = it.get('choice_kind')
        if not kind:
            continue
        q = 'Q' + row['q']
        group = q + '.' + row['part'] if kind == 'part' else q
        if kind == 'any' and '.' in row['part']:
            group = q + '.' + row['part'].split('.')[0]
        if it.get('qtype'):
            row['qtype'] = it['qtype']
        if it.get('prompt_title'):
            row['prompt_title'] = it['prompt_title']
        if group not in branches or row['after_or'] or kind == 'any':
            branches[group] = branches.get(group, 0) + 1
        branch = branches[group]
        row.update(choice_kind=kind, group=group, option=f'{group}.{branch}')
        if kind in ('set', 'part') and branch > 1:
            row['label'] += f' (alternative {branch})'
        s['attempts'][group] = int(it.get('attempt') or 1)


@app.post('/api/p/{id}/template/confirm')
def template_confirm(id: str, body: dict = Body(...)):
    items = body.get('items') or []
    if not items:
        raise ValueError('No question rows to confirm. Correct detected cells or add rows manually.')
    with edit(id) as s:
        if any(r.get('question') for r in s.get('rows', [])) and not body.get('replace'):
            raise ValueError('This paper already has drafted questions. Confirm with "replace" to rebuild the structure.')
        rows = []
        for i, it in enumerate(items):
            q = str(it.get('q') or '').strip().lstrip('Qq. ')
            if not q:
                raise ValueError(f'Row {i + 1} has no question number.')
            try:
                marks = int(it.get('marks'))
            except (TypeError, ValueError):
                raise ValueError(f'Q{q} {it.get("part", "")}: enter marks as a whole number.')
            if marks < 1:
                raise ValueError(f'Q{q} {it.get("part", "")}: marks must be positive.')
            part = str(it.get('part') or '').strip().strip('.()').lower()
            co = coengine_code(it.get('co', ''))
            rows.append(dict(id=uuid.uuid4().hex[:10], q=q, part=part, label='Q' + q + (' ' + part if part else ''), module=str(it.get('module') or ''),
                             marks=marks, bl=str(it.get('bl') or ''), co=co, co_printed=bool(co), po=[], difficulty='', qtype='Theory', topic='', manual_topic=False,
                             original=it.get('text', ''), question='', rich='', formula='', image='', steps=[], refs=[], status='pending', issues=[], error='',
                             figure=bool(it.get('figure')), after_or=bool(it.get('after_or')), page=it.get('page'), bbox=it.get('bbox'), rev=0, section=it.get('section', '')))
        mods = sorted({r['module'] for r in rows if r['module']}, key=lambda x: (len(x), x))
        missing = [m for m in mods if m not in s.get('mods', {})]
        if missing:
            raise ValueError('Rows use module(s) %s that are not in the syllabus. Correct the module column or add the module under Syllabus.' % ', '.join(missing))
        if s.get('other_sets'):
            raise ValueError('Create a separate project to replace the shared structure of multiple sets.')
        for row,it in zip(rows,items):
            row['qtype']=it.get('qtype') or 'Theory'
        s['rows'] = rows
        if any(it.get('choice_kind') for it in items):
            apply_choices(s, items)
        generator.allocate_topics(s['rows'], s['analysis'])
        assign_difficulty(s)
        t = s['template']
        t['confirmed'] = True
        t['confirmed_items'] = items
        t['confirmed_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        regroup(s)
        s['events'].append([time.strftime('%Y-%m-%d %H:%M:%S'), 'Template confirmed', f'{len(rows)} parts'])
    return load(id)


def coengine_code(x):
    x = str(x or '').upper().replace(' ', '')
    nums = re.findall(r'\d+', x)
    return ', '.join('CO' + n for n in nums) if 'CO' in x or nums else ''


def assign_difficulty(s):
    """Distribute difficulty across rows following the pattern percentages, spread by module."""
    p = s.get('pattern', {}).get('difficulty') or dict(Easy=30, Medium=50, Hard=20)
    rows = [r for r in s['rows'] if not r.get('difficulty_manual')]
    n = len(rows)
    if not n:
        return
    total = sum(p.values()) or 1
    seq = []
    for k in ('Easy', 'Medium', 'Hard'):
        seq += [k] * round(n * p.get(k, 0) / total)
    seq = (seq + ['Medium'] * n)[:n]
    # Bloom level guides difficulty: lower levels get easier labels first
    order = sorted(range(n), key=lambda i: (rows[i].get('bl') or 'L2', rows[i]['marks']))
    for k, i in zip(sorted(seq, key=['Easy', 'Medium', 'Hard'].index), order):
        rows[i]['difficulty'] = k


@app.post('/api/p/{id}/structure')
def manual_structure(id: str, body: dict = Body(...)):
    if load(id).get('other_sets'):
        raise ValueError('Create a new project before replacing a shared set structure.')
    """Faculty-defined structure. spec: [{module, questions:[{q, parts:[{part, marks, bl}]}], or:true}]"""
    spec = body.get('modules') or []
    items = []
    q_seen = set()
    for m in spec:
        for k, q in enumerate(m.get('questions', [])):
            qn = str(q['q']).lstrip('Qq')
            if qn in q_seen:
                raise ValueError(f'Question number Q{qn} is used twice.')
            q_seen.add(qn)
            parts = q.get('parts') or []
            if not parts:
                raise ValueError(f'Q{qn} needs at least one part with marks.')
            for j, pt in enumerate(parts):
                items.append(dict(q=qn, part=pt.get('part') or (chr(97 + j) if len(parts) > 1 else ''), marks=pt.get('marks'), bl=pt.get('bl', ''), co=pt.get('co', ''),
                                  module=str(m.get('module', '')), text='', after_or=bool(k and m.get('or', True) and j == 0), section=m.get('section', '')))
    with edit(id) as s:
        s['pattern'].update(body.get('pattern', {}))
        if s.get('template', {}).get('status') in (None, 'none', 'pending'):
            s['template'] = dict(status='manual', confirmed=False, items=[], pages=[], log=['Manual structure'], warnings=[])
    return template_confirm(id, dict(items=items, replace=body.get('replace', False)))


@app.post('/api/p/{id}/syllabus/reanalyze')
def syllabus_reanalyze(id: str):
    with edit(id) as s:
        s['analysis'] = generator.analyze_modules(s['mods'])
        generator.allocate_topics(s.get('rows', []), s['analysis'])
    return load(id)


@app.post('/api/p/{id}/outcomes/reanalyze')
def outcomes_reanalyze(id: str):
    folder = DATA / id
    with edit(id) as s:
        out_path = next(folder.glob('outcomes.*'), None)
        syl = clean_syllabus(text_pages(next(folder.glob('syllabus.*'))))
        s['catalog'] = coengine.outcome_catalog(syl, s.get('outcome_text', ''), out_path)
        s['approved'] = False
    return load(id)


@app.post('/api/p/{id}/suggest_co/{i}')
def suggest_co(id: str, i: int):
    s = load(id)
    r = s['rows'][i]
    mod_cos = [c for x in s['rows'] if x['module'] == r['module'] and x.get('co_printed') for c in x['co'].split(', ')]
    sug = coengine.suggest_cos(s['catalog'], ' '.join([r.get('question', ''), r.get('topic', ''), r.get('original', '')]), r.get('bl', ''), mod_cos)
    codes = [x['code'] for x in sug[:1]]
    return dict(suggestions=sug, links=coengine.links_for(s['catalog'], codes, s.get('approved')), approved=s.get('approved', False))


# ---------------------------------------------------------------- generation
def gen_context(s):
    with db() as c:
        rows = c.execute('select source,content from chunks where id=?', (s['id'],)).fetchall()
    index = generator.Index(rows)
    index.preference = s.get('paper', {}).get('preferred_chapter', '')
    index.topic_preferences = s.get('paper',{}).get('topic_preferences',{})
    index.reviewer = s.get('paper', {}).get('ai_reviewer', True)
    return dict(index=index, analysis=s['analysis'], past_lines=s.get('past_lines', []))


def co_text(s, codes):
    st = {x['code']: x['text'] for x in s.get('catalog', {}).get('statements', [])}
    return '; '.join(f'{c}: {st[c]}' for c in codes if c in st)


def run_job(id, indices, answer_only):
    job = JOBS[id]
    token = llm.job_model.set(job['model'])
    try:
        s = load(id)
        ctx = gen_context(s)
        director = supervisor.Supervisor(job,ctx)
        director.prepare(s)
        v3.checkpoint(db,id,job)
        job['log'].append('Indexed %d reference passages' % len(ctx['index'].rows))
        for target, i in indices:
            if job.get('cancel'):
                job['log'].append('Cancelled by user'); break
            job['set'] = target
            ctx['variant'] = target
            job['current'] = i
            s = load(id)
            v3.focus(s, target)
            r = s['rows'][i]
            answer_only = r.get('pending_task') == 'answer'
            r['options_only']=job.get('options_only',False)
            label = r['label']
            job['log'].append(f'Set {target} · {label}')
            ctx['retry'] = lambda msg: job['log'].append(f'{label} · {msg}')
            v3.checkpoint(db, id, job)

            def stage(st, i=i):
                with edit(id) as s2:
                    v3.focus(s2, target)
                    s2['rows'][i]['status'] = st
                    s2['rows'][i]['rev'] = s2['rows'][i].get('rev', 0) + 1
                    v3.focus(s2, job['active'])
                job['stage'] = st
            try:
                spec = director.blueprint(s,r)
                ctx['plan'] = spec
                codes = spec['codes']
                r['bl'] = spec['level']
                job['log'].append(f"{label} · {spec['topic']} · {', '.join(codes) or 'No CO statement'}")
                ctx['avoid'] = [x['question'] for k, x in enumerate(s['rows']) if x.get('question') and k != i]
                ctx['avoid'].extend(x['question'] for other in s.get('other_sets', {}).values()
                                    for x in other if x.get('question'))
                ctx['avoid_module'] = [x['question'] for k, x in enumerate(s['rows']) if x.get('question') and k != i and x['module'] == r['module']]
                ctx['co_text'] = co_text(s, codes)
                res = director.draft(s,r,answer_only,stage)
                director.check()
                with edit(id) as s2:
                    v3.focus(s2, target)
                    row = s2['rows'][i]
                    if row.get('locked') or row.get('status')=='validated' or row.get('question') != r.get('question'):
                        raise ValueError('Question changed during generation. Review before retrying.')
                    if res.get('translations'):
                        row.setdefault('translations',{}).update(res['translations'])
                    row.pop('answerDiagram',None)
                    for field,(code,entry) in res.get('headings',{}).items():
                        owner=s2['paper'] if field=='instructions' else row
                        if owner.get(field)==entry['source'] and not languages.current(owner,field,code):
                            key='translations' if field=='instructions' else 'translations_'+field
                            owner.setdefault(key,{})[code]=entry
                    row.update(question=res['question'], steps=res['steps'], refs=res['refs'], topic=res['topic'], status=res['status'], issues=res['issues'],
                               error='', bl=r['bl'], gen=res['meta'], rich='' if not answer_only else row.get('rich', ''))
                    row.pop('pending_task', None)
                    if not answer_only:
                        row.pop('edited',None)
                    v3.focus(s2, job['active'])
                    if not row.get('co') and codes:
                        row['co'] = ', '.join(codes); row['co_suggested'] = True
                    row['po'] = coengine.links_for(s2['catalog'], [c.strip() for c in row['co'].split(',')], s2.get('approved'))
                    row['gen']['fingerprint'] = examplan.fingerprint(row)
                    row['rev'] = row.get('rev', 0) + 1
                    s2['events'].append([time.strftime('%Y-%m-%d %H:%M:%S'), label, res['meta']['model'], ('Answer' if answer_only else 'Question') + f' {res["meta"]["ms"]} ms'])
                job['done'] += 1
                job['log'].append(f'{label}: {res["status"]} ({res["meta"]["ms"]} ms, {res["meta"]["tokens"]} tokens)')
            except Exception as e:
                if isinstance(e,supervisor.Cancelled):
                    raise
                msg = str(e)[:400]
                with edit(id) as s2:
                    v3.focus(s2, target)
                    s2['rows'][i].update(status='failed', error=msg)
                    s2['rows'][i]['rev'] = s2['rows'][i].get('rev', 0) + 1
                    v3.focus(s2, job['active'])
                job['failed'] += 1
                job['log'].append(f'{label}: failed - {msg}')
                log.warning('Generation %s %s failed: %s', id, label, msg)
                if isinstance(e, llm.OllamaError) and 'Cannot reach' in msg:
                    job['log'].append('Stopped: Ollama is not reachable.'); break
            finally:
                unfinished = v3.sets(load(id))[target][i].get('pending_task')
                job['tasks'][f'{target}.{i}'] = ('pending' if job.get('cancel') else 'failed') if unfinished else 'done'
                job['pending'] = [int(k.split('.')[1]) for k,v in job['tasks'].items()
                                  if k.startswith(job['active']+'.') and v=='queued']
                v3.checkpoint(db, id, job)
        director.finish(load(id),export_problems)
    except supervisor.Cancelled:
        job['log'].append('Cancelled. Unfinished slots can be resumed.')
    except Exception as e:
        job['log'].append('Job failed: ' + str(e)[:300])
        log.error(traceback.format_exc())
    finally:
        llm.job_model.reset(token)
        with edit(id) as state:
            for r in (row for rows in v3.sets(state).values() for row in rows):
                if r.get('pending_task') and r['status'] in ('queued','retrieving','generating','reviewing','answering'):
                    r.update(status='review' if r.get('question') else 'pending', rev=r.get('rev',0)+1)
        job['pending'] = []
        job['running'] = False
        job['current'] = None
        job['finished'] = time.strftime('%H:%M:%S')
        v3.checkpoint(db, id, job)


@app.post('/api/p/{id}/generate')
def generate(id: str, body: dict = Body(default={})):
    with generation_gate, lock(id):
        if any(j.get('running') for j in JOBS.values()):
            raise ValueError('A generation job is running. Wait for completion or stop it first.')
        return start_generation(id, body)


def start_generation(id, body):
    s = load(id)
    if (JOBS.get(id) or {}).get('running'):
        raise ValueError('Generation is already running for this paper.')
    if not s.get('template', {}).get('confirmed'):
        raise ValueError('Confirm the paper structure (Template step) before generating.')
    if not s.get('rows'):
        raise ValueError('The paper has no question slots.')
    mode = body.get('mode', 'all')
    answer_only = bool(body.get('answer_only'))
    rows = s['rows']
    if mode == 'all':
        idx = [i for i, r in enumerate(rows) if not r.get('question') and not r.get('figure') and r.get('pending_task')!='answer']
    elif mode == 'failed':
        idx = [i for i, r in enumerate(rows) if r.get('status') == 'failed' and not r.get('figure')]
        if idx:
            answer_only=rows[idx[0]].get('pending_task')=='answer'
            # Each row keeps its own task type when a failed batch is retried.
    else:
        idx = [int(i) for i in body.get('rows', [])]
        for i in idx:
            if i < 0 or i >= len(rows):
                raise ValueError('Invalid question index')
            if answer_only and not rows[i].get('question', '').strip():
                raise ValueError(rows[i]['label'] + ': enter the question text before generating its answer.')
    if mode in ('batch','resume'):
        idx = list(range(len(rows)))
    if not idx:
        raise ValueError('Nothing to generate: every non-figure slot already has a question. Use Regenerate on a single question.' if mode == 'all'
                         else 'No failed questions to retry.')
    options_only=body.get('options_only') is True
    if options_only and (mode!='rows' or len(idx)!=1 or answer_only or rows[idx[0]].get('qtype')!='MCQ' or not rows[idx[0]].get('question','').strip()):
        raise ValueError('Select one MCQ with a stem to regenerate options.')
    st = llm.status()
    if not st['connected']:
        raise ValueError(st['error'] or 'Ollama is not running.')
    if not st['model']:
        raise ValueError('No Ollama chat model installed.')
    with edit(id) as s:
        if any(not s['rows'][i].get('topic') for i in idx):
            s['analysis'] = generator.analyze_modules(s.get('mods', {}))
            generator.allocate_topics([s['rows'][i] for i in idx], s['analysis'])
        if any(not s['rows'][i].get('topic') and not s['rows'][i].get('question') for i in idx):
            raise ValueError('No usable syllabus topics found. Add topics in Syllabus or enter a topic for each question.')
        replace = mode=='rows' and len(idx)==1 and not answer_only and body.get('replace_edited') is True
        tasks = v3.prepare(s, mode, idx, answer_only,replace_edited=replace)
    JOBS[id] = dict(running=True, options_only=options_only, active=s.get('active_set','A'), uid=uuid.uuid4().hex, tasks={f'{k}.{i}':'queued' for k,i in tasks},
                    total=len(tasks), done=0, failed=0, pending=list(idx), current=None, stage='', log=[f'Model {st["model"]}'],
                    started=time.strftime('%H:%M:%S'), started_at=time.time(), mode=mode, model=st['model'])
    v3.checkpoint(db, id, JOBS[id])
    threading.Thread(target=run_job, args=(id, tasks, answer_only), daemon=True).start()
    return JOBS[id]


@app.get('/api/p/{id}/job')
def job(id: str):
    s = load(id)
    return dict(job=JOBS.get(id), rows=[dict(i=i, rev=r.get('rev', 0), status=r.get('status')) for i, r in enumerate(s.get('rows', []))])


@app.post('/api/p/{id}/job/cancel')
def cancel(id: str):
    if JOBS.get(id):
        JOBS[id]['cancel'] = True
    return JOBS.get(id) or {}


@app.get('/api/p/{id}/rows')
def rows(id: str, idx: str = ''):
    s = load(id)
    want = {int(x) for x in idx.split(',') if x.strip().isdigit()}
    return {i: r for i, r in enumerate(s['rows']) if not want or i in want}


# ------------------------------------------------------------------- export
import marks as markcalc


@app.get('/api/p/{id}/audit')
def audit(id: str):
    s = load(id)
    a = markcalc.audit(s)
    a['export_problems'] = export_problems(s, 'paper')
    return a


@app.post('/api/translate')
def translate_text(body: dict = Body(...)):
    return {'text': languages.translate(body.get('source'), body.get('code'), body.get('glossary',''))}


def export_problems(s, view):
    probs = []
    if not s.get('rows'):
        return ['The paper has no questions.']
    if view in ('mapping', 'refs'):
        return probs
    paper = s.get('paper', {})
    code = languages.target(paper)
    if (view == 'paper' or view=='key' and paper.get('translate_key')) and code:
        items = [(paper, 'instructions', 'Instructions')]
        items.extend((r, 'question', r['label']) for r in s['rows'])
        for i,r in enumerate(s['rows']):
            prev=s['rows'][i-1] if i else {}
            for field,group in [('section','section'),('prompt_title','group')]:
                if r.get(group)!=prev.get(group):
                    items.append((r,field,r['label']+' heading'))
            if view=='key':
                items.extend((x,'answer',r['label']+' answer') for x in r.get('steps',[]))
        for item, field, label in items:
            if not (item.get(field) or '').strip():
                continue
            if not languages.current(item, field, code):
                probs.append(f'{label}: translation missing or out of date.')
            elif not languages.entry_for(item,field,code).get('reviewed'):
                probs.append(f'{label}: review the translation.')
            elif sorted(re.findall(r'\d+',item[field])) != sorted(re.findall(r'\d+',languages.current(item,field,code))):
                probs.append(f'{label}: numbers differ in translation.')
    probs += [i['text'] for i in markcalc.audit(s)['issues'] if i['level'] == 'error']
    for r in s['rows']:
        if not (r.get('question') or '').strip():
            probs.append(f"{r['label']}: question text is missing" + (' (figure question, enter it manually)' if r.get('figure') else '.'))
        trace = r.get('gen') or {}
        if r.get('qtype')=='MCQ' and not generator.valid_mcq(r):
            probs.append(r['label']+': provide four distinct options and one matching correct answer.')
        if r.get('status')=='failed' or r.get('pending_task'):
            probs.append(r['label']+': generation unfinished. Resolve the failed or pending task.')
        if trace.get('plan'):
            try:
                current_plan=examplan.plan(s,r)
                if current_plan['outcomes']!=trace['plan']['outcomes'] and r.get('status')!='validated':
                    probs.append(r['label']+': the assigned outcome has changed. Review alignment.')
            except ValueError as exc:
                probs.append(str(exc))
            if not any(examplan.aligned(r.get('topic',''),text) for _,text in r.get('refs',[])):
                probs.append(r['label']+': supporting excerpts do not cover the topic. Recheck the source.')
            if not r.get('refs') or not r.get('steps') or any(not x.get('source') for x in r.get('steps',[])):
                probs.append(r['label']+': missing textbook evidence.')
            if r.get('status')!='validated' and (trace.get('fingerprint')!=examplan.fingerprint(r)
                                                or trace.get('quality',{}).get('decision')!='Ready for faculty approval'):
                probs.append(r['label']+': review the generation evidence and validate this question.')
        if view in ('key', 'scheme'):
            st = r.get('steps') or []
            if not st:
                probs.append(f"{r['label']}: no marking steps.")
            elif sum(int(x.get('marks') or 0) for x in st) != r['marks']:
                probs.append(f"{r['label']}: marking steps total {sum(int(x.get('marks') or 0) for x in st)}, question carries {r['marks']}.")
    return probs


def browser():
    for c in [r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe', r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
              r'C:\Program Files\Google\Chrome\Application\chrome.exe', shutil.which('msedge') or '', shutil.which('chrome') or '']:
        if c and Path(c).exists():
            return c
    return None


@app.post('/api/p/{id}/export/pdf')
def export_pdf(id: str, body: dict = Body(...)):
    s = load(id)
    html = body.get('html', '')
    if not html.strip():
        raise ValueError('Nothing to export')
    probs = export_problems(s, body.get('view', 'paper'))
    if probs and not body.get('draft'):
        raise ValueError('Resolve before export: ' + ' | '.join(probs[:6]) + (f' (+{len(probs) - 6} more)' if len(probs) > 6 else ''))
    return render_pdf(s, body)


def render_pdf(s,body):
    html = body['html']
    if body.get('draft'):
        html += '<div style="position:fixed;top:2mm;right:8mm;color:#a00;font-weight:bold">DRAFT</div>'
    exe = browser()
    if not exe:
        raise ValueError('PDF export needs Microsoft Edge or Google Chrome. Use the browser Print dialog instead.')
    tmpdir = ROOT / 'temp' / ('pdf_' + uuid.uuid4().hex[:8]); tmpdir.mkdir(parents=True)
    try:
        base = (ROOT / 'public').as_uri() + '/'
        doc = (f'<!doctype html><html><head><meta charset=utf-8><base href="{base}"><link rel=stylesheet href="katex.min.css">'
               f'<link rel=stylesheet href="style.css"><style>@page{{size:A4;margin:0}}body{{margin:0;background:white}}'
               f'.paper{{box-shadow:none!important;margin:0!important;break-after:page}}.paper:last-child{{break-after:auto}}</style></head>'
               f'<body class=printing>{html}</body></html>')
        src = tmpdir / 'paper.html'; src.write_text(doc, 'utf8')
        out = tmpdir / 'paper.pdf'
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            subprocess.run([exe, '--headless=new', '--disable-gpu', '--no-pdf-header-footer', '--user-data-dir=' + str(tmpdir / 'profile'),
                            '--print-to-pdf=' + str(out), src.as_uri()], capture_output=True, timeout=90)
        else:
            with sync_playwright() as driver:
                instance = driver.chromium.launch(executable_path=str(exe), headless=True)
                try:
                    page = instance.new_page(java_script_enabled=False)
                    page.goto(src.as_uri(), wait_until='load')
                    page.evaluate('document.fonts.ready.then(() => true)')
                    page.pdf(path=str(out), format='A4', print_background=True, prefer_css_page_size=True)
                finally:
                    instance.close()
        if not out.exists():
            raise ValueError('The browser did not produce a PDF.')
        data = out.read_bytes()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    name = re.sub(r'[^\w-]+', '_', (s['paper'].get('code') or s['title']))[:40] + '_' + body.get('view', 'paper') + '.pdf'
    return Response(data, media_type='application/pdf', headers={'Content-Disposition': f'attachment; filename="{name}"'})


@app.get('/api/p/{id}/export/docx')
def export_docx(id: str, view: str = 'paper', draft: bool = False):
    import wordexport
    s = load(id)
    probs = export_problems(s, view)
    if probs and not draft:
        raise ValueError('Resolve before export: ' + ' | '.join(probs[:6]) + (f' (+{len(probs) - 6} more)' if len(probs) > 6 else ''))
    data = wordexport.build(dict(s,draft_export=draft), view)
    name = re.sub(r'[^\w-]+', '_', (s['paper'].get('code') or s['title']))[:40] + '_' + view + '.docx'
    return Response(data, media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                    headers={'Content-Disposition': f'attachment; filename="{name}"'})


import studio_v2
studio_v2.register(app, sys.modules[__name__])
v3.register(app, sys.modules[__name__])

if __name__ == '__main__':
    threading.Thread(target=llm.test_inference, daemon=True).start()
    if os.environ.get('QH_NO_BROWSER') != '1':
        threading.Timer(2.0, lambda: webbrowser.open('http://127.0.0.1:8765')).start()
    uvicorn.run(app, host='127.0.0.1', port=8765, log_level='info')
