"""Multi-stage question paper template analysis.

Stage 1  PyMuPDF native words with bounding boxes
Stage 2  PDF tables (PyMuPDF find_tables, pdfplumber fallback)
Stage 3  Scanned pages rendered at 300 DPI
Stage 4  OpenCV deskew, denoise, threshold, ruling-line detection, cell segmentation
Stage 5  Tesseract OCR (TSV, positional) with targeted region retries
Stage 6  Optional local LLM interpretation of header fields / unstructured text

All boxes are stored in original PDF page coordinates (points, origin top-left).
"""
import io, json, os, re, shutil, subprocess, hashlib, base64
from pathlib import Path
from collections import Counter, defaultdict
import fitz
import numpy as np

DPI = 300
SCALE = DPI / 72.0


# ---------------------------------------------------------------- utilities
def tesseract_exe():
    for c in [os.environ.get('TESSERACT_EXE', ''), shutil.which('tesseract') or '',
              r'D:\AI\Tesseract\tesseract.exe', r'C:\Program Files\Tesseract-OCR\tesseract.exe']:
        if c and Path(c).exists():
            return c
    return None


def run_tesseract(png_bytes, psm=3, extra=()):
    exe = tesseract_exe()
    if not exe:
        raise RuntimeError('Tesseract OCR not found. Set TESSERACT_EXE or install Tesseract with English data.')
    languages = os.getenv('QH_OCR_LANG','eng')
    r = subprocess.run([exe, 'stdin', 'stdout', '-l', languages, '--psm', str(psm), *extra, 'tsv'], input=png_bytes,
                       capture_output=True, timeout=240, env=dict(os.environ, OMP_THREAD_LIMIT='4'))
    if r.returncode:
        raise RuntimeError('Tesseract failed: ' + r.stderr.decode('utf8', 'replace')[:300])
    words = []
    for line in r.stdout.decode('utf8', 'replace').splitlines()[1:]:
        f = line.split('\t')
        if len(f) < 12 or not f[11].strip():
            continue
        try:
            conf = float(f[10])
        except ValueError:
            continue
        x, y, w, h = map(int, f[6:10])
        words.append(dict(text=f[11].strip(), x0=x, y0=y, x1=x + w, y1=y + h, conf=conf,
                          block=int(f[2]), par=int(f[3]), line=int(f[4])))
    return words


def png(img):
    import cv2
    ok, buf = cv2.imencode('.png', img)
    return buf.tobytes()


# ------------------------------------------------------------ stage 3 + 4
def render_gray(page, dpi=DPI):
    pm = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width).copy()


