"""Course outcome statements, CO-PO-PSO mapping matrices and attainment tables."""
import re
from pathlib import Path
import fitz

INTRO = re.compile(r'(?i)^(?:at\s+the\s+end\s+of\s+(?:the|this)\s+course|upon\s+(?:successful\s+)?completion|after\s+(?:studying|completing)|'
                   r'on\s+completion|students?\s+(?:will|should)\s+be\s+able|the\s+students?\s+will\s+be\s+able|learners?\s+will\s+be\s+able|'
                   r'course\s+outcomes?|cos?\s*[:\-]?\s*$)')
INTRO_ANY = re.compile(r'(?i)\b(?:will|should)\s+be\s+able\s+to\s*[:\-]?\s*$|\bat\s+the\s+end\s+of\s+the\s+course\b')
HEAD = re.compile(r'(?im)^\s*course\s+outcomes?\b[^\n]*$')
STOP = re.compile(r'(?im)^\s*(?:assessment\s+details|suggested\s+learning|text\s*books?|reference\s*books?|web\s+links|activity\s+based|'
                  r'program(?:me)?\s+outcomes?|mapping\s+of|co[-\s]*po|cie\b|see\b|teaching[-\s]learning|module[-\s]*\d)')
BULLET = re.compile(r'^\s*(?:[●•▪◦‣\-–*·]|\(?[0-9ivx]{1,4}[.)]|\(?[a-h][.)])\s*')
CODE = re.compile(r'^\s*\(?((?:CO|C)\s*[-.]?\s*\d{1,2})\)?\s*[:.\-–)]?\s*', re.I)
VERB = re.compile(r'(?i)^(?:to\s+)?(describe|design|apply|analy[sz]e|develop|understand|explain|identify|define|evaluate|create|demonstrate|'
                  r'implement|compare|illustrate|use|solve|construct|formulate|model|interpret|summari[sz]e|discuss|classify|compute|'
                  r'determine|examine|outline|recall|list|state|build|write|choose|select|assess|justify|plan|test|differentiate|'
                  r'distinguish|make|perform|appraise|realize|realise|gain|acquire|learn|know|recognize|recognise|infer|relate|elaborate)\b')
BLOOM_VERB = {
    'L1': 'define list state recall identify name recognize know outline',
    'L2': 'describe explain understand summarize summarise discuss illustrate interpret classify differentiate distinguish elaborate',
    'L3': 'apply use solve demonstrate implement compute construct perform write build make',
    'L4': 'analyse analyze compare examine infer relate test determine',
    'L5': 'evaluate assess justify appraise choose select',
    'L6': 'design develop create formulate plan model',
}


def bloom_of(statement):
    m = VERB.match(statement.strip())
    if not m:
        return ''
    v = m[1].lower()
    for k, words in BLOOM_VERB.items():
        if any(v.startswith(w[:6]) for w in words.split()):
            return k
    return ''


def _section(text):
    """Candidate course outcome sections, best first. A wrapped sentence ending in 'course outcomes.' is not a heading."""
    out = []
    for h in HEAD.finditer(text):
        line = h.group(0).strip()
        if re.fullmatch(r'(?i)course\s+outcomes?\s*\.', line):
            continue
        rest = text[h.end():]
        s = STOP.search(rest)
        body = rest[:s.start()] if s else rest[:2500]
        lines = [l.strip() for l in body.splitlines() if l.strip()]
        verbs = sum(1 for l in lines if VERB.match(BULLET.sub('', CODE.sub('', l, count=1), count=1)))
        out.append((verbs, line, body))
    out.sort(key=lambda x: -x[0])
    return [(l, b) for v, l, b in out if v]


