"""Word (.docx) export of the question paper, answer key, marking scheme, outcome mapping and references."""
import base64, io, re
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Mm, Cm

import marks as markcalc
import languages


def _border(table):
    tbl = table._tbl
    pr = tbl.tblPr
    b = OxmlElement('w:tblBorders')
    for e in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        el = OxmlElement('w:' + e)
        el.set(qn('w:val'), 'single'); el.set(qn('w:sz'), '6'); el.set(qn('w:color'), '000000')
        b.append(el)
    pr.append(b)


def _para(doc_or_cell, text='', bold=False, size=None, align=None, italic=False):
    p = doc_or_cell.add_paragraph()
    r = p.add_run(text)
    r.bold = bold; r.italic = italic
    if size:
        r.font.size = Pt(size)
    if align:
        p.alignment = align
    p.paragraph_format.space_after = Pt(2)
    return p


def _image(run, data_url, width_mm):
    m = re.match(r'data:image/(png|jpeg);base64,(.+)', data_url or '')
    if not m:
        return False
    run.add_picture(io.BytesIO(base64.b64decode(m[2])), width=Mm(width_mm))
    return True


ALIGN = dict(left=WD_ALIGN_PARAGRAPH.LEFT, center=WD_ALIGN_PARAGRAPH.CENTER, right=WD_ALIGN_PARAGRAPH.RIGHT)


def usn_boxes(container, layout, width, label=None):
    count = min(20, int(layout.get('usn_boxes') or 0))
    if not layout.get('show_usn') or count < 1:
        return
    if label is None:
        label = container.add_paragraph()
    label.add_run(layout.get('id_label','USN')).bold = True
    label.paragraph_format.keep_with_next = True
    label.paragraph_format.space_after = Pt(1)
    box = container.add_table(rows=1, cols=count)
    box.autofit = False
    box.rows[0].height = Mm(6)
    _border(box)
    cell_width = Mm(min(6, width / count))
    for column, cell in zip(box.columns, box.rows[0].cells):
        column.width = cell.width = cell_width


def identity(doc,s):
    layout=s['layout']
    allowed=['Seat','Roll','Registration']
    for name in dict.fromkeys((layout.get('identity_order') or [])+allowed):
        if name not in allowed:
            continue
        key=name.lower()
        if layout.get(key):
            usn_boxes(doc,dict(show_usn=True,usn_boxes=key_count(layout[key]),id_label=key.title()+' No.'),160)
    for key,name in [('student_sign','Student'),('invigilator','Invigilator')]:
        if layout.get(key):
            _para(doc,name+' signature ____________________')
    if s.get('other_sets'):
        _para(doc,'Set '+s.get('active_set','A'),True)


def key_count(value):
    return max(0,min(20,int(float(value or 0))))


def header(doc, s, view='paper'):
    p, L = s['paper'], s['layout']
    al = ALIGN.get(L.get('align', 'center'), WD_ALIGN_PARAGRAPH.CENTER)
    if L.get('logo'):
        para = doc.add_paragraph(); para.alignment = ALIGN.get(L.get('logo_align'),WD_ALIGN_PARAGRAPH.CENTER)
        _image(para.add_run(), L['logo'], max(8,min(80,float(L.get('logo_width') or 30))))
    identity(doc,s)
    if p.get('college'):
        _para(doc,p['college'],True,12,al)
    t = doc.add_table(rows=1, cols=2)
    left, right = t.rows[0].cells
    usn_boxes(left, L, 105 - float(L.get('margin_mm') or 15), left.paragraphs[0])
    rp = right.paragraphs[0]; rp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    rp.add_run(p.get('code', '')).bold = True
    if p.get('university'):
        _para(doc, p['university'], True, 14, al)
    if p.get('heading'):
        _para(doc, p['heading'], True, 12, al)
    if p.get('subject'):
        _para(doc, p['subject'], True, 13, al)
    meta = ' / '.join(x for x in [p.get('semester', ''), p.get('date', '')] if x and x not in (p.get('heading') or ''))
    if meta:
        _para(doc, meta, False, 10, al)
    tm = doc.add_table(rows=1, cols=2)
    tm.rows[0].cells[0].paragraphs[0].add_run('Time: ' + (p.get('duration') or '')).bold = True
    rr = tm.rows[0].cells[1].paragraphs[0]; rr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    rr.add_run('Max. Marks: ' + str(p.get('max_marks') or '')).bold = True
    if p.get('version_label'):
        _para(doc,p['version_label'],True,11,al)
    if p.get('instructions'):
        text = languages.display(p, 'instructions', p) if view == 'paper' or view=='key' and p.get('translate_key') else p['instructions']
        _para(doc, 'Note: ' + text, False, 10, None, True)


