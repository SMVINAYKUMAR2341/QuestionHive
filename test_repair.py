from repair import *
from tempfile import TemporaryDirectory
import unittest
class Repair(unittest.TestCase):
    def test_outcomes(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'outcomes.docx'
            d=Document();table=d.add_table(rows=2,cols=4)
            for row,values in zip(table.rows,[['CO','PO1','PO2','PSO1'],['CO2','3','','1']]):
                for cell,x in zip(row.cells,values):cell.text=x
            d.save(p);result=outcomes('',p)
            self.assertEqual(result['matrix'],{'CO2':['PO1','PSO1']})
            self.assertEqual(result['tables'][0][1][2],'')
            self.assertFalse(outcomes('CO2 PO1 PO2 PSO1 3 1',None)['matrix'])
    def test_repair(self):
        data=analysis(modules('Unit I\nof Hours:08\n@# 16032024\nTopic One, Topic Two\nPage 2 of 6\nUnit II\nTheory'))
        rows=[dict(module='1',topic='of Hours: 8'),dict(module='1',topic=''),dict(module='1',topic='edited',manual=True)]
        distribute(rows,data)
        self.assertEqual([x['topic'] for x in rows],['Topic One','Topic Two','edited'])
        self.assertIsNone(match_topic('Theory',data['1']['topics']))
        self.assertEqual(match_topic(' TOPIC-one ',data['1']['topics']),'Topic One')
    def test_scan(self):
        result=scan_rows(['Unit 2\nQ.1 a. Explain this | 8 | L2 | CO1','SCHEME & SOLUTION\nQ.3 Another | 8 | L1'])
        self.assertEqual(len(result),1);self.assertEqual(result[0]['marks'],8)
if __name__=='__main__':unittest.main()