def extract_statements(text, source='syllabus'):
    """Return list of outcome dicts: code, text, printed(bool), source, bloom."""
    found = []
    for heading, body in _section(text):
        lines = [l.rstrip() for l in body.splitlines()]
        # join wrapped lines: a line that does not start with a bullet/code/verb continues the previous one
        items = []
        for raw in lines:
            l = raw.strip()
            if not l:
                continue
            if INTRO.match(l) or INTRO_ANY.search(l) and len(l) < 110 and not CODE.match(l):
                continue
            starts = bool(BULLET.match(l) or CODE.match(l))
            if starts or not items:
                items.append(l)
            else:
                items[-1] += ' ' + l
        for it in items:
            code = ''
            t = it
            m = CODE.match(t)
            if m:
                code = re.sub(r'[^0-9]', '', m[1])
                t = t[m.end():]
            t = BULLET.sub('', t, count=1).strip()
            m = CODE.match(t)
            if m and not code:
                code = re.sub(r'[^0-9]', '', m[1]); t = t[m.end():].strip()
            # strip an intro phrase prefixed on the same line ("At the end ... able to: Describe ...")
            t = re.sub(r'(?i)^.*?\b(?:will|should)\s+be\s+able\s+to\s*[:\-]?\s*', '', t) if INTRO_ANY.search(t) and VERB.search(re.sub(r'(?i)^.*?able\s+to\s*[:\-]?\s*', '', t)) else t
            t = re.sub(r'\s+', ' ', t).strip(' .;')
            if len(re.findall(r'[A-Za-z]', t)) < 12:
                continue
            if INTRO.match(t) or INTRO_ANY.search(t):
                continue
            if not code and not VERB.match(t):
                continue
            found.append(dict(code=('CO' + code) if code else '', text=t + '.', printed=bool(code), source=source, bloom=bloom_of(t), heading=heading.strip()))
        if found:
            break
    # Inline numbered form anywhere: "CO1: Describe ..." lines
    if not found:
        for m in re.finditer(r'(?im)^\s*(CO\s*-?\s*\d{1,2})\s*[:.\-–)]\s*([^\n]{12,})$', text):
            t = m[2].strip()
            if INTRO.match(t) or INTRO_ANY.search(t):
                continue
            found.append(dict(code=re.sub(r'[^A-Z0-9]', '', m[1].upper()), text=t, printed=True, source=source, bloom=bloom_of(t), heading=''))
    # numbering: keep printed codes; propose numbering for unnumbered statements in printed order
    used = {f['code'] for f in found if f['code']}
    n = 0
    for f in found:
        if f['code']:
            continue
        n += 1
        while 'CO%d' % n in used:
            n += 1
        f['code'] = 'CO%d' % n
        f['proposed'] = True
        used.add(f['code'])
    # dedupe by code keeping first
    seen = set(); out = []
    for f in found:
        if f['code'] in seen:
            continue
        seen.add(f['code']); out.append(f)
    return out


# ------------------------------------------------------------------ tables
def raw_tables(path):
    path = Path(path) if path else None
    if not path or not path.exists():
        return []
    tabs = []
    if path.suffix.lower() == '.pdf':
        doc = fitz.open(path)
        for p in doc:
            try:
                for t in p.find_tables().tables:
                    tabs.append(dict(page=p.number, rows=t.extract(), bbox=list(t.bbox)))
            except Exception:
                pass
        if not tabs:
            try:
                import pdfplumber
                with pdfplumber.open(str(path)) as pdf:
                    for i, pg in enumerate(pdf.pages):
                        for t in pg.extract_tables():
                            tabs.append(dict(page=i, rows=t, bbox=None))
            except Exception:
                pass
    elif path.suffix.lower() == '.docx':
        from docx import Document
        for i, t in enumerate(Document(path).tables):
            rows = []
            for r in t.rows:
                cells, prev = [], None
                for c in r.cells:
                    cells.append(None if c._tc is prev else c.text)
                    prev = c._tc
                rows.append(cells)
            tabs.append(dict(page=0, rows=rows, bbox=None))
    return tabs


