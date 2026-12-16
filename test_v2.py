import unittest
from unittest.mock import patch
from contextlib import nullcontext
from io import BytesIO
from docx import Document
import app, studio_v2, generator, languages, wordexport


class Workbench(unittest.TestCase):
    def setUp(self):
        self.state=dict(rows=[],layout={},paper={},pattern={},template={},analysis=generator.analyze_modules({'1':'1.1 Networks\n1.2 Databases'}))
        self.pattern=dict(maximum=10,attempts={'Q1':1},rows=[
            dict(q='1',part=str(i),group='Q1',option='Q1.'+str(i),marks=10,choice_kind='any',section='Part A') for i in (1,2)])
        studio_v2.apply(self.state,self.pattern)

    def endpoint(self,path):
        return next(r.endpoint for r in app.app.routes if r.path=='/api/p/{id}/'+path)

    def test_marks_and_redaction(self):
        self.state['rows'][0].update(question='Private text',steps=[dict(answer='Secret')])
        self.assertNotIn('Secret',str(studio_v2.blueprint(self.state)))
        with self.assertRaises(ValueError):
            studio_v2.apply(self.state,self.pattern)
        self.pattern['rows'][0]['marks']=20
        self.assertTrue(studio_v2.check(self.pattern)['issues'])

    def test_set_switch_preserves_drafts(self):
        s=self.state
        s['rows'][0].update(question='Original',pending_task='answer')
        with patch.object(app,'edit',side_effect=lambda id:nullcontext(s)),patch.object(app,'get_project',return_value=s):
            switch=next(r.endpoint for r in app.app.routes if r.path.endswith('/sets') and 'POST' in r.methods)
            for target in ('B','C'):
                switch('test',{'set':target})
                self.assertFalse(s['rows'][0]['question'])
                self.assertNotIn('pending_task',s['rows'][0])
                s['rows'][0]['question']=target
            switch('test',{'set':'A'})
            self.assertEqual(s['rows'][0]['question'],'Original')
            self.assertEqual(s['other_sets']['B'][0]['question'],'B')

    def test_resume_only_interrupted_answer(self):
        s=self.state
        s['rows'][1].update(question='Saved',pending_task='answer')
        with patch.object(app,'load',return_value=s),patch.object(app,'generate') as run:
            self.endpoint('generation/resume')('test')
            run.assert_called_once_with('test',dict(mode='selected',rows=[1],answer_only=True))

    def test_glossary_mcq(self):
        self.assertEqual(languages.translate('A) Cloud','hi','Cloud = क्लाउड'),'A) क्लाउड')

    def test_printed_marks_are_not_question_counts(self):
        quote='Q-1. Answer any seven. 14'
        template=dict(rule_lines=[dict(text=quote)],items=[dict(q='1',choice_kind='any',group='Q1',attempt=7)]*10)
        result=dict(rules=[dict(quote=quote,rule='7 of 14'),dict(quote='Invented',rule='All')])
        with patch.object(app,'load',return_value=dict(template=template)),patch.object(app.llm,'generate_json',return_value=(result,{})):
            rules=self.endpoint('pattern/analyze')('test')['suggestions']
        self.assertEqual(len(rules),1)
        self.assertIn('7 of 10',rules[0]['rule'])

    def test_single_passage_and_no_false_boost(self):
        index=generator.Index([('Module 1','Virtual machines share hardware')])
        self.assertTrue(index.search('virtual machines'))
        self.assertFalse(index.search('poetry','1'))

    def test_translated_key_and_header(self):
        s=self.state
        s['paper'].update(language='hi',translate_key=True)
        s['layout'].update(paper_style='table',hide_bl=True,show_po=True)
        r=s['rows'][0]
        r['steps']=[dict(answer='Cloud',marks=10,translations={'hi':dict(source='Cloud',text='क्लाउड',reviewed=True)})]
        doc=Document(BytesIO(wordexport.build(s,'key')))
        table=doc.tables[-1]
        self.assertEqual(table.rows[0].cells[-1].text,'PO')
        self.assertIn('क्लाउड',' '.join(c.text for row in table.rows for c in row.cells))
