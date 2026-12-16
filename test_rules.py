import unittest
from academic import analysis,modules,valid,totals
class Rules(unittest.TestCase):
    def test_units(self):
        source='Course Code Z121\nUnit I\nNo. of Hours: 8\n@# 16032024\nIntroduction to Databases: Introduction\nCredits 4\nUnit II\nTeaching hours:08\nSQL: Advanced queries\nTextbooks\nSmith'
        d=analysis(modules(source))
        self.assertEqual(d['1']['topics'],['Introduction to Databases'])
        self.assertEqual(d['2']['topics'],['SQL','Advanced queries'])
        self.assertTrue(valid('Advanced  QUERIES',source))
        self.assertFalse(valid('of Hours: 8',source))
    def test_alternatives(self):
        rows=[dict(group='X',branch=b,marks=m) for b,m in zip('AABBB',[10,10,7,8,5])]
        self.assertEqual(totals(rows,{}),20)
        rows[-1]['marks']=6
        with self.assertRaises(ValueError):totals(rows,{})
        self.assertEqual(totals(rows,{'X':2}),41)
    def test_choose_any(self):
        rows=[dict(group='Part A',branch=str(i),marks=2) for i in range(8)]
        self.assertEqual(totals(rows,{'Part A':7}),14)
if __name__=='__main__':unittest.main()