def _norm_col(x):
    return re.sub(r'\s+', '', (x or '')).upper()


def split_blocks(rows):
    """A PDF table can contain several stacked tables. Split on title rows (first cell set, rest None/empty)."""
    blocks, cur = [], []
    for r in rows:
        cells = [c for c in r]
        filled = [c for c in cells if c not in (None, '')]
        title = len(filled) <= 3 and cells and cells[0] and re.search(r'(?i)mapping|attainment|articulation|matrix', cells[0] or '')
        if title and cur:
            blocks.append(cur); cur = []
        cur.append(r)
    if cur:
        blocks.append(cur)
    return blocks


def parse_matrix(block):
    """Return a structured matrix or None. Expands abbreviated headers (PO1, 2, 3 ... PS1)."""
    title = ' '.join(str(c) for c in block[0] if c).strip()
    meta = []
    head_i = None
    for i, r in enumerate(block):
        cells = [_norm_col(c) for c in r]
        if sum(1 for c in cells if re.fullmatch(r'(?:PO|PSO|PS)\d{1,2}', c)) >= 1 and sum(1 for c in cells if re.fullmatch(r'(?:PO|PSO|PS)?\d{1,2}', c)) >= 3:
            head_i = i; break
        meta.append(' '.join(str(c).replace('\n', ' ') for c in r if c))
    if head_i is None:
        # CO attainment style table: header row with CO + attainment columns
        for i, r in enumerate(block):
            cells = [str(c or '').replace('\n', ' ').strip() for c in r]
            if cells and _norm_col(cells[0]) == 'CO' and any(re.search(r'(?i)attain', c) for c in cells[1:]):
                cols = [c for c in cells[1:]]
                rows = []
                for rr in block[i + 1:]:
                    lab = _norm_col(rr[0])
                    if re.fullmatch(r'CO\d{1,2}', lab):
                        rows.append(dict(co=lab, values=[str(x or '').strip() for x in rr[1:]]))
                if rows:
                    kinds = []
                    for c in cols:
                        lc = c.lower()
                        kinds.append('direct' if 'direct' in lc and 'indirect' not in lc else 'indirect' if 'indirect' in lc else 'total')
                    return dict(type='co_attainment', title=title, meta=meta, columns=cols, column_kinds=kinds, rows=rows)
        return None
    header = block[head_i]
    cols = []
    series = 'PO'
    for j, c in enumerate(header):
        if c is None:
            cols.append(None); continue
        t = _norm_col(c)
        m = re.fullmatch(r'(PO|PSO|PS)?(\d{1,2})', t)
        if not m:
            cols.append('' if not t else '#' + t); continue
        if m[1]:
            series = 'PSO' if m[1] in ('PSO', 'PS') else 'PO'
        cols.append(series + m[2])
    rows = []
    for r in block[head_i + 1:]:
        lab = _norm_col(r[0]) if r and r[0] else ''
        if not re.fullmatch(r'CO\d{1,2}', lab):
            continue
        vals = {}
        for j, c in enumerate(cols):
            if not c or c.startswith('#') or j >= len(r):
                continue
            v = (r[j] or '').strip()
            vals[c] = v
        rows.append(dict(co=lab, values=vals))
    columns = [c for c in cols if c and not c.startswith('#')]
    numeric = [v for row in rows for v in row['values'].values() if v]
    decimal = any(re.fullmatch(r'\d*\.\d+', v) for v in numeric)
    kind = 'po_attainment' if re.search(r'(?i)attain', title) or decimal else 'mapping'
    return dict(type=kind, title=title, meta=meta, columns=columns, po=[c for c in columns if c.startswith('PO')],
                pso=[c for c in columns if c.startswith('PSO')], rows=rows, header_raw=[c for c in header])


