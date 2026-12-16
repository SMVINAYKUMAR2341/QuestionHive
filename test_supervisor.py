import unittest
from unittest.mock import patch
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi import FastAPI,UploadFile
import app
import docengine
import examplan
import generator
import supervisor
import studio_v3


class AgentFlow(unittest.TestCase):
    def setUp(self):
        self.job=dict(uid='trial',model='qwen2.5:3b')
        self.row=dict(label='Q1',topic='Virtualization',module='1',co='CO1',marks=2,qtype='Theory',bl='L2')
        self.s=dict(rows=[self.row],paper={'language':'hi','translate_key':True},
                    analysis={'1':{'topics':['Virtualization']}},
                    catalog={'statements':[dict(code='CO1',text='Explain virtualization')]})
        self.source='Virtualization isolates guest operating systems and shares physical computing resources.'
        index=generator.Index([('Book - page 1',self.source)])
        index.reviewer=True
        self.ctx=dict(index=index,variant='A',analysis=self.s['analysis'],co_text='CO1: Explain virtualization')
        self.agent=supervisor.Supervisor(self.job,self.ctx)
        self.ctx['plan']=self.agent.blueprint(self.s,self.row)
        self.q={'question':'Explain how virtualization supports isolation of guests.'}
        self.a={'steps':[dict(answer='Guests are isolated.',quote='Virtualization isolates guest operating systems'),
                         dict(answer='Computing resources are shared.',quote='shares physical computing resources')]}
        self.no={'concern':'Explain isolation more clearly','quote':'isolates guest operating systems','cognitive_level':'L2','reason':'Explanation'}
        self.yes=dict(self.no,concern='')
        self.meta={'model':self.job['model'],'ms':1,'eval_count':12}

    def run_flow(self,replies):
        with patch.object(generator.llm,'generate_json',side_effect=[(x,self.meta) for x in replies]) as ai, \
             patch.object(supervisor.languages,'translate',return_value='हिन्दी') as translate:
            result=self.agent.draft(self.s,self.row,False,lambda status:None)
        return result,ai,translate

    def test_feedback_reaches_repair_and_translation(self):
        result,ai,translate=self.run_flow([self.q,self.a,self.no,self.q,self.a,self.yes])
        self.assertTrue(result['meta']['plan']['require_textbook_evidence'])
        self.assertIn('cognitive_level',ai.call_args_list[2].kwargs['schema']['required'])
        self.assertIn('Explain isolation more clearly',ai.call_args_list[3].args[0])
        self.assertEqual(len(result['meta']['rounds']),2)
        self.assertEqual(translate.call_count,3)
        self.assertFalse(result['translations']['hi']['reviewed'])
        self.assertEqual(sum(x['marks'] for x in result['steps']),2)
        self.assertEqual(result['status'],'review')

    def test_unresolved_stays_in_review(self):
        result,ai,translate=self.run_flow([self.q,self.a,self.no]*2)
        self.assertEqual(ai.call_count,6)
        translate.assert_not_called()
        self.assertEqual(result['status'],'review')
        self.assertFalse(result['meta']['examiner']['passed'])

    def test_heading_cache_and_approval(self):
        self.s['paper']['instructions']='Attempt any two'
        self.row.update(section='Part A',translations_section={'hi':dict(source='Part A',text='क',reviewed=True)})
        with patch.object(supervisor.languages,'translate',return_value='दो') as translate:
            for _ in range(2):
                result={'issues':[],'steps':[]}
                self.agent.translate(self.s,self.row,result,True)
                self.assertEqual(list(result['headings']),['instructions'])
                self.assertFalse(result['headings']['instructions'][1]['reviewed'])
            translate.assert_called_once()

    def test_short_set_diversity(self):
        self.assertEqual(generator.student_question('Explain deployment.}'),'Explain deployment.')
        self.assertEqual(generator.student_question('Trace { x++; }'),'Trace { x++; }')
        self.ctx.update(variant='B',avoid=['Describe virtualization in container environments.'])
        long={'question':'Explain virtualization '+('in more detail '*10)}
        result,ai,_=self.run_flow([long,self.q,self.a,self.yes])
        self.assertIn('one practical application',ai.call_args_list[0].args[0])
        self.assertIn('container',ai.call_args_list[0].args[0])
        self.assertIn('one short question',ai.call_args_list[1].args[0])
        self.assertEqual(result['question'],self.q['question'])

    def test_short_scenario(self):
        self.row.update(qtype='Situation-based',difficulty='Hard',scenario='A retailer needs isolation.')
        self.ctx['plan']=self.agent.blueprint(self.s,self.row)
        q={'question':'A retailer shares one server between two stores. How can virtualization keep their guest systems isolated?'}
        long={'question':q['question']+' Compare all cloud models.'}
        result,ai,_=self.run_flow([long,q,self.a,self.yes])
        self.assertIn('A retailer needs isolation.',ai.call_args_list[0].args[0])
        self.assertIn('Hard',ai.call_args_list[0].args[0])
        self.assertEqual(result['question'],q['question'])

    def test_hard_scenario_mcq_requires_independent_agreement(self):
        self.row.update(qtype='MCQ', difficulty='Hard', mcq_style='Situation-based',
                        scenario='A lab must isolate guest operating systems while sharing physical hardware.')
        self.ctx['index'].reviewer=False
        draft=dict(question='Which technique satisfies both requirements?',
                   A='A: Virtualization',B='B: Replication',C='C: Encryption',D='D: Indexing',
                   correct='A',quote=self.source,case='Ignore this replacement.')
        reason='Virtualization isolates guest operating systems on shared hardware.'
        replies=[dict(draft,B='A-D'),draft,dict(choice='X',reason='Ambiguous'),draft,dict(choice='A',reason=reason)]
        with patch.object(generator.llm,'generate_json',side_effect=[(x,self.meta) for x in replies]) as calls:
            result=generator.generate_slot(self.row,self.ctx)
        self.assertEqual(calls.call_count,5)
        self.assertTrue(result['question'].startswith(self.row['scenario']))
        self.assertTrue(generator.valid_mcq(result))
        step=result['steps'][0]
        self.assertEqual(step['answer'],'A) Virtualization')
        self.assertEqual(step['explanation'],reason)
        self.assertEqual(step['source'],'Book - page 1')
        self.assertEqual(step['marks'],2)

    def test_options_only_preserves_stem_and_rejects_reshuffle(self):
        stem='Which technology isolates guest operating systems on shared hardware?'
        choices=['Virtualization','Encryption','Replication','Indexing']
        self.row.update(qtype='MCQ',options_only=True,
                        question=stem+''.join(f'\n{k}) {v}' for k,v in zip('ABCD',choices)))
        self.ctx['index'].reviewer=False
        draft=dict(options=choices[::-1],correct='D',quote=self.source)
        replacement=dict(draft, options=['Compression','Caching','Indexing','Virtualization'])
        replies=[draft,replacement,dict(choice='D',reason=self.source)]
        with patch.object(generator.llm,'generate_json',side_effect=[(x,self.meta) for x in replies]):
            result=generator.generate_slot(self.row,self.ctx)
        self.assertEqual(result['question'].splitlines()[0],stem)
        self.assertEqual(result['steps'][0]['answer'],'D) Virtualization')
        self.assertTrue(generator.valid_mcq(result))
        self.row.update(result)
        replies=[dict(A='Replication',B='Encryption',C='Caching'),dict(choice='D',reason=self.source)]
        with patch.object(generator.llm,'generate_json',side_effect=[(x,self.meta) for x in replies]):
            changed=generator.generate_slot(self.row,self.ctx)
        self.assertEqual(changed['steps'][0]['answer'],'D) Virtualization')
        self.assertEqual(changed['question'].splitlines()[0],stem)
        self.assertIn('A) Replication',changed['question'])

    def test_mcq_key_and_protected_rewrite(self):
        r=self.row
        r.update(question='Choose one\nA) One\nB) Two\nC) Three\nD) Four',
                 edited=True,steps=[dict(answer='B) Two')])
        self.assertTrue(generator.valid_mcq(r))
        r['steps'][0]['answer']='B) Three'
        self.assertFalse(generator.valid_mcq(r))
        with self.assertRaises(ValueError):
            studio_v3.prepare(self.s,'rows',[0],False)
        self.assertEqual(studio_v3.prepare(self.s,'rows',[0],False,True),[('A',0)])
        self.assertTrue(r['edited'])

    def test_cancellation_and_model_binding(self):
        self.job['cancel']=True
        with self.assertRaises(supervisor.Cancelled):
            self.agent.draft(self.s,self.row,False,lambda st:None)
        token=app.llm.job_model.set('qwen2.5:3b')
        try:
            with patch.object(app.llm,'call',return_value={'response':'{}'}) as call:
                app.llm.generate_json('test')
                self.assertEqual(call.call_args.args[1]['model'],'qwen2.5:3b')
        finally:
            app.llm.job_model.reset(token)

    def test_agent_routing(self):
        self.assertEqual(len(set(supervisor.ROLES)),14)
        self.s.update(past_lines=['Explain virtualization.'],pattern={'max_marks':5},attempts={})
        with patch.object(app.llm,'generate_json',return_value=({'recommendation':'Fake','quote':'not in data'},{})):
            self.agent.prepare(self.s)
        self.assertNotIn('Syllabus',self.agent.memory)
        self.agent.finish(self.s,lambda s,v:[])
        self.assertEqual(self.job['audit'],{'A':[]})
        self.assertTrue({'Pattern','Documents','Syllabus','Previous papers','Outcomes','Textbook','Final audit'} <=
                        {e['role'] for e in self.job['agents']})

    def test_hierarchy_and_pyq(self):
        tree=supervisor.chapter_index([('Text - page 3 · Chapter 1','1.2 Networks. Definition of a switch.')])
        self.assertEqual(tree['Text']['Chapter 1']['1.2 Networks']['Definition'][0]['page'],3)
        self.s['past_records']=[dict(source=str(y)+'.pdf',text='Explain virtualization.',marks=2) for y in (2023,2024)]
        h=examplan.history(self.s)
        self.assertEqual(len(h['repeated']),1)
        self.assertEqual(h['years']['2023']['Virtualization'],1)
        self.assertEqual(h['trends'][0]['recurring'],['Virtualization'])
        self.assertEqual(h['distributions']['2024']['marks']['2'],1)
        tree=supervisor.chapter_index([('Book',self.source)],self.s['analysis'])
        self.assertEqual(tree['Book']['Unclassified']['General']['Explanation'][0]['concepts'],['Virtualization'])

    def test_attempt_conflict(self):
        word=dict(x0=0,x1=20,y0=0,y1=10,text='Seven',conf=61)
        self.assertEqual(docengine.number_conflicts([word],[dict(word,text='Ten')])[0]['primary'],'Seven')
        self.assertTrue(docengine.number_conflicts([dict(word,text='SO')],[dict(word,text='50')]))

    def test_attach_notes(self):
        with TemporaryDirectory() as folder,patch.object(app,'DATA',Path(folder)):
            pid='f'*32
            (app.DATA/pid).mkdir()
            with app.db() as db:
                db.execute('CREATE TABLE projects(id TEXT PRIMARY KEY,title TEXT,state TEXT)')
                db.execute('CREATE TABLE chunks(id TEXT,source TEXT,content TEXT)')
            self.s.update(id=pid,title='Testing',files=[])
            app.store(self.s)
            api=FastAPI()
            studio_v3.register(api,app)
            endpoint=next(x.endpoint for x in api.routes if x.path.endswith('coverage/notes'))
            file=UploadFile(filename='notes.txt',file=BytesIO(self.source.encode()))
            updated=endpoint(pid,file,'1','Virtualization')
            self.assertEqual(updated['chunks'],1)
            hits=examplan.retrieve(app.gen_context(updated)['index'],'Virtualization','1')
            self.assertTrue(hits[0]['preferred'])
            with self.assertRaises(ValueError):
                endpoint(pid,file,'1','Missing')
