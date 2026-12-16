import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
import app
import docengine
import studio_v2
import studio_v3 as v3


class FacultyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = patch.object(app,'DATA',Path(temp.name))
        path.start()
        self.addCleanup(path.stop)
        with app.db() as c:
            c.execute('CREATE TABLE projects(id TEXT PRIMARY KEY,title TEXT,state TEXT)')
        self.api = FastAPI()
        v3.register(self.api,app)
        self.pid = 'a'*32
        self.s = dict(id=self.pid,title='Test',rows=[],analysis={},layout={},paper={},template={},pattern={},catalog={})
        studio_v2.apply(self.s,dict(maximum=5,attempts={'g':1},rows=[
            dict(q='1',part=str(i),marks=5,group='g',option=str(i),module=str(i)) for i in (1,2)]))
        app.store(self.s)

    def call(self,path,*args,method='POST'):
        route=next(r for r in self.api.routes if r.path.endswith('/'+path) and method in r.methods)
        return route.endpoint(*args)

    def test_batch(self):
        for i,r in enumerate(self.s['rows'],1):
            r['module']=str(i)
        self.s['rows'][0].update(question='Keep',locked=True)
        self.assertEqual(len(v3.prepare(self.s,'batch',[0,1],False)),5)
        self.assertEqual(self.s['rows'][0]['question'],'Keep')
        self.assertEqual(v3.ranges(self.s,'module')['1'],dict(minimum=0,maximum=5,offered=5))

    def test_mixed_resume(self):
        a,b=self.s['rows']
        a.update(question='Saved',pending_task='answer',edited=True)
        b.update(pending_task='question')
        self.assertEqual(v3.prepare(self.s,'resume',[0,1],False),[('A',0),('A',1)])
        self.assertEqual(a['pending_task'],'answer')

    def test_interruption(self):
        v3.checkpoint(app.db,self.pid,dict(uid='a',running=True,tasks={'A.0':'queued'}))
        v3.register(FastAPI(),app)
        self.assertTrue(self.call('generation/jobs',self.pid,method='GET')[0]['interrupted'])

    def test_restore(self):
        rev=self.call('revisions',self.pid,{})[0]['id']
        with app.edit(self.pid) as state:
            state['title']='Later'
        result=self.call('revisions',self.pid,dict(restore=rev))
        self.assertEqual(app.load(self.pid)['title'],'Test')
        self.call('revisions',self.pid,dict(restore=result[0]['id']))
        self.assertEqual(app.load(self.pid)['title'],'Later')

    def test_bank(self):
        self.call('question-bank',dict(entries=[dict(question='Networks?',marks=5)]))
        item=self.call('question-bank',method='GET')[0]
        self.call('reuse',self.pid,dict(uid=item['uid'],index=0))
        self.assertEqual(app.load(self.pid)['rows'][0]['question'],'Networks?')
        self.assertEqual(self.call('question-bank',method='GET')[0]['uses'],1)

    def test_bundle(self):
        body=dict(sets=['A'],languages=['en','hi','gu'],views=['paper'])
        with self.assertRaises(ValueError):
            self.call('export/bundle',self.pid,body)
        response=self.call('export/bundle',self.pid,dict(body,draft=True))
        with zipfile.ZipFile(io.BytesIO(response.body)) as z:
            self.assertEqual(len([x for x in z.namelist() if x.endswith('.docx')]),3)
            self.assertNotIn('A/evidence.json',z.namelist())
        response=self.call('export/bundle',self.pid,dict(body,draft=True,facultyEvidence=True))
        with zipfile.ZipFile(io.BytesIO(response.body)) as z:
            self.assertIn('A/evidence.json',z.namelist())
            self.assertIn('previous-papers.json',z.namelist())

    def test_columns(self):
        words=[dict(x0=x,x1=x+30,y0=y,y1=y+10,text=t) for x,y,t in
               [(20,50,'Q1'),(520,50,'Q2'),(20,80,'one'),(520,80,'two')]]
        self.assertEqual([l['text'] for l in docengine.reading_order(words,1000)],['Q1','one','Q2','two'])

    def test_student_question(self):
        clean = v3.generator.student_question
        self.assertEqual(clean('Explain cloud pricing. Support your answer with a quote from the textbook.'),'Explain cloud pricing.')
        self.assertEqual(clean('Explain the quotation.'),'Explain the quotation.')

    def test_clean(self):
        self.assertEqual(list(v3.clean_pages(['Title\nText\nFoot']*3)),['Text']*3)