def deskew(gray):
    import cv2
    small = cv2.resize(gray, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA)
    _, bw = cv2.threshold(255 - small, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # keep only long horizontal strokes (table rules / text baselines) to speed up the transform
    bw = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(20, small.shape[1] // 30), 1)))
    lines = cv2.HoughLinesP(bw, 1, np.pi / 1440, threshold=120, minLineLength=small.shape[1] // 3, maxLineGap=8)
    angles = []
    if lines is not None:
        for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
            a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
            if abs(a) < 5:
                angles.append(a)
    angle = float(np.median(angles)) if angles else 0.0
    if abs(angle) < 0.08:
        return gray, 0.0
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255), angle


def preprocess(gray):
    import cv2
    den = cv2.fastNlMeansDenoising(gray, None, h=12, templateWindowSize=7, searchWindowSize=21)
    bw = cv2.adaptiveThreshold(den, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 41, 15)
    return den, bw


def _runs(profile, min_val):
    """Return centre positions of consecutive runs above threshold."""
    out = []
    on = False
    start = 0
    for i, v in enumerate(profile):
        if v >= min_val and not on:
            on, start = True, i
        elif v < min_val and on:
            on = False
            out.append((start, i - 1))
    if on:
        out.append((start, len(profile) - 1))
    return [int((a + b) // 2) for a, b in out]


def detect_grid(bw):
    """Detect ruled table lines. Returns dict with horizontal y's, vertical segments and the masks."""
    import cv2
    inv = 255 - bw
    h, w = bw.shape
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 25), 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(25, h // 70)))
    hor = cv2.morphologyEx(inv, cv2.MORPH_OPEN, hk, iterations=1)
    ver = cv2.morphologyEx(inv, cv2.MORPH_OPEN, vk, iterations=1)
    hor = cv2.dilate(hor, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 3)))
    ver = cv2.dilate(ver, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 9)))
    # horizontal lines: rows with long dark runs
    hprof = (hor > 0).sum(axis=1)
    ys = _runs(hprof, w * 0.30)
    # vertical segments
    num, labels, stats, _ = cv2.connectedComponentsWithStats((ver > 0).astype(np.uint8), 8)
    vsegs = []
    for i in range(1, num):
        x, y, ww, hh, area = stats[i]
        if hh >= max(30, h // 60) and ww < 25:
            vsegs.append((int(x + ww // 2), int(y), int(y + hh)))
    # horizontal extent of the table
    # drop scanner edge shadows near the page borders
    vsegs = [s for s in vsegs if w * 0.03 < s[0] < w * 0.97]
    xs = [s[0] for s in vsegs]
    mask = cv2.bitwise_or(hor, ver)
    return dict(ys=ys, vsegs=vsegs, x0=int(min(xs)) if xs else 0, x1=int(max(xs)) if xs else int(w), mask=mask)


def remove_lines(gray, mask):
    """Paint ruling lines white so OCR does not read them as | or l characters."""
    import cv2
    out = gray.copy()
    m = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    out[m > 0] = 255
    return out


def grid_rows(grid):
    """Build row bands between horizontal lines and the vertical separators crossing each band."""
    ys = grid['ys']
    bands = []
    for a, b in zip(ys, ys[1:]):
        if b - a < 18:
            continue
        mid0, mid1 = a + (b - a) * 0.25, a + (b - a) * 0.75
        cuts = sorted({x for x, y0, y1 in grid['vsegs'] if y0 <= mid0 + 4 and y1 >= mid1 - 4})
        merged = []
        for x in cuts:
            if merged and x - merged[-1] < 14:
                continue
            merged.append(x)
        bands.append(dict(y0=a, y1=b, cuts=merged))
    return bands


# ------------------------------------------------------------- OCR stage 5
def windows_words(image):
    if os.name != 'nt' or os.getenv('QH_OCR_LANG','eng') != 'eng':
        return []
    try:
        result = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',
                                 str(Path(__file__).with_name('windows_ocr.ps1'))],
                                input=base64.b64encode(image),capture_output=True,timeout=40,check=True)
        return [dict(w,block=901,par=0,conf=0,engine='Windows OCR')
                for w in json.loads(result.stdout.decode('utf-8-sig'))]
    except (OSError,ValueError,subprocess.SubprocessError):
        return []


def number_conflicts(primary,secondary):
    """Compare co-located exam fields without replacing a printed value."""
    conflicts=[]
    field=re.compile(r'(?:Q[.-]?|CO|L)?\d{1,3}[a-h]?|OR|ANY|ALL|attempt|compulsory|section|part|marks|hours?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve',re.I)
    for w in primary:
        a=w['text'].strip('().:')
        if not field.fullmatch(a) and a.casefold() not in ('so','s0','o','i','l'):
            continue
        for other in secondary:
            x=min(w['x1'],other['x1'])-max(w['x0'],other['x0'])
            y=min(w['y1'],other['y1'])-max(w['y0'],other['y0'])
            if x<=0 or y<=0 or x*y<.55*(w['x1']-w['x0'])*(w['y1']-w['y0']):
                continue
            b=other['text'].strip('().:')
            if b and b.casefold()!=a.casefold() and (field.fullmatch(a) or field.fullmatch(b)):
                conflicts.append(dict(primary=a,secondary=b,confidence=w.get('conf'),bbox=to_pt((w['x0'],w['y0'],w['x1'],w['y1']))))
            break
    return conflicts


def ocr_page(page, cache):
    key = f"v4b-{os.getenv('QH_OCR_LANG','eng')}-p{page.number}"
    if key in cache:
        return cache[key]
    gray = render_gray(page)
    gray, angle = deskew(gray)
    den, bw = preprocess(gray)
    grid = detect_grid(bw)
    clean = remove_lines(den, grid.pop('mask'))
    words = run_tesseract(png(clean), psm=3)
    # Retry with block mode when the page looks sparse or low confidence
    good = [w for w in words if w['conf'] > 50]
    passes = ['automatic']
    conflicts = []
    if len(good) < 40 or len(good)<.8*len(words):
        def quality(items):
            return sum(max(-20,w['conf']-45) for w in items)
        candidates = [words]
        for img,mode,label in [(clean,6,'block'),(gray,11,'sparse grayscale')]:
            candidates.append(run_tesseract(png(img),psm=mode))
            passes.append(label)
        words = max(candidates,key=quality)
    secondary = windows_words(png(gray))
    if secondary:
        passes.append('Windows OCR')
        conflicts = number_conflicts(words,secondary)
        if sum(w['conf']>50 for w in words)<5 and len(secondary)>len(words):
            words = secondary
    # Sparse-text retry for the top band (logos, USN boxes and codes are often skipped by layout analysis)
    top = int(gray.shape[0] * 0.22)
    sparse = run_tesseract(png(clean[:top]), psm=11)
    for w in sparse:
        if w['conf'] < 55 or not re.search(r'[A-Za-z0-9]{2}', w['text']):
            continue
        if not any(min(w['x1'], o['x1']) - max(w['x0'], o['x0']) > 0 and min(w['y1'], o['y1']) - max(w['y0'], o['y0']) > 0 for o in words):
            w['block'] = 900
            words.append(w)
    res = dict(words=words, grid=grid, angle=float(angle), size=[int(x) for x in gray.shape], dpi=DPI,passes=passes,conflicts=conflicts)
    cache[key] = res
    return res


def ocr_region(page, bbox_px, psm=7, whitelist=None, scale=2.0):
    """Re-OCR a small region (pixel coords at DPI) at a higher resolution."""
    import cv2
    x0, y0, x1, y1 = bbox_px
    clip = fitz.Rect(x0 / SCALE, y0 / SCALE, x1 / SCALE, y1 / SCALE)
    pm = page.get_pixmap(dpi=int(DPI * scale), clip=clip, colorspace=fitz.csGRAY, alpha=False)
    img = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width).copy()
    # remove residual ruling lines on borders
    pad = int(6 * scale)
    img[:pad, :] = 255; img[-pad:, :] = 255; img[:, :pad] = 255; img[:, -pad:] = 255
    _, bw = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    bw = cv2.copyMakeBorder(bw, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    extra = ('-c', 'tessedit_char_whitelist=' + whitelist) if whitelist else ()
    return ' '.join(w['text'] for w in run_tesseract(png(bw), psm=psm, extra=extra)).strip()


# ---------------------------------------------------------- word handling
def native_words(page):
    return [dict(text=w[4], x0=w[0] * SCALE, y0=w[1] * SCALE, x1=w[2] * SCALE, y1=w[3] * SCALE, conf=99,
                 block=w[5], par=0, line=w[6]) for w in page.get_text('words')]


def lines_of(words, tol=0.55):
    """Group words into visual lines by vertical overlap."""
    ws = sorted(words, key=lambda w: ((w['y0'] + w['y1']) / 2, w['x0']))
    lines = []
    for w in ws:
        cy = (w['y0'] + w['y1']) / 2
        hgt = max(8, w['y1'] - w['y0'])
        for ln in lines:
            if abs(ln['cy'] - cy) < hgt * tol and not (ln['x1'] < w['x0'] - 900):
                ln['words'].append(w); ln['x0'] = min(ln['x0'], w['x0']); ln['x1'] = max(ln['x1'], w['x1'])
                ln['y0'] = min(ln['y0'], w['y0']); ln['y1'] = max(ln['y1'], w['y1'])
                break
        else:
            lines.append(dict(cy=cy, words=[w], x0=w['x0'], x1=w['x1'], y0=w['y0'], y1=w['y1']))
    for ln in lines:
        ln['words'].sort(key=lambda w: w['x0'])
        ln['text'] = ' '.join(w['text'] for w in ln['words'])
    lines.sort(key=lambda l: l['cy'])
    return lines


def reading_order(words, width):
    """Split only when independent question sequences flank a clear gutter."""
    mid = width / 2
    left = [w for w in words if w['x1'] < mid]
    right = [w for w in words if w['x0'] >= mid]
    def anchors(items, offset):
        return [w for w in items if w['x0'] < offset + width*.15
                and re.match(r'^Q[.-]*\d+', w['text'], re.I)]
    a, b = anchors(left,0), anchors(right,mid)
    if not a or not b:
        return lines_of(words)
    top = min(w['y0'] for w in a+b)-4
    if any(w['y0']>=top and w['x0'] < mid <= w['x1'] for w in words):
        return lines_of(words)
    return (lines_of([w for w in words if w['y0']<top]) +
            lines_of([w for w in left if w['y0']>=top]) +
            lines_of([w for w in right if w['y0']>=top]))


def to_pt(b):
    return [round(b[0] / SCALE, 2), round(b[1] / SCALE, 2), round(b[2] / SCALE, 2), round(b[3] / SCALE, 2)]


# -------------------------------------------------------- page classification
QP_SIGNS = [(r'\busn\b', 2), (r'max(?:imum)?\.?\s*marks', 2), (r'\btime\s*[:.]', 1), (r'\bnote\s*[:.]', 1),
            (r'answer\s+(?:any|all)', 2), (r'\bmodule\s*[-–—:]?\s*\d', 1), (r'(?m)^\s*or\s*$', 1),
            (r'examination', 1), (r'\b(?:section|part)\s*[-–:]?\s*[a-c]\b', 1)]
KEY_SIGNS = [(r'scheme\s*(?:&|and)\s*solution', 6), (r'answer\s*key', 6), (r'marking\s*scheme', 5),
             (r'marks\s*allocated', 4), (r'\bsolutions?\b', 2), (r'\bmarks?\s+each\b', 2)]
LETTER_SIGNS = [(r'dear\s+(?:sir|madam)', 4), (r'thanking\s+you|regards', 3), (r'\bwrote\s*:', 3),
                (r'[\w.]+@[\w.]+\.\w+', 2), (r'(?m)^\s*to\s*$', 1), (r'(?m)^\s*re\s*:', 2), (r'\bvision\b|\bmission\b', 1)]
CIRC_SIGNS = [(r'\bcircular\b', 4), (r'\bnotice\b', 2), (r'\bref(?:erence)?\.?\s*no\b', 1)]


def classify_text(t):
    low = t.lower()
    def score(signs):
        return sum(w for p, w in signs if re.search(p, low))
    qp = score(QP_SIGNS)
    if re.search(r'(?m)^\s*q[.-]?\s*\d+[.)]?\s+(?:choose|select|tick)\b.*\b(?:answer|option|choice)', low):
        qp += 3
    if len(re.findall(r'\bl\s*[1-6]\b', low)) >= 3: qp += 2
    if len(re.findall(r'\bco\s*\d', low)) >= 3: qp += 1
    if len(re.findall(r'(?m)^\s*q\s*[.\-]?\s*\d{1,2}\b', low)) >= 2: qp += 2
    key = score(KEY_SIGNS)
    if len(re.findall(r'\b\d+(?:\.\d)?\s*m(?:arks?)?\b(?!\w)', low)) >= 4: key += 2
    letter = score(LETTER_SIGNS)
    circ = score(CIRC_SIGNS)
    scores = dict(question_paper=qp, answer_key=key, correspondence=letter, circular=circ)
    role, best = max(scores.items(), key=lambda kv: kv[1])
    if best < 3:
        role = 'other'
    # answer keys repeat question text; a strong key signal wins over question signals
    if key >= 5:
        role = 'answer_key'
    return role, scores


def classify_pages(texts):
    roles = []
    for i, t in enumerate(texts):
        role, sc = classify_text(t)
        if not t.strip():
            role = 'blank'
        roles.append([role, sc])
    # continuation: weak pages inherit question paper / answer key from previous page
    for i in range(1, len(roles)):
        prev = roles[i - 1][0]
        role, sc = roles[i]
        if role in ('other',) and prev in ('question_paper', 'answer_key') and sc[prev] >= 1:
            roles[i][0] = prev
        # once an answer key has started, later question-like pages without exam header stay in the key
        if prev == 'answer_key' and role == 'question_paper' and sc['answer_key'] >= 2 and not re.search(r'\busn\b', texts[i].lower()):
            roles[i][0] = 'answer_key'
    return roles


# -------------------------------------------------------- header extraction
MONTHS = r'(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)'
ORD = r'(?:first|second|third|fourth|fifth|sixth|seventh|eighth|1st|2nd|3rd|[4-8]th|[ivx]+)'


def header_fields(lines, page_h):
    """lines: list of dicts with text and y in pixel coordinates; only header region lines."""
    out = dict(university='', exam_heading='', subject='', code='', semester='', date='', duration='',
               max_marks=None, instructions=[], scheme='', usn=False)
    texts = [l['text'].strip() for l in lines]
    joined = '\n'.join(texts)
    for i, t in enumerate(texts):
        low = t.lower()
        if not out['university'] and re.search(r'universit|institute|college|academy|board of|school of', low) and not re.search(r'examination', low):
            out['university'] = t
        if re.search(r'\bscheme\b', low) and len(t) < 40 and not out['scheme']:
            out['scheme'] = t
        if not out['exam_heading'] and re.search(r'examination|semester|degree|\bexam\b|\btest\b|assessment', low) and not re.search(r'universit', low):
            out['exam_heading'] = t
            # subject: next non-meta line
            for nxt in texts[i + 1:i + 4]:
                if re.search(r'time|marks|note|usn|duration|^\W*$', nxt.lower()):
                    break
                if len(re.findall(r'[A-Za-z]', nxt)) >= 6:
                    out['subject'] = nxt.strip(' .:')
                    break
        if re.search(r'\busn\b', low):
            out['usn'] = True
        m = re.search(r'(?:time|duration)\s*[:.]?\s*([0-9½]+(?:\.\d+)?\s*(?:hrs?\.?|hours?|minutes?|mins?))', t, re.I)
        if m and not out['duration']:
            out['duration'] = m[1].strip()
        m = re.search(r'(?:max(?:imum)?\.?|total)\s*marks\s*[:.]?\s*(\d{1,3})', t, re.I)
        if m and out['max_marks'] is None:
            out['max_marks'] = int(m[1])
    m = re.search(r'\b(?!USN\b)([A-Z]{2,6}\s?-?\d{3,4}[A-Z]{0,3})\b', joined)
    if m:
        out['code'] = m[1].replace(' ', '')
    m = re.search(r'\b(' + ORD + r')\s+sem(?:ester)?\b', joined, re.I)
    if m:
        out['semester'] = m[1].title() + ' Semester'
    m = re.search(r'\b(' + MONTHS + r'[a-z]*\.?(?:\s*[/\-–]\s*' + MONTHS + r'[a-z]*)?[\s,]*\d{4})', joined, re.I) or \
        re.search(r'\b(\d{1,2}[./-]\d{1,2}[./-]\d{2,4})\b', joined)
    if m:
        out['date'] = m[1]
    # instructions: from "Note"/"Instructions" until end of header region
    ins, on = [], False
    for t in texts:
        if re.match(r'(?i)^\s*(note|instructions?)\b', t):
            on = True
            t = re.sub(r'(?i)^\s*(note|instructions?)\s*[:.\-]*\s*', '', t)
        if on and len(re.findall(r'[A-Za-z]', t)) >= 3:
            ins.append(t.strip())
    out['instructions'] = ins
    return out


def attempt_rule(instructions):
    t = ' '.join(instructions).lower()
    words = dict(one=1, two=2, three=3, four=4, five=5, six=6, seven=7, eight=8, nine=9, ten=10)
    num = r'(\d+|' + '|'.join(words) + r')'
    rule = dict(kind='', attempt=None, per_module=None, text=' '.join(instructions))
    m = re.search(r'answer\s+any\s+' + num + r'\s+(?:full\s+)?questions?', t)
    if m:
        rule['attempt'] = int(m[1]) if m[1].isdigit() else words[m[1]]
        rule['kind'] = 'any_n'
    m = re.search(num + r'\s+(?:full\s+)?questions?\s+from\s+each\s+(module|unit|section|part)', t)
    if m:
        rule['per_module'] = int(m[1]) if m[1].isdigit() else words[m[1]]
        rule['kind'] = 'per_module'
    if re.search(r'all\s+questions\s+(?:are\s+)?compulsory|answer\s+all', t):
        rule['kind'] = rule['kind'] or 'all'
    return rule


# ------------------------------------------------------- question detection
QNUM = re.compile(r'^\s*(?:Q(?:uestion)?\s*[.\-]?\s*(?:No\.?)?\s*)?(\d{1,2})\s*[.)]?\s*$', re.I)
QPREFIX = re.compile(r'^\s*Q(?:uestion)?\s*[.\-]?\s*(\d{1,2})\s*[.)]?\s*', re.I)
PART = re.compile(r'^\s*\(?([a-hA-H]|i{1,3}|iv|v|vi{0,3})\s*[.)]\s*', re.I)
PART_CELL = re.compile(r'^\s*\(?([a-hA-H]|i{1,3}|iv|v|vi{0,3})\s*[.):]?\s*$', re.I)
MODULE = re.compile(r'\b(module|unit|section|part)\s*[-–—:.]?\s*(\d{1,2}|[ivx]{1,4}|[a-e])\b', re.I)
BLOOM = re.compile(r'\b[L1I]\s*([1-6])\b')
COCODE = re.compile(r'\b[C][O0]\s*(\d{1,2}(?:\s*[,&/]\s*\d{1,2})*)\b', re.I)


def roman(x):
    r = dict(i=1, ii=2, iii=3, iv=4, v=5, vi=6, vii=7, viii=8, ix=9, x=10)
    x = x.strip().lower()
    return str(r[x]) if x in r else (str(ord(x) - 96) if len(x) == 1 and x.isalpha() and x in 'abcde' else x)


def clean_marks(t):
    t = t.strip().replace('O', '0').replace('o', '0').replace('l', '1').replace('I', '1').replace('S', '5')
    m = re.fullmatch(r'\(?\[?(\d{1,3})(?:\.\d)?\]?\)?', t)
    return int(m[1]) if m else None


def clean_bl(t):
    m = re.search(r'[L1I|]\s*([1-6])', t.replace(' ', ''))
    return 'L' + m[1] if m else ''


def clean_co(t):
    t = t.replace(' ', '').upper().replace('C0', 'CO')
    m = re.search(r'CO(\d{1,2}(?:[,&/]\d{1,2})*)', t)
    if not m:
        return ''
    nums = re.split(r'[,&/]', m[1])
    return ', '.join('CO' + n for n in nums if n)


def words_in(words, x0, y0, x1, y1):
    return [w for w in words if x0 <= (w['x0'] + w['x1']) / 2 <= x1 and y0 <= (w['y0'] + w['y1']) / 2 <= y1]


def cell_text(words):
    return ' '.join(l['text'] for l in lines_of(words)).strip()


def _col_roles(bands, words, main_cuts):
    """Assign roles to columns: q, part, text, marks, bl, co. Uses header labels when visible."""
    ncol = len(main_cuts) - 1
    widths = [main_cuts[i + 1] - main_cuts[i] for i in range(ncol)]
    text_col = int(np.argmax(widths))
    roles = {text_col: 'text'}
    # header labels such as M / Marks, L / BL / RBT, C / CO
    for b in bands[:8]:
        if len(b['cuts']) < 3:
            continue
        for a, c in zip(b['cuts'], b['cuts'][1:]):
            cx = (a + c) / 2
            j = next((k for k in range(ncol) if main_cuts[k] <= cx <= main_cuts[k + 1]), None)
            if j is None or j <= text_col or j in roles:
                continue
            t = re.sub(r'[^a-z]', '', cell_text(words_in(words, a, b['y0'], c, b['y1'])).lower())
            if t in ('m', 'marks', 'mark', 'max', 'maxmarks', 'im', 'mm'): roles[j] = 'marks'
            elif t in ('l', 'bl', 'rbt', 'bloom', 'blooms', 'level', 'klevel', 'cl'): roles[j] = 'bl'
            elif t in ('c', 'co', 'cos', 'cc', 'courseoutcome', 'courseoutcomes'): roles[j] = 'co'
    left = [i for i in range(text_col)]
    if len(left) == 1:
        roles[left[0]] = 'q'
    elif left:
        roles[left[0]] = 'q'
        for i in left[1:]:
            roles[i] = 'part'
    free = [r for r in ('marks', 'bl', 'co') if r not in roles.values()]
    for i in range(text_col + 1, ncol):
        if i not in roles and free:
            roles[i] = free.pop(0)
    return roles, text_col


MODULE_FUZZY = re.compile(r'\b(m[o0e]d[uv]?[l1i]e|unit|section|part)\s*[-–—:.]*\s*(\d{1,2}|[ivx]{1,4}|[a-e])\b', re.I)


def table_items(page, page_index, words, bands, retry=True):
    """Interpret ruled bands as question rows. Module and OR rows become markers."""
    items, markers, log = [], [], []
    if not bands:
        return items, markers, log
    count = Counter(len(b['cuts']) for b in bands)
    main_cuts = None
    for b in sorted(bands, key=lambda b: (-count[len(b['cuts'])], -len(b['cuts']))):
        if len(b['cuts']) >= 5:
            main_cuts = b['cuts']; break
    if not main_cuts:
        log.append('Page %d: ruled lines found but no consistent column structure' % (page_index + 1))
        return items, markers, log
    ncol = len(main_cuts) - 1
    role_of, text_col = _col_roles(bands, words, main_cuts)
    log.append('Page %d table columns: %s' % (page_index + 1, ', '.join(role_of.get(i, '?') for i in range(ncol))))
    tx0, tx1 = main_cuts[0], main_cuts[-1]
    for b in bands:
        full = cell_text(words_in(words, tx0 - 5, b['y0'], tx1 + 5, b['y1']))
        row_pt = to_pt((tx0, b['y0'], tx1, b['y1']))
        m = MODULE_FUZZY.search(full)
        # module heading rows: the module token dominates the text column
        text_cell = ''
        cells = {}
        cuts = b['cuts'] if len(b['cuts']) >= 2 else [tx0, tx1]
        for i in range(len(cuts) - 1):
            cx = (cuts[i] + cuts[i + 1]) / 2
            j = next((k for k in range(ncol) if main_cuts[k] - 4 <= cx <= main_cuts[k + 1] + 4), None)
            r = role_of.get(j) if j is not None else None
            if r is None:
                continue
            box = (cuts[i], b['y0'], cuts[i + 1], b['y1'])
            ws = words_in(words, *box)
            if r in cells:  # merged/extra split inside the same role: extend
                cells[r]['words'] += ws
                cells[r]['box'] = (min(cells[r]['box'][0], box[0]), box[1], max(cells[r]['box'][2], box[2]), box[3])
                cells[r]['text'] = cell_text(cells[r]['words'])
            else:
                cells[r] = dict(text=cell_text(ws), box=box, words=ws)
        text_cell = cells.get('text', {}).get('text', '') if len(b['cuts']) >= 4 else full
        if m and len(re.sub(r'[^A-Za-z]', '', text_cell)) < 22:
            markers.append(dict(type='module', value=roman(m[2]), kind='Module' if m[1].lower()[0] == 'm' else m[1].title(), text=full, page=page_index, bbox=row_pt))
            continue
        if re.fullmatch(r'\W*o\s*r\W*', full, re.I) or (re.match(r'\W*OR\b', full) and len(re.sub(r'[^A-Za-z]', '', full)) <= 5):
            markers.append(dict(type='or', page=page_index, text='OR', bbox=row_pt))
            continue
        if len(b['cuts']) < 4:
            if full:
                log.append('Page %d: unstructured band skipped: %s' % (page_index + 1, full[:60]))
            continue
        txt = text_cell.strip(' |[]{}')
        if len(re.sub(r'[^A-Za-z]', '', txt)) < 4:
            continue
        if re.match(r'(?i)^\s*(question|q\.?\s*no|questions?)\b', txt) and len(txt) < 25:
            continue
        qt = cells.get('q', {}).get('text', '')
        pt = cells.get('part', {}).get('text', '')
        mk = cells.get('marks', {}).get('text', '')
        marks = clean_marks(re.sub(r'[|\[\]{}()]', '', mk)) if mk else None
        bl = clean_bl(cells.get('bl', {}).get('text', ''))
        co = clean_co(cells.get('co', {}).get('text', ''))
        mq = re.search(r'(?<!\d)(\d{1,2})(?!\d)', qt)
        q = mq[1] if mq else None
        mp = re.search(r'\b([a-h])\b', pt.lower()) or re.search(r'([a-h])\s*[.)]', pt.lower())
        part = mp[1] if mp else ''
        if not part:
            mp = PART.match(txt)
            if mp and len(mp[1]) == 1:
                part = mp[1].lower(); txt = txt[mp.end():]
        # Stage 5 retry on narrow cells at higher resolution with restricted characters
        if retry and page is not None:
            for r, wl, psm in [('marks', '0123456789', 7), ('bl', 'L123456', 7), ('co', 'CO0123456789,', 7), ('part', 'abcdefgh.()', 10), ('q', 'Q.0123456789', 7)]:
                c = cells.get(r)
                if not c:
                    continue
                cur = {'marks': marks, 'bl': bl, 'co': co, 'part': part, 'q': q}[r]
                if cur and all(w['conf'] >= 75 for w in c['words']):
                    continue
                try:
                    t = ocr_region(page, c['box'], psm=psm, whitelist=wl)
                except Exception:
                    continue
                if r == 'marks' and clean_marks(t) is not None: marks = clean_marks(t)
                elif r == 'bl' and clean_bl(t): bl = clean_bl(t)
                elif r == 'co' and clean_co(t): co = clean_co(t)
                elif r == 'part' and not part and re.search(r'[a-h]', t): part = re.search(r'[a-h]', t)[0]
                elif r == 'q' and not q and re.search(r'\d{1,2}', t): q = re.search(r'\d{1,2}', t)[0]
        conf = float(np.mean([w['conf'] for w in cells.get('text', {}).get('words', [])] or [0]))
        items.append(dict(q=q, part=part, marks=marks, bl=bl, co=co, text=re.sub(r'\s+', ' ', txt).strip(' |'), page=page_index,
                          bbox=to_pt(cells['text']['box']) if 'text' in cells else row_pt, row_bbox=row_pt,
                          cells={k: to_pt(v['box']) for k, v in cells.items()}, confidence=round(conf, 1), method='grid'))
    return items, markers, log



def exam_artwork(page, lines):
    """Retain the original stationery, excluding editable titles, marks and question text."""
    seat = next((l for l in lines if re.search(r'\bseat\s*(?:no|number)\b', l['text'], re.I)), None)
    sig = next((l for l in lines if re.search(r'\bsignature\b', l['text'], re.I)), None)
    if not seat or not sig or sig['y0'] <= seat['y0']:
        return {}
    x0 = min(l['x0'] for l in lines) / SCALE - 6
    x1 = max(l['x1'] for l in lines) / SCALE + 5
    def crop(top, bottom):
        rect = fitz.Rect(x0, top, x1, bottom) & page.rect
        pix = page.get_pixmap(dpi=180, clip=rect)
        return dict(src='data:image/png;base64,' + base64.b64encode(pix.tobytes('png')).decode(),
                    width=pix.width, height=pix.height)
    signature_end = sig['y1']/SCALE
    borders = [d['rect'].y1 for d in page.get_drawings()
               if d['rect'].width > page.rect.width * .4 and signature_end < d['rect'].y1 < signature_end + 55]
    bottom = min(borders) + 3 if borders else signature_end + 12
    art = dict(panel=crop(seat['y0']/SCALE - 9, bottom))
    code = next((l for l in lines if re.fullmatch(r'[\w-]+-\d{6,}', l['text'].strip())), None)
    if code and code['y0'] < seat['y0']:
        art['banner'] = crop(min(l['y0'] for l in lines)/SCALE - 6, code['y1']/SCALE + 1)
        art['code'] = code['text'].strip()
    art['version'] = any(l['text'].strip().upper() == 'ENGLISH VERSION' for l in lines)
    return art


def grouped_items(page_lines, selected):
    """Parse explicit Q headings with numbered lists and whole-block or per-part choices."""
    lines = [(i, l, l['text'].strip()) for i in selected for l in page_lines[i]]
    # Some bilingual papers repeat the entire examination in English.
    start = next((k for k, (_, _, t) in enumerate(lines) if t.upper() == 'ENGLISH VERSION'), 0)
    lines = lines[start:]
    legacy = any(t.startswith('â-1.') for _, _, t in lines)
    blocks, markers, warnings = [], [], []
    part_re = re.compile(r'^\(?(\d{1,2}|[a-hA-H]|L\$?)\s*[.)]\s+(.+)')
    numbers = 'zero one two three four five six seven eight nine ten eleven twelve'.split()
    pending_or = False
    for page, ln, text in lines:
        if not text or re.match(r'^(?:P\d{4,}|RAN-\d+|\*RAN-)', text):
            continue
        box = to_pt((ln['x0'], ln['y0'], ln['x1'], ln['y1']))
        head = QPREFIX.match(text.replace('â-', 'Q-', 1) if legacy else text)
        if head:
            q = head[1]
            if any(b['q'] == q for b in blocks):
                # A repeated printed number between two consecutive headings is ambiguous.
                if not blocks or int(q) >= int(blocks[-1]['q']):
                    return None
                q = str(int(blocks[-1]['q']) + 1)
                warnings.append(f'Page {page+1}: repeated question number. Check inferred Q{q}.')
            text = text[head.end():].strip()
            blocks.append(dict(q=q, title='', total=None, rows=[], branch=1))
            pending_or = False
        if not blocks:
            continue
        b = blocks[-1]
        rows = b['rows']
        if text.upper() in ('OR', 'અથવા', 'A’HP'):
            markers.append(dict(type='or', page=page, text='OR', bbox=box))
            pending_or = True
            continue
        if re.fullmatch(r'\d{1,2}', text):
            if rows and not rows[-1]['marks']:
                rows[-1]['marks'] = int(text)
            elif not rows:
                b['total'] = int(text)
            continue
        part = part_re.match(text)
        if part and not part[1].isdigit() and rows and b.get('mcq'):
            # Choices may be printed in two columns. Keep them with their stem.
            rows[-1]['text'] += '\n' + text
            if rows[-1]['page'] == page:
                rows[-1]['bbox'][3] = box[3]
            continue
        if not part and not head:
            if rows and rows[-1]['page'] == page:
                row = rows[-1]
                if legacy and not row.get('english') and re.match(r'^[A-Z][a-z]{2,}\b', text):
                    row['text'] = ''
                    row['english'] = True
                row['text'] = (row['text'] + ' ' + text).strip()
                row['bbox'][3] = box[3]
            continue
        body = part[2] if part else text
        tail = re.search(r'\s+[\[(]?(\d{1,2})[\])]?\s*$', body)
        marks = int(tail[1]) if tail else None
        if tail:
            body = body[:tail.start()].strip()
        if not part:
            b.update(title=body, total=marks)
            b['mcq'] = bool(re.search(r'\b(choose|select|tick)\b.*\b(answer|option|choice)', body, re.I))
            continue
        key = part[1].lower()
        if not key.isdigit() and re.search(r'\bany\s+(?:\d+|one|two|three|four|five)\b', body, re.I) and marks and not pending_or and re.search(r'following|given below', body, re.I):
            if rows:
                b = dict(q=b['q'], rows=[], branch=1)
                blocks.append(b)
            b.update(section=key, title=body, total=marks)
            continue
        if legacy and key in ('l$', 'l'):
            key = 'c'
        if key.isdigit() and pending_or:
            b['branch'] += 1
        if not key.isdigit() and rows and rows[-1]['part'] == key and not pending_or:
            pending_or = True
            warnings.append(f"Q{b['q']} {key}: repeated part, verify inferred OR.")
        rows.append(dict(q=b['q'], part=key, marks=marks, text=body, page=page, bbox=box,
                         cells={}, bl='', co='', module='', method='grouped', branch=b['branch'],
                         after_or=pending_or, confidence=float(np.mean([w['conf'] for w in ln['words']]))))
        pending_or = False
    # Require strong evidence before replacing the ordinary table/line parser.
    if not blocks or any(not b['rows'] for b in blocks) or not any(
            b['total'] and b['rows'][0]['part'].isdigit() and
            (legacy or b.get('mcq') or re.search(r'\b(answer|attempt|write|any|solve)\b', b['title'], re.I)) for b in blocks):
        return None
    items, summaries = [], []
    for b in blocks:
        rows, q, total = b['rows'], 'Q' + b['q'], b['total']
        if b.get('section'):
            q += '.' + b['section']
        numeric = all(r['part'].isdigit() for r in rows)
        choice = re.search(r'\bany\s+(\w+)', b['title'], re.I)
        token = choice[1].lower() if choice else ''
        count = int(token) if token.isdigit() else numbers.index(token) if token in numbers else None
        if numeric:
            sizes = Counter(r['branch'] for r in rows)
            if choice and (not count or count > len(rows) or len(sizes) > 1):
                warnings.append(f'{q}: check the printed attempt rule and marks manually.')
                count = None
                total = None
            for i, r in enumerate(rows):
                if not legacy:
                    r['prompt_title'] = re.sub(r'(?i)\s*\(?\bany\s+\w+\)?[.:]?\s*$', '', b['title']).strip()
                if b.get('section'):
                    r['part'] = b['section'] + '.' + r['part']
                title = b['title'].lower()
                if b.get('mcq'):
                    r['qtype'] = 'MCQ'
                elif 'dialogue' in title:
                    r['qtype'] = 'Dialogue'
                elif re.search(r'short[- ]note', title):
                    r['qtype'] = 'Short note'
                elif 'as directed' in title:
                    r['qtype'] = 'Language exercise'
                n = count or sizes[r['branch']]
                if not r['marks'] and total and total % n == 0:
                    r['marks'] = total // n
                    r['inferred_marks'] = True
                option = f'{q}.{i+1}' if count else f"{q} set {r['branch']}"
                r.update(group=q, option=option, attempt=count or 1, choice_kind='any' if count else 'set')
            desc = f'any {count} of {len(rows)}' if count else (
                f'1 of {len(sizes)} sets' if len(sizes) > 1 else f'all {len(rows)}')
            summaries.append(f'{q}: {desc}' + (f' ({total} marks)' if total else ''))
        else:
            if len(rows) > 1 and all(r['after_or'] for r in rows[1:]) and len({r['part'] for r in rows}) == len(rows):
                for i, r in enumerate(rows):
                    r.update(group=q, option=f'{q}.{i+1}', attempt=1, choice_kind='set')
                summaries.append(f'{q}: 1 of {len(rows)} alternatives')
                items.extend(rows)
                continue
            for i, r in enumerate(rows):
                g = q + '.' + r['part']
                if r['after_or'] and i and not r['marks'] and rows[i-1]['part'] == r['part']:
                    r.update(marks=rows[i-1]['marks'], inferred_marks=True)
                r.update(group=g, option=f'{g}.{i+1}', attempt=1, choice_kind='part')
        items.extend(rows)
    return items, markers, warnings, summaries


def line_items(page_index, lines):
    """Borderless / unruled fallback: number + optional part + text + trailing marks / level / CO tokens."""
    items, markers = [], []
    q = None
    cur = None
    for ln in lines:
        t = ln['text'].strip()
        if not t:
            continue
        m = MODULE.search(t)
        if m and len(t) < 50 and not re.search(r'\?', t):
            markers.append(dict(type='module', value=roman(m[2]), kind=m[1].title(), text=t, page=page_index, bbox=to_pt((ln['x0'], ln['y0'], ln['x1'], ln['y1']))))
            cur = None
            continue
        if re.fullmatch(r'\W*or\W*', t, re.I):
            markers.append(dict(type='or', page=page_index, text='OR', bbox=to_pt((ln['x0'], ln['y0'], ln['x1'], ln['y1']))))
            cur = None
            continue
        rest = t
        newq = QPREFIX.match(rest) or re.match(r'^\s*(\d{1,2})\s*[.)]\s+(?=\S)', rest)
        part = ''
        if newq:
            q = newq[1]; rest = rest[newq.end():]
        mp = PART.match(rest)
        if mp and q:
            part = mp[1].lower(); rest = rest[mp.end():]
        tail = re.search(r'(?:\s+|[|])((?:\(|\[)?\d{1,2}(?:\)|\])?)\s*(?:[|\s]+([L1I]\s*[1-6]))?\s*(?:[|\s]+(C[O0]\s*\d[\d,\s]*))?\s*\|?\s*$', rest)
        if (newq or part) and q:
            marks = bl = co = None
            if tail and (tail[2] or tail[3] or re.search(r'[\[(]', tail[1] or '') or len(rest) > 25):
                marks = clean_marks(tail[1]); bl = clean_bl(tail[2] or ''); co = clean_co(tail[3] or '')
                rest = rest[:tail.start()]
            cur = dict(q=q, part=part, marks=marks, bl=bl or '', co=co or '', text=rest.strip(), page=page_index,
                       bbox=to_pt((ln['x0'], ln['y0'], ln['x1'], ln['y1'])), cells={}, confidence=float(np.mean([w['conf'] for w in ln['words']])), method='lines')
            items.append(cur)
        elif cur and q:
            if tail and cur['marks'] is None and (tail[2] or tail[3]):
                cur['marks'] = clean_marks(tail[1]); cur['bl'] = clean_bl(tail[2] or ''); cur['co'] = clean_co(tail[3] or '')
                rest = rest[:tail.start()]
            cur['text'] = (cur['text'] + ' ' + rest.strip()).strip()
            b = cur['bbox']; nb = to_pt((ln['x0'], ln['y0'], ln['x1'], ln['y1']))
            cur['bbox'] = [min(b[0], nb[0]), min(b[1], nb[1]), max(b[2], nb[2]), max(b[3], nb[3])]
    return items, markers


# ---------------------------------------------------------- USN / logo
def count_usn_boxes(bw, usn_line):
    """Count small square boxes to the right of the USN label."""
    import cv2
    if not usn_line:
        return None
    y0 = int(max(0, usn_line['y0'] - 60)); y1 = int(min(bw.shape[0], usn_line['y1'] + 60))
    x0 = int(usn_line['x0'])
    roi = 255 - bw[y0:y1, x0:]
    cnts, _ = cv2.findContours(roi, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if 30 <= w <= 160 and 40 <= h <= 160 and 0.5 < w / h < 1.6:
            boxes.append((x, y, w, h))
    # keep boxes of the dominant height, deduplicate inner/outer contours
    if not boxes:
        return None
    hs = Counter(round(b[3] / 10) for b in boxes).most_common(1)[0][0]
    xs = sorted({round(b[0] / 12) for b in boxes if round(b[3] / 10) == hs})
    n = len(xs)
    return n if 4 <= n <= 20 else None


def find_logo(page, words, region_px):
    """Return the bbox (pt) of the largest non-text graphic in the header region, or None."""
    # native images first
    try:
        infos = page.get_image_info()
    except Exception:
        infos = []
    pr = page.rect
    for info in infos:
        r = fitz.Rect(info['bbox'])
        if r.width < pr.width * 0.8 and r.y1 < pr.height * 0.3 and r.width > 25 and r.height > 25:
            return [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)]
    return None


# ------------------------------------------------------------ main driver
def analyze(path, cache_path=None, llm=None, model=None, pages_override=None):
    """Analyze a template. Returns a JSON-able dict. llm: callable(prompt)->dict for stage 6."""
    path = Path(path)
    cache = {}
    if cache_path and Path(cache_path).exists():
        try:
            cache = json.loads(Path(cache_path).read_text('utf8'))
        except Exception:
            cache = {}
    digest = hashlib.sha1(path.read_bytes()).hexdigest()
    if cache.get('_digest') != digest:
        cache = {'_digest': digest}
    log = []
    res = dict(file=path.name, kind=path.suffix.lower(), pages=[], header={}, items=[], markers=[], log=log, warnings=[], status='failed')
    if path.suffix.lower() == '.docx':
        return analyze_docx(path, res)
    doc = fitz.open(path)
    if not doc.is_pdf:
        doc = fitz.open('pdf', doc.convert_to_pdf())
    page_words, page_lines, texts, grids = [], [], [], []
    for p in doc:
        native = p.get_text().strip()
        if len(native) >= 60:
            words = native_words(p)
            method = 'native'
            grid = None
            log.append(f'Page {p.number + 1}: native text layer ({len(words)} words)')
        else:
            try:
                o = ocr_page(p, cache)
                words, grid = o['words'], o['grid']
                method = 'ocr'
                log.append('OCR passes: '+', '.join(o.get('passes',[])))
                for conflict in o.get('conflicts',[]):
                    log.append(f"Page {p.number+1}: check OCR number {conflict['primary']} vs {conflict['secondary']}")
                log.append(f'Page {p.number + 1}: OCR at {DPI} DPI, deskew {o["angle"]:.2f} deg, {len(words)} words, {len(grid["ys"])} horizontal rules')
            except Exception as err:
                words, grid, method = [], None, 'failed'
                log.append(f'Page {p.number + 1}: OCR failed: {err}')
        lines = reading_order(words,p.rect.width*SCALE)
        text = '\n'.join(l['text'] for l in lines)
        page_words.append(words); page_lines.append(lines); texts.append(text); grids.append(grid)
        res['pages'].append(dict(index=p.number, width=round(p.rect.width, 2), height=round(p.rect.height, 2), method=method,
                                 conflicts=o.get('conflicts',[]) if method=='ocr' else [],
                                 chars=len(text), conf=round(float(np.mean([w['conf'] for w in words])) if words else 0, 1)))
    if cache_path:
        Path(cache_path).write_text(json.dumps(cache), 'utf8')
    roles = classify_pages(texts)
    for pg, (role, sc) in zip(res['pages'], roles):
        pg['role'] = role; pg['scores'] = sc
    selected = pages_override if pages_override is not None else [i for i, (r, _) in enumerate(roles) if r == 'question_paper']
    if pages_override is None and not selected and any('â-1.' in t for t in texts):
        selected = [i for i, (role, _) in enumerate(roles) if role == 'other' and re.search(r'(?m)^â-\d+\.', texts[i])]
        for i in selected:
            res['pages'][i]['role'] = 'question_paper'
    for pg in res['pages']:
        pg['selected'] = pg['index'] in selected
    log.append('Page roles: ' + ', '.join(f'{i + 1}={r}' for i, (r, _) in enumerate(roles)))
    if not selected:
        res['warnings'].append('No page looks like a question paper. Select the question paper pages manually.')
        res['status'] = 'needs_review'
        return res
    # header from first selected page: everything above the first question/table row
    first = selected[0]
    res['rule_lines'] = [dict(page=i+1,text=l['text'].strip()) for i in selected for l in page_lines[i]
                         if re.search(r'(?i)\b(any|compulsory|answer all|attempt|section|choose|part)\b|^OR$',l['text'])][:80]
    p0 = doc[first]
    items, markers = [], []
    grouped = grouped_items(page_lines, selected)
    if grouped:
        items, markers, warnings, summaries = grouped
        res['warnings'].extend(warnings)
        res['warnings'].append('Check inferred marks and choices against the printed paper before confirming.')
        log.extend(summaries)
    for i in ([] if grouped else selected):
        p = doc[i]
        words = page_words[i]
        got = []
        if grids[i] and len(grids[i]['ys']) >= 4:
            bands = grid_rows(grids[i])
            got, mk, lg = table_items(p, i, words, bands)
            log.extend(lg)
            markers.extend(mk)
        elif res['pages'][i]['method'] == 'native':
            got, mk = native_table_items(p, i, words, log)
            markers.extend(mk)
        if not got:
            got, mk = line_items(i, page_lines[i])
            if got:
                log.append(f'Page {i + 1}: {len(got)} parts found from text lines (borderless layout)')
            markers.extend(mk)
        items.extend(got)
    # header region
    top_px = None
    first_items = [it for it in items if it['page'] == first]
    first_marks = [m for m in markers if m['page'] == first]
    ys = [it['row_bbox'][1] if 'row_bbox' in it else it['bbox'][1] for it in first_items] + [m['bbox'][1] for m in first_marks]
    top_pt = min(ys) if ys else p0.rect.height * 0.3
    head_lines = [l for l in page_lines[first] if l['y1'] / SCALE <= top_pt + 2]
    if grouped:
        heading = next((l for l in head_lines if QPREFIX.match(l['text']) or re.match(r'^â-\d+\.', l['text'])), None)
        if heading:
            head_lines = [l for l in head_lines if l['y0'] < heading['y0']]
    hdr = header_fields(head_lines, p0.rect.height)
    res['artwork'] = exam_artwork(p0, head_lines)
    if grouped and first > 0 and not hdr['max_marks'] and pages_override is None:
        cover = [l for l in page_lines[0] if not re.match(r'^â-\d+\.', l['text'])]
        hdr = header_fields(cover, doc[0].rect.height)
        res['artwork'] = exam_artwork(doc[0], cover)
    if res['artwork'].get('code'):
        hdr['code'] = res['artwork']['code']
    if grids[first] is not None:
        usn_line = next((l for l in head_lines if re.search(r'\bUSN\b', l['text'], re.I)), None)
        try:
            gray = render_gray(p0); gray, _ = deskew(gray); _, bw = preprocess(gray)
            hdr['usn_boxes'] = count_usn_boxes(bw, usn_line)
        except Exception:
            hdr['usn_boxes'] = None
    else:
        hdr['usn_boxes'] = None
    hdr['logo'] = find_logo(p0, page_words[first], None)
    if hdr['logo']:
        hdr['logo_page'] = first
    hdr['header_bbox'] = [0, 0, round(p0.rect.width, 1), round(top_pt, 1)]
    # footer / page numbers
    foot = []
    for i in selected:
        h = doc[i].rect.height
        for l in page_lines[i]:
            if l['y0'] / SCALE > h * 0.9 and l['text'].strip():
                foot.append(dict(page=i, text=l['text'].strip(), bbox=to_pt((l['x0'], l['y0'], l['x1'], l['y1']))))
    hdr['footer_lines'] = foot
    hdr['page_numbering'] = next((re.sub(r'[*\s]+', ' ', f['text']).strip() for f in foot if re.search(r'\d+\s*(?:of|/)\s*\d+', f['text'])), '')
    rule = attempt_rule(hdr['instructions'])
    if grouped:
        rule.update(kind='custom', text=' · '.join(summaries))
    hdr['rule'] = rule
    # Stage 6: LLM fills missing header fields from the header text only
    missing = [k for k in ('university', 'exam_heading', 'subject', 'code', 'duration') if not hdr.get(k)]
    if llm and missing:
        try:
            ans = llm('Extract examination header fields from this OCR text of a question paper header. '
                      'Return JSON with keys university, exam_heading, subject, code, semester, date, duration, max_marks. '
                      'Use empty strings when absent. Do not invent values.\n\n' + '\n'.join(l['text'] for l in head_lines)[:2500])
            for k in missing:
                v = ans.get(k)
                if isinstance(v, str) and v.strip() and v.strip().lower() in '\n'.join(l['text'] for l in head_lines).lower():
                    hdr[k] = v.strip(); hdr.setdefault('llm_fields', []).append(k)
            log.append('Stage 6 LLM header interpretation filled: ' + ', '.join(hdr.get('llm_fields', [])) if hdr.get('llm_fields') else 'Stage 6 LLM found no verifiable header fields')
        except Exception as err:
            log.append('Stage 6 LLM interpretation skipped: ' + str(err)[:200])
    res['header'] = hdr
    sections = [(i, line['y0']/SCALE, line['text'].strip()) for i in selected for line in page_lines[i]
                if re.fullmatch(r'(?i)(section|part)\s*[-–:]?\s*(?:[A-H]|\d+|[IVX]+)\s*[:.)]?',line['text'].strip())]
    # assign modules by position in reading order
    seq = sorted([('m', m) for m in markers] + [('i', it) for it in items],
                 key=lambda x: (x[1]['page'], x[1].get('row_bbox', x[1]['bbox'])[1]))
    module = ''
    boundary = False   # a module heading or OR row was just seen
    out = []
    last_q = 0
    for kind, x in seq:
        if kind == 'm':
            if x['type'] == 'module':
                module = x['value']
            boundary = True
            if x['type'] == 'or':
                x['after_q'] = str(last_q)
            continue
        x['module'] = module
        section = next((name for pg,y,name in reversed(sections) if (pg,y)<(x['page'],x['bbox'][1])), '')
        if section:
            x['section']=section
        for pattern,kind_name in [(r'\bviva\b','Viva'),(r'^observations?\b','Observation'),
                                  (r'^results?\b','Result'),(r'^(perform|demonstrate|experiment)\b','Practical task'),
                                  (r'\btrue (?:or|/) false\b','True or false'),(r'^match the\b','Matching'),
                                  (r'^derive\b','Derivation'),(r'^write an essay\b','Essay')]:
            if re.search(pattern,x.get('text',''),re.I):
                x.setdefault('qtype',kind_name)
                break
        if grouped:
            out.append(x)
            last_q = int(x['q'])
            continue
        if x['q'] and x['q'].isdigit():
            n = int(x['q'])
            # OCR digit confusions (Q.1 read as 11, Q.4 read as 1) are corrected by sequence when implausible
            if last_q and not (n == last_q or n == last_q + 1) and boundary is False:
                x['q_read'] = x['q']; x['q'] = str(last_q); x['inferred'] = True
            elif last_q and boundary and n != last_q + 1:
                x['q_read'] = x['q']; x['q'] = str(last_q + 1); x['inferred'] = True
        else:
            if not out or boundary or x['part'] == 'a':
                x['q'] = str(last_q + 1)
                x['inferred'] = True
            else:
                x['q'] = str(last_q)
        if boundary and out and out[-1]['q'] != x['q']:
            x['after_or'] = any(m['type'] == 'or' and m.get('after_q') == out[-1]['q'] for m in markers)
        boundary = False
        last_q = int(x['q'])
        out.append(x)
    # parts: label missing parts sequentially within each question
    # Parts: a missing or repeated letter inside one question is an OCR error, so continue the sequence.
    seen_parts = defaultdict(list)
    sizes = Counter(x['q'] for x in out)
    for x in out:
        seen = seen_parts[x['q']]
        if not grouped and sizes[x['q']] > 1 and (not x['part'] or x['part'] in seen or (seen and x['part'] < max(seen))):
            if x['part']:
                x['part_read'] = x['part']
            x['part'] = chr(ord(max(seen)) + 1) if seen else 'a'
            x['part_inferred'] = True
        if x['part']:
            seen.append(x['part'])
        x['label'] = 'Q' + x['q'] + (' ' + x['part'] if x['part'] else '')
        x['figure'] = bool(re.search(r'(?i)following (?:figure|graph|diagram|data)|given (?:figure|graph)|shown (?:below|in fig)|fig\.?\s*\d', x['text']))
    res['items'] = out
    res['markers'] = markers
    res['structure'] = structure(out, markers, hdr)
    res['status'] = 'detected' if out else 'needs_review'
    if grouped:
        totals = res['structure']['question_totals']
        if hdr['max_marks'] and all(totals.values()) and sum(totals.values()) != hdr['max_marks']:
            res['warnings'].append(f"Original template: question totals add up to {sum(totals.values())} marks, but the header says {hdr['max_marks']}. Check the Pattern step before generating.")
            res['status'] = 'needs_review'
    if not out:
        res['warnings'].append('No question rows recognized on the selected pages. Use manual regions or retry OCR.')
    missing_marks = [x['label'] for x in out if x['marks'] is None]
    if missing_marks:
        res['warnings'].append('Marks not read for ' + ', '.join(missing_marks) + '. Enter them manually.')
        res['status'] = 'needs_review'
    return res


def native_table_items(p, i, words, log):
    """Digital PDFs: PyMuPDF table finder, pdfplumber fallback, converted to bands."""
    bands = []
    try:
        tabs = p.find_tables().tables
    except Exception:
        tabs = []
    if not tabs:
        try:
            import pdfplumber
            with pdfplumber.open(p.parent.name) as pl:
                pass
        except Exception:
            pass
    for t in tabs:
        for r in t.rows:
            cells = [c for c in r.cells if c]
            if not cells:
                continue
            xs = sorted({round(c[0] * SCALE) for c in cells} | {round(c[2] * SCALE) for c in cells})
            bands.append(dict(y0=r.bbox[1] * SCALE, y1=r.bbox[3] * SCALE, cuts=xs))
    if not bands:
        return [], []
    log.append(f'Page {i + 1}: {len(bands)} table rows from PyMuPDF')
    items, markers, lg = table_items(None, i, words, bands, retry=False)
    log.extend(lg)
    return items, markers


def plumber_bands(path, index):
    try:
        import pdfplumber
        with pdfplumber.open(str(path)) as pdf:
            page = pdf.pages[index]
            bands = []
            for t in page.find_tables():
                for row in t.rows:
                    cells = [c for c in row.cells if c]
                    xs = sorted({round(c[0] * SCALE) for c in cells} | {round(c[2] * SCALE) for c in cells})
                    bands.append(dict(y0=row.bbox[1] * SCALE, y1=row.bbox[3] * SCALE, cuts=xs))
            return bands
    except Exception:
        return []


def structure(items, markers, hdr):
    by_q = defaultdict(list)
    for it in items:
        by_q[it['q']].append(it)
    modules = []
    for it in items:
        if it['module'] and it['module'] not in modules:
            modules.append(it['module'])
    per_q = {('Q' + q): [x['marks'] for x in xs] for q, xs in by_q.items()}
    totals = {k: (sum(v) if all(isinstance(m, int) for m in v) else None) for k, v in per_q.items()}
    if items and items[0].get('choice_kind'):
        from marks import attempted
        for q, rows in by_q.items():
            if totals['Q' + q] is not None:
                totals['Q' + q] = attempted(dict(rows=rows, attempts={r['group']: r['attempt'] for r in rows}))
    return dict(modules=modules, questions=len(by_q), parts=len(items), per_question=per_q, question_totals=totals,
                printed_total=hdr.get('max_marks'), or_count=sum(1 for m in markers if m['type'] == 'or'), rule=hdr.get('rule', {}))


def analyze_docx(path, res):
    from docx import Document
    d = Document(path)
    log = res['log']
    paras = [p.text for p in d.paragraphs]
    items, markers = [], []
    q = None
    for ti, t in enumerate(d.tables):
        # header row roles
        hdr_roles = {}
        for ri, row in enumerate(t.rows):
            cells = []
            seen = set()
            for c in row.cells:
                if c._tc in seen:
                    continue
                seen.add(c._tc); cells.append(c.text.strip())
            low = [c.lower() for c in cells]
            if not hdr_roles and any(re.fullmatch(r'm|marks?', c) for c in low):
                for i, c in enumerate(low):
                    if re.fullmatch(r'm|marks?', c): hdr_roles[i] = 'marks'
                    elif re.fullmatch(r'l|bl|rbt|level', c): hdr_roles[i] = 'bl'
                    elif re.fullmatch(r'c|co|cos?', c): hdr_roles[i] = 'co'
                continue
            full = ' '.join(cells)
            if len(cells) <= 2:
                m = MODULE.search(full)
                if m and len(full) < 60:
                    markers.append(dict(type='module', value=roman(m[2]), kind=m[1].title(), text=full, page=0, bbox=[0, ri, 0, ri], order=(ti, ri)))
                    continue
                if re.fullmatch(r'\W*or\W*', full, re.I):
                    markers.append(dict(type='or', page=0, text='OR', bbox=[0, ri, 0, ri], order=(ti, ri)))
                    continue
            if len(cells) < 3:
                continue
            text_i = max(range(len(cells)), key=lambda i: len(cells[i]))
            mq = re.search(r'(\d{1,2})', cells[0]) if text_i > 0 else None
            if mq:
                q = mq[1]
            part = ''
            if text_i >= 2:
                mp = re.search(r'([a-h]|i{1,3}|iv|v)\b', cells[text_i - 1], re.I)
                part = mp[1].lower() if mp else ''
            marks = bl = co = None
            for i in range(text_i + 1, len(cells)):
                r = hdr_roles.get(i)
                v = cells[i]
                if (r == 'marks' or (r is None and marks is None)) and clean_marks(v) is not None: marks = clean_marks(v)
                elif (r == 'bl' or r is None) and clean_bl(v): bl = clean_bl(v)
                elif (r == 'co' or r is None) and clean_co(v): co = clean_co(v)
            if q and len(cells[text_i]) > 3:
                items.append(dict(q=q, part=part, marks=marks, bl=bl or '', co=co or '', text=cells[text_i], page=0, bbox=[0, ri, 0, ri],
                                  cells={}, confidence=99.0, method='docx', order=(ti, ri)))
    seq = sorted([('m', m) for m in markers] + [('i', it) for it in items], key=lambda x: x[1]['order'])
    module = ''; or_next = False; out = []
    for kind, x in seq:
        if kind == 'm':
            if x['type'] == 'module': module = x['value']
            else: or_next = True
            continue
        x['module'] = module
        if or_next: x['after_or'] = True; or_next = False
        out.append(x)
    for x in out:
        n = sum(1 for y in out if y['q'] == x['q'])
        x['label'] = 'Q' + x['q'] + (' ' + x['part'] if x['part'] else '')
        x['figure'] = False
    head = [dict(text=t) for t in paras if t.strip()][:30]
    hdr = header_fields(head, 0)
    hdr['usn_boxes'] = None; hdr['logo'] = None; hdr['footer_lines'] = []; hdr['page_numbering'] = ''
    hdr['rule'] = attempt_rule(hdr['instructions'])
    res['header'] = hdr
    res['pages'] = [dict(index=0, width=595, height=842, method='docx', role='question_paper', selected=True, chars=sum(map(len, paras)), conf=99)]
    res['items'] = out; res['markers'] = markers
    res['structure'] = structure(out, markers, hdr)
    res['status'] = 'detected' if out else 'needs_review'
    log.append(f'DOCX: {len(d.tables)} tables, {len(out)} question parts')
    if not out:
        res['warnings'].append('No question table recognized in the Word file. Define the structure manually or use {{Q1a|1|8|L2}} placeholders.')
    return res


def page_png(path, index, dpi=110, boxes=None):
    """Render an original page as PNG, optionally outlining boxes [(bbox, colour)]."""
    doc = fitz.open(path)
    if not doc.is_pdf:
        doc = fitz.open('pdf', doc.convert_to_pdf())
    p = doc[index]
    if boxes:
        for b, col in boxes:
            r = fitz.Rect(b)
            p.draw_rect(r, color=col, width=1.2)
    return p.get_pixmap(dpi=dpi).tobytes('png'), len(doc)


def crop_png(path, index, bbox, dpi=200):
    doc = fitz.open(path)
    if not doc.is_pdf:
        doc = fitz.open('pdf', doc.convert_to_pdf())
    return doc[index].get_pixmap(dpi=dpi, clip=fitz.Rect(bbox)).tobytes('png')


def region_text(path, index, bbox, cache_path=None):
    """Manual region definition: OCR (or native text) of a user-drawn box in pt."""
    doc = fitz.open(path)
    if not doc.is_pdf:
        doc = fitz.open('pdf', doc.convert_to_pdf())
    p = doc[index]
    t = p.get_text(clip=fitz.Rect(bbox)).strip()
    if len(t) > 3:
        return t
    x0, y0, x1, y1 = bbox
    return ocr_region(p, (x0 * SCALE, y0 * SCALE, x1 * SCALE, y1 * SCALE), psm=6, scale=1.0)
