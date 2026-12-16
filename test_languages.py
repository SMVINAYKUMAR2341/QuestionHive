import io
import unittest
from unittest.mock import patch
from docx import Document
import app
import languages
import wordexport


class PaperLanguages(unittest.TestCase):
    def setUp(self):
        self.row = dict(q='1', label='Q1', question='What is cloud migration?', marks=5)
        self.paper = dict(instructions='Attempt all questions.', max_marks=5)
        self.state = dict(paper=self.paper, rows=[self.row], layout={})

    def test_review_and_stale_edits(self):
        self.assertEqual(app.export_problems(self.state, 'paper'), [])
        self.paper['language'] = 'gu-en'
        self.assertEqual(len(app.export_problems(self.state, 'paper')), 2)
        for item, key in [(self.paper, 'instructions'), (self.row, 'question')]:
            source = item[key]
            item['translations'] = {'gu': dict(source=source, text=languages.translate(source, 'gu'))}
        self.assertEqual(len(app.export_problems(self.state, 'paper')), 2)
        for item in [self.paper, self.row]:
            item['translations']['gu']['reviewed'] = True
        self.assertEqual(app.export_problems(self.state, 'paper'), [])
        doc = Document(io.BytesIO(wordexport.build(self.state)))
        self.assertEqual(doc.tables[-1].cell(1, 2).text, 'cloud migration એટલે શું?\nWhat is cloud migration?')
        self.paper['language'] = 'gu'
        self.assertEqual(languages.display(self.row, 'question', self.paper), 'cloud migration એટલે શું?')
        self.row['question'] = 'What is SaaS?'
        self.assertEqual(languages.display(self.row, 'question', self.paper), '[Translation pending]')
        self.assertEqual(len(app.export_problems(self.state, 'paper')), 1)
        self.paper['language'] = 'hi'
        self.assertEqual(len(app.export_problems(self.state, 'paper')), 2)

    @patch('languages.llm.generate_json')
    def test_translation_validation(self, model):
        for text in ['English only', 'कोई 3 प्रश्न चुनें।']:
            model.return_value = ({'translation': text}, {})
            with self.assertRaises(ValueError):
                languages.translate('Choose any 2 questions.', 'hi')
        model.return_value = ({'translation': 'कोई 2 प्रश्न चुनें।'}, {})
        self.assertEqual(languages.translate('Choose any 2 questions.', 'hi'), 'कोई 2 प्रश्न चुनें।')