def question_table(doc, s, view):
    cols = s['layout'].get('columns') or dict(m='M', l='L', c='C')
    rows = s['rows']
    paper = s['paper'] if view == 'paper' or s['paper'].get('translate_key') else {}
    code = languages.target(paper)
    layout=s['layout']
    fields=[k for k in ('marks','bl','co') if not layout.get('hide_'+k)]
    fields.extend(k for k in ('po','pso') if layout.get('show_'+k))
    t = doc.add_table(rows=1, cols=3+len(fields))
    _border(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    widths = [Cm(1.3), Cm(.8), Cm(15.9-1.4*len(fields))]+[Cm(1.4)]*len(fields)
    names=dict(marks=cols.get('m','M'),bl=cols.get('l','L'),co=cols.get('c','C'),po='PO',pso='PSO')
    hdr = ['Q.No', '', 'Question' if view == 'paper' else 'Question and model answer']+[names[k] for k in fields]
    for c, h, w in zip(t.rows[0].cells, hdr, widths):
        c.text = h; c.width = w
        c.paragraphs[0].runs[0].bold = True
    prev_mod, prev_q, prev_group = None, None, None
    options = markcalc.options(rows)
    prev_section = None
    for r in rows:
        for field,changed in [('section',prev_section!=r.get('section')),('prompt_title',prev_group!=r.get('group'))]:
            if changed and r.get(field):
                row=t.add_row().cells
                row[0].merge(row[-1]).text=languages.display(r,field,paper)
        prev_section=r.get('section')
        if r.get('choice_kind') in ('any', 'set') and r['group'] != prev_group:
            size = len(options[r['group']])
            if size > 1:
                n = s['attempts'][r['group']]
                sets = r['choice_kind'] == 'set' and any(len(xs) > 1 for xs in options[r['group']].values())
                en = f"Answer {n} of {size} {'complete sets' if sets else 'questions'}"
                gu = f"{size} {'સેટ' if sets else 'પ્રશ્નો'}માંથી {n}ના જવાબ આપો"
                hi = f"{size} {'सेट' if sets else 'प्रश्नों'} में से {n} के उत्तर दें"
                title = {'gu': gu, 'hi': hi}.get(code, en)
                if paper.get('language', '').endswith('-en'):
                    title += ' / ' + en
                row = t.add_row().cells
                row[0].merge(row[-1]).text = f"{r['group']} · {title}"
        if not r.get('choice_kind') and not r.get('module_inferred') and r.get('module') and r['module'] != prev_mod:
            row = t.add_row().cells
            m = row[0].merge(row[-1]); m.text = 'Module - ' + r['module']
            m.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER; m.paragraphs[0].runs[0].bold = True
        elif r.get('after_or') and (r.get('choice_kind') or r['q'] != prev_q):
            row = t.add_row().cells
            m = row[0].merge(row[-1]); m.text = 'OR'
            if code:
                m.text = languages.LANGUAGES[code][-1] + (' / OR' if paper['language'].endswith('-en') else '')
            m.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER; m.paragraphs[0].runs[0].bold = True
        cells = t.add_row().cells
        cells[0].text = (layout.get('prefix','Q.') + r['q']) if r['q'] != prev_q else ''
        cells[1].text = (r.get('part') or '') + ('.' if r.get('part') else '')
        cells[2].text = languages.display(r, 'question', paper) or '[Question pending]'
        if r.get('formula'):
            _para(cells[2], r['formula'], italic=True, size=10)
        if r.get('image'):
            _image(cells[2].add_paragraph().add_run(), r['image'], 70)
        if view == 'key' and r.get('steps'):
            for k, st in enumerate(r['steps']):
                if r.get('qtype')=='MCQ' and st.get('explanation'):
                    _para(cells[2], 'Correct answer: '+languages.display(st,'answer',paper)+f'  [{st["marks"]}]', size=10)
                    _para(cells[2], st['explanation'], size=10)
                else:
                    _para(cells[2], f'{k + 1}. {languages.display(st,"answer",paper)}  [{st["marks"]}]', size=10)
                if st.get('source'):
                    _para(cells[2], 'Source · '+st['source'].split(' · ')[0], size=8, italic=True)
            figure=r.get('answerDiagram')
            if figure and _image(cells[2].add_paragraph().add_run(),figure['image'],figure.get('width',70)):
                _para(cells[2],figure.get('caption',''),size=8,italic=True)
        for cell,key in zip(cells[3:],fields):
            cell.text = ', '.join(x['code'] for x in r.get('po',[]) if x['code'].startswith(key.upper())) if key in ('po','pso') else str(r.get(key,''))
        for c, w in zip(cells, widths):
            c.width = w
        prev_mod, prev_q, prev_group = r.get('module'), r['q'], r.get('group')


def exam_sheet(doc, s, width):
    from docx.enum.text import WD_TAB_ALIGNMENT
    paper, layout = s['paper'], s['layout']
    art = s.get('template', {}).get('artwork', {})
    center = ALIGN.get(layout.get('align'),WD_ALIGN_PARAGRAPH.CENTER)
    def picture(src):
        _image(doc.add_paragraph().add_run(), src, width)
    def line(left, right='', bold=False):
        p = doc.add_paragraph()
        p.paragraph_format.tab_stops.add_tab_stop(Mm(width - 1), WD_TAB_ALIGNMENT.RIGHT)
        p.add_run(left).bold = bold
        if right:
            p.add_run('\t' + str(right)).bold = True
        return p
    if layout.get('paper_style')!='traditional' and art.get('banner') and art['code'] == paper.get('code') and layout.get('use_banner', True):
        picture(art['banner']['src'])
    elif paper.get('code'):
        _para(doc, paper['code'], True, 12, center)
    if layout.get('logo'):
        para=doc.add_paragraph()
        para.alignment=ALIGN.get(layout.get('logo_align'),WD_ALIGN_PARAGRAPH.CENTER)
        _image(para.add_run(), layout['logo'], max(8,min(80,float(layout.get('logo_width') or 30))))
    for key in ('university', 'college', 'heading', 'subject','semester','date'):
        if key=='semester' and paper.get(key) and paper[key] in (paper.get('heading') or ''):
            continue
        if paper.get(key):
            _para(doc, paper[key], True, 12, center)
    usn_boxes(doc, layout, width)
    identity(doc,s)
    line('Time: ' + paper['duration'] if paper.get('duration') else '', 'Total Marks: ' + str(paper.get('max_marks') or ''), True)
    panel = layout.get('custom_panel') or art.get('panel')
    if layout.get('paper_style')!='traditional' and panel and layout.get('use_panel', True):
        picture(panel['src'])
    if paper.get('instructions'):
        _para(doc, languages.display(paper, 'instructions', paper))
    code = languages.target(paper)
    if paper.get('version_label'):
        _para(doc,paper['version_label'],True,11,center)
    elif paper.get('version_label') is None and art.get('version') and not code:
        _para(doc, 'ENGLISH VERSION', True, 11, center)
    totals = {g['group']: g for g in markcalc.audit(s)['groups']}
    prev = {}
    for r in s['rows']:
        if prev and r.get('page_break'):
            doc.add_page_break()
        if r.get('section') and r.get('section')!=prev.get('section'):
            _para(doc,languages.display(r,'section',paper),True,12,center)
        q = layout.get('prefix','Q-') + r['q'] + '.   ' if prev.get('q') != r['q'] else ''
        if r.get('after_or'):
            text = languages.LANGUAGES[code][-1] if code else 'OR'
            if paper.get('language', '').endswith('-en'):
                text += ' / OR'
            _para(doc, text, True, 11, center).paragraph_format.keep_with_next = True
        title = languages.display(r,'prompt_title',paper) if r.get('prompt_title') and prev.get('group')!=r.get('group') else ''
        if r.get('choice_kind') == 'any':
            group = totals[r['group']]
            n, size = group['attempt'], len(group['options'])
            en = f'Answer {n} of {size} questions'
            text = {'gu': f'{size} પ્રશ્નોમાંથી {n}ના જવાબ આપો', 'hi': f'{size} प्रश्नों में से {n} के उत्तर दें'}.get(code, en)
            if paper.get('language', '').endswith('-en'):
                text += ' / ' + en
            title = (title + '  ' + text).strip()
        if title and r.get('group') and prev.get('group') != r['group']:
            line(q + title, '' if layout.get('hide_marks') else totals[r['group']]['counted'], True).paragraph_format.keep_with_next = True
            q = ''
        part = r['part'] + ')  ' if r.get('part') else ''
        question = languages.display(r, 'question', paper) or '[Question pending]'
        line(q + part + question, '' if layout.get('hide_marks') or title or r.get('prompt_title') else r['marks'])
        if r.get('formula'):
            _para(doc, r['formula'], italic=True)
        if r.get('image'):
            _image(doc.add_paragraph().add_run(), r['image'], 70)
        prev = r


def build(s, view='paper'):
    doc = Document()
    if s.get('draft_export'):
        doc.sections[0].header.paragraphs[0].add_run('DRAFT — faculty review').bold=True
    L = s['layout']
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    m = Mm(float(L.get('margin_mm') or 15))
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = m
    st = doc.styles['Normal']
    st.font.name = L.get('font_family') or 'Times New Roman'
    st.element.rPr.rFonts.set(qn('w:eastAsia'), st.font.name)
    st.font.size = Pt(float(L.get('font_size') or 12))
    if L.get('spacing'):
        st.paragraph_format.line_spacing=max(1.,min(3.,float(L['spacing'])))
    if view == 'paper' and languages.target(s['paper']):
        st.element.rPr.rFonts.set(qn('w:cs'), 'Nirmala UI')
    default_exam = s.get('template', {}).get('artwork', {}).get('panel') or any(r.get('choice_kind') for r in s['rows'])
    exam = view == 'paper' and L.get('paper_style', 'exam' if default_exam else 'table') != 'table'
    if not exam:
        header(doc, s, view)
    if exam:
        exam_sheet(doc, s, 210 - 2 * float(L.get('margin_mm') or 15))
    elif view in ('paper', 'key'):
        if view == 'key':
            _para(doc, 'ANSWER KEY - FACULTY ONLY', True, 12, WD_ALIGN_PARAGRAPH.CENTER)
        question_table(doc, s, view)
    elif view == 'scheme':
        _para(doc, 'MARKING SCHEME - FACULTY ONLY', True, 12, WD_ALIGN_PARAGRAPH.CENTER)
        for r in s['rows']:
            _para(doc, f"{r['label']}  (Module {r['module']}, {r['marks']} marks, {r.get('bl', '')}, {r.get('co', '')})", True, 11)
            _para(doc, r.get('question') or '[Question pending]', size=10)
            t = doc.add_table(rows=1, cols=4); _border(t)
            for c, h in zip(t.rows[0].cells, ['Step', 'Expected answer', 'Formula', 'Marks']):
                c.text = h
            for k, x in enumerate(r.get('steps', [])):
                c = t.add_row().cells
                c[0].text = str(k + 1); c[1].text = x['answer']; c[2].text = x.get('formula', ''); c[3].text = str(x['marks'])
            c = t.add_row().cells
            c[1].text = 'Total'; c[3].text = str(sum(x['marks'] for x in r.get('steps', [])))
    elif view == 'mapping':
        _para(doc, 'COURSE OUTCOMES', True, 12)
        for x in s.get('catalog', {}).get('statements', []):
            _para(doc, f"{x['code']}: {x['text']}", size=10)
        mt = next((t for t in s.get('catalog', {}).get('tables', []) if t['type'] == 'mapping' and not t['duplicate']), None)
        if mt:
            _para(doc, 'CO-PO-PSO MAPPING' + ('' if s.get('approved') else ' (NOT APPROVED)'), True, 12)
            t = doc.add_table(rows=1, cols=len(mt['columns']) + 1); _border(t)
            for c, h in zip(t.rows[0].cells, ['CO'] + mt['columns']):
                c.text = h
            for r in mt['rows']:
                c = t.add_row().cells
                c[0].text = r['co']
                for j, col in enumerate(mt['columns']):
                    c[j + 1].text = r['values'].get(col, '') or '-'
        _para(doc, 'QUESTION TO OUTCOME MAPPING', True, 12)
        t = doc.add_table(rows=1, cols=5); _border(t)
        for c, h in zip(t.rows[0].cells, ['Question', 'Marks', 'Bloom', 'CO', 'PO / PSO']):
            c.text = h
        for r in s['rows']:
            c = t.add_row().cells
            c[0].text = r['label']; c[1].text = str(r['marks']); c[2].text = r.get('bl', ''); c[3].text = r.get('co', '')
            c[4].text = ', '.join(f"{x['code']}({x['strength']})" for x in r.get('po', []))
    elif view == 'refs':
        _para(doc, 'SOURCE REFERENCES - FACULTY ONLY', True, 12)
        for r in s['rows']:
            _para(doc, r['label'] + '  ' + (r.get('topic') or ''), True, 11)
            for src, txt in r.get('refs', [])[:3]:
                _para(doc, src, True, 9)
                _para(doc, txt[:1200], size=9)
    foot = L.get('footer') or ''
    if foot or L.get('page_numbering') or L.get('continuation'):
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if L.get('continuation'):
            def marker(kind):
                node=OxmlElement('w:fldChar')
                node.set(qn('w:fldCharType'),kind)
                fp.add_run()._r.append(node)
            def instruction(text):
                node=OxmlElement('w:instrText')
                node.set(qn('xml:space'),'preserve')
                node.text=text
                fp.add_run()._r.append(node)
            marker('begin')
            instruction(' IF ')
            _field(fp,'PAGE')
            instruction(' < ')
            _field(fp,'NUMPAGES')
            instruction(' "'+L['continuation'].replace('"','”')+'  " "" ')
            marker('end')
        fp.add_run(foot + ('   ' if foot else ''))
        if L.get('page_numbering'):
            _page_field(fp, L['page_numbering'])
    total = markcalc.attempted(s)
    b = io.BytesIO(); doc.save(b)
    return b.getvalue()


def _page_field(p, pattern):
    parts = re.split(r'(\{n\}|\{total\})', pattern)
    for part in parts:
        if part == '{n}':
            _field(p, 'PAGE')
        elif part == '{total}':
            _field(p, 'NUMPAGES')
        elif part:
            p.add_run(part)


def _field(p, code):
    r = p.add_run()
    a = OxmlElement('w:fldChar'); a.set(qn('w:fldCharType'), 'begin')
    b = OxmlElement('w:instrText'); b.set(qn('xml:space'), 'preserve'); b.text = code
    c = OxmlElement('w:fldChar'); c.set(qn('w:fldCharType'), 'end')
    r._r.append(a); r._r.append(b); r._r.append(c)
