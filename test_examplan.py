import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz
import app
import examplan
import generator
import docengine
import studio_v3


class AcademicGeneration(unittest.TestCase):
    def setUp(self):
        self.row = dict(label='Q1',module='1',topic='Virtualization',marks=2,qtype='Theory',
                        bl='L2',co='CO2',difficulty='Medium')
        self.state = dict(analysis={'1':dict(topics=['Virtualization'])},rows=[self.row],
                          catalog=dict(statements=[dict(code='CO2',text='Explain isolated computing environments.')]))
        self.text='Virtualization allows multiple operating systems to share computing resources on one host.'
        self.index=generator.Index([('Book - page 54',self.text),('Book - page 55','Unrelated wireless mechanisms.')])
        self.ctx=dict(plan=examplan.plan(self.state,self.row),index=self.index,analysis=self.state['analysis'],
                      past_lines=['Describe virtualization and its applications.'],co_text=app.co_text(self.state,['CO2']))
        self.meta=dict(model='test',ms=20,eval_count=30)

    def test_unknown_topic_and_outcome(self):
        for field in ('co','topic'):
            with self.assertRaises(ValueError):
                examplan.plan(self.state,dict(self.row,**{field:'invalid'}))

    def test_short_prompt_and_excerpts(self):
        data=dict(question='How does virtualization allow a server to run different operating systems concurrently?',answer=self.text,quote=self.text)
        with patch.object(generator.llm,'generate_json',return_value=(data,self.meta)) as model:
            result=generator.generate_slot(self.row,self.ctx)
        prompt=model.call_args.args[0]
        self.assertIn('Explain isolated computing environments.',prompt)
        self.assertIn(self.ctx['past_lines'][0],prompt)
        self.assertEqual(result['refs'],[['Book - page 54',self.text]])
        self.assertEqual(result['steps'][0]['source'],'Book - page 54')
        self.assertEqual(result['meta']['quality']['score'],75)

    def test_separate_writer_answer_examiner(self):
        self.row['marks']=7
        self.ctx['plan']=examplan.plan(self.state,self.row)
        self.index.reviewer=True
        q='How can virtualization run different operating systems concurrently?'
        replies=[dict(question=q),dict(steps=[dict(answer=self.text,quote=self.text) for _ in range(3)]),
                 dict(concern='Repetitive answer',quote='')]
        with patch.object(generator.llm,'generate_json',side_effect=[(x,self.meta) for x in replies]) as model:
            result=generator.generate_slot(self.row,self.ctx)
        self.assertEqual([x['marks'] for x in result['steps']],[3,2,2])
        self.assertEqual(result['status'],'review')
        for call in model.call_args_list:
            self.assertIn('Explain isolated computing environments.',call.args[0])
        self.assertIn(q,model.call_args_list[1].args[0])

    def test_thousand_page_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'fixture.pdf'
            with fitz.open() as doc:
                for i in range(1000):
                    page=doc.new_page()
                    page.insert_text((36,50),'Chapter notes covering basic networks. Page '+str(i+1)+
                                      (' Virtualization and storage pooling.' if i==999 else ''))
                doc.save(path)
            pages=list(studio_v3.clean_pages(app.text_pages(path)))
            self.assertEqual(len(pages),1000)
            index=generator.Index([(f'Fixture - page {i}',text) for i,text in enumerate(pages,1)])
            self.assertEqual(examplan.retrieve(index,'Virtualization','1')[0]['source'],'Fixture - page 1000')
            self.assertFalse(examplan.retrieve(index,'Thermodynamics','1'))

    def test_duplicate_vs_shared_topic(self):
        a='Define cloud computing.'
        self.assertGreater(generator.similarity(a,'Explain cloud computing.'),.6)
        self.assertLess(generator.similarity(a,'How can cloud computing protect a hospital during a storage failure?'),.6)

    def test_ocr_number_disagreement(self):
        word=dict(text='50',x0=50,x1=100,y0=20,y1=40)
        conflicts=docengine.number_conflicts([word],[dict(word,text='SO')])
        self.assertEqual(conflicts[0]['primary'],'50')
        self.assertEqual(word['text'],'50')

    def test_related_but_off_topic(self):
        self.assertFalse(examplan.aligned('Big Data and Data Lakes','Explain cloud data replication.'))
        self.assertTrue(examplan.aligned('Big Data and Data Lakes','Explain how a data lake stores files.'))

    def test_fingerprint(self):
        self.assertNotEqual(examplan.fingerprint(self.row),examplan.fingerprint(dict(self.row,marks=10)))

    def test_previous_history(self):
        self.state['past_lines']=self.ctx['past_lines']
        self.assertEqual(examplan.history(self.state)['frequency']['Virtualization'],1)