def extract_tables(path):
    out = []
    seen = set()
    for t in raw_tables(path):
        for b in split_blocks(t['rows']):
            m = parse_matrix(b)
            if not m:
                continue
            key = (m['type'], repr(m['rows']), ' '.join(m['meta']))
            dup = key in seen
            seen.add(key)
            m['page'] = t['page']
            m['duplicate'] = dup
            m['section'] = next((re.sub(r'(?i).*sec(?:tion)?\s*[:.]?\s*', '', x).strip() for x in ' | '.join(m['meta']).split('  ') if re.search(r'(?i)\bsec', x)), '')
            sec = re.search(r"(?i)sec(?:tion)?\s*[:.]?\s*([IVX\d ]{0,5}[‘'`’]\s*[A-Z]\s*[’'`‘]|[IVX\d ]{0,5}\b[A-Z]\b)", ' '.join(m['meta']))
            m['section'] = re.sub(r"[\s‘’'`]+", ' ', sec[1]).strip().replace('I V', 'IV') if sec else ''
            out.append(m)
    return out


def outcome_catalog(syllabus_text, outcome_text, outcome_path):
    """Build the full catalog: statements, matrices, attainment, and consistency notes."""
    statements = extract_statements(outcome_text or '', 'outcome document') if outcome_text else []
    syl = extract_statements(syllabus_text or '', 'syllabus')
    notes = []
    if not statements:
        statements = syl
    elif syl:
        notes.append('Outcome document statements used; syllabus lists %d statements.' % len(syl))
    tables = extract_tables(outcome_path) if outcome_path else []
    mapping = next((t for t in tables if t['type'] == 'mapping' and not t['duplicate']), None)
    if mapping:
        codes = {s['code'] for s in statements}
        mapped = [r['co'] for r in mapping['rows']]
        missing = [c for c in sorted(codes, key=lambda x: int(x[2:])) if c not in mapped]
        extra = [c for c in mapped if c not in codes]
        if missing:
            notes.append('Mapping matrix has no rows for ' + ', '.join(missing) + '. Those outcomes have no PO/PSO links until faculty add them.')
        if extra:
            notes.append('Matrix rows ' + ', '.join(extra) + ' have no outcome statement.')
    if any(s.get('proposed') for s in statements):
        notes.append('Outcome codes were not printed in the source. Numbering %s follows printed order and needs faculty confirmation.' %
                     ', '.join(s['code'] for s in statements if s.get('proposed')))
    return dict(statements=statements, tables=tables, notes=notes, version=2)


def links_for(catalog, co_codes, approved):
    """PO/PSO codes with strength for the given COs, only from the approved mapping matrix."""
    if not approved:
        return []
    m = next((t for t in catalog.get('tables', []) if t['type'] == 'mapping' and not t['duplicate']), None)
    if not m:
        return []
    out = {}
    for r in m['rows']:
        if r['co'] in co_codes:
            for k, v in r['values'].items():
                if v and v not in ('-', '–'):
                    out[k] = max(out.get(k, ''), v)
    order = m['columns']
    return [dict(code=k, strength=out[k]) for k in order if k in out]


def suggest_cos(catalog, text, bloom='', module_cos=None, top=2):
    """Rank outcome statements for a question. TF-IDF similarity + Bloom verb agreement + module prior."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    st = catalog.get('statements', [])
    if not st or not text.strip():
        return []
    docs = [s['text'] for s in st]
    vec = TfidfVectorizer(stop_words='english', ngram_range=(1, 2), sublinear_tf=True).fit(docs + [text])
    X = vec.transform(docs); q = vec.transform([text])
    sims = (X @ q.T).toarray().ravel()
    scores = []
    for s, sim in zip(st, sims):
        sc = float(sim)
        if bloom and s.get('bloom') == bloom:
            sc += 0.05
        if module_cos and s['code'] in module_cos:
            sc += 0.15
        scores.append((sc, s['code']))
    scores.sort(reverse=True)
    return [dict(code=c, score=round(v, 3)) for v, c in scores[:top] if v > 0.02]
