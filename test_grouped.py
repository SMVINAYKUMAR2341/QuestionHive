import unittest
from io import BytesIO
from docx import Document
import wordexport

import app
import docengine
import marks
import generator


def parse(*texts):
    lines = [dict(text=text, words=[dict(conf=99)], x0=0, x1=500, y0=i*30, y1=i*30+20)
             for i, text in enumerate(texts)]
    return docengine.grouped_items([lines], [0])


class GroupedQuestions(unittest.TestCase):
    def test_optional_word_usn_boxes(self):
        for style in ('exam', 'table'):
            for enabled, count in [(True, 10), (True, 12), (False, 10)]:
                layout = dict(paper_style=style, show_usn=enabled, usn_boxes=count)
                state = dict(layout=layout, paper={}, rows=[dict(q='1', marks=1, question='Example')])
                doc = Document(BytesIO(wordexport.build(state)))
                if style == 'exam':
                    tables = doc.tables
                else:
                    tables = doc.tables[0].cell(0, 0).tables
                self.assertEqual([len(t.columns) for t in tables], [count] if enabled else [])

    def test_no_module_printed(self):
        analysis = generator.analyze_modules({'1': '1.1 Introduction to networks\n1.2 Cloud models',
                                              '2': '2.1 Virtualization technologies\n2.2 Hypervisors'})
        rows = [dict(module='', original='Explain hypervisors.', topic='')]
        generator.allocate_topics(rows, analysis)
        self.assertEqual((rows[0]['module'], rows[0]['topic']), ('2', 'Hypervisors'))
        self.assertTrue(rows[0]['module_inferred'])

    def test_mixed_mcqs_essay_and_two_nested_choices(self):
        heading = 'Q-1. Choose the correct answer from the choices below: 02'
        self.assertEqual(docengine.classify_text(heading)[0], 'question_paper')
        items, markers, _, _ = parse(
            heading, '1) First?', 'a) One b) Two', 'c) Three d) Four',
            '2) Second?', 'a) Yes b) No', 'c) Both d) Neither',
            'Q-2. A) Write an essay. 12', 'OR', 'B) Discuss the poem. 12',
            'Q-3. A) Develop a dialogue on the following: (Any ONE) 08',
            '1) A conversation', '2) A phone call',
            'B) Write a short-note on the following. (Any ONE) 10',
            '1) Teamwork', '2) Leadership', 'Q-4. Do as directed. (Any TWO)', '02',
            '1) A synonym', '2) An antonym', '3) A prefix')
        self.assertEqual(len(items), 11)
        self.assertIn('d) Four', items[0]['text'])
        state = dict(pattern={'max_marks': 34}, analysis={}, rows=[dict(r, label=r['q']) for r in items])
        app.apply_choices(state, items)
        app.regroup(state)
        self.assertEqual(state['attempts'], {'Q1': 1, 'Q2': 1, 'Q3.a': 1, 'Q3.b': 1, 'Q4': 2})
        self.assertEqual(marks.attempted(state), 34)
        self.assertEqual([state['rows'][i]['qtype'] for i in (0, 4, 6, 8)],
                         ['MCQ', 'Dialogue', 'Short note', 'Language exercise'])

    def test_numeric_parts_and_complete_sets(self):
        items, markers, _, _ = parse(
            'Q-1. Answer in brief. (Any Seven) 14', *[f'{n}) Question {n}?' for n in range(1, 11)],
            'Q-2. Write in detail. 12', '1) First', '2) Second', 'OR', '1) Third', '2) Fourth',
            'Q-3. Write in detail. 14', '1) First', '2) Second', 'OR', '1) Third', '2) Fourth',
            'Q-4. Answer any 2. 12', '1) First', '2) Second', '3) Third', 'P6329')
        st = docengine.structure(items, markers, {'max_marks': 50})
        self.assertEqual(st['question_totals'], {'Q1': 14, 'Q2': 12, 'Q3': 14, 'Q4': 12})
        self.assertEqual((st['questions'], st['parts'], st['or_count']), (4, 21, 2))
        self.assertEqual(items[-1]['text'], 'Third')
        state = dict(pattern={'max_marks': 50}, analysis={}, rows=[dict(r, label=r['q']) for r in items])
        app.apply_choices(state, items)
        app.regroup(state)
        self.assertEqual(state['attempts'], {'Q1': 7, 'Q2': 1, 'Q3': 1, 'Q4': 2})
        self.assertEqual(marks.attempted(state), 52)
        self.assertEqual(len(marks.audit(state)['issues']), 1)
        for r in state['rows']:
            if r['q'] == '3':
                r['marks'] = 6
        self.assertEqual(marks.audit(state)['issues'], [])

    def test_ambiguous_marks_require_review(self):
        items, *_ = parse('Q.1 Answer any two. 5', '1) First', '2) Second', '3) Third')
        self.assertTrue(all(r['marks'] is None for r in items))

    def test_regular_numbered_questions_use_existing_parser(self):
        self.assertIsNone(parse('1) First 5', '2) Second 10'))
        self.assertIsNone(parse('Q.1 a) First 5', 'b) Second 10', 'OR', 'Q.2 a) Third 15'))
