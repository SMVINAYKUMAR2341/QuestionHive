QUESTION HIVE   /   LOCAL STUDIO
Windows 10 or 11 • single-user prototype

1. Extract the entire folder to a writable location, e.g. Documents.
2. Install Python 3.12 x64 from python.org and enable PATH.
3. For AI drafting install Ollama from https://ollama.com/download/windows
   and start it. Double-click Setup_AI.bat once to download qwen2.5:3b.
4. Optional for printed scans or PNG/JPG inputs: install Tesseract OCR
   with English data in C:\Program Files\Tesseract-OCR or add to PATH.
5. Run Start.bat. First start downloads dependencies. Leave the terminal
   open. Visit http://127.0.0.1:8765 and stop with Ctrl+C when finished.

FIRST TEST
Use the included Example folder. Type a course name, select Syllabus.txt
as syllabus, Notes.txt as reference and Paper.docx as template. Index.
Review both rows, enter outcome codes and descriptions if applicable,
then draft. Expand each row to check evidence and edit answer steps.
Save before changing courses. Export when every row is complete.
Manual authoring also works without Ollama. Retry rejected AI drafts
individually or supply your own steps. No API key required.

NEW UNIVERSITIES
Create one project per course, university and scheme. Upload UTF-8 TXT,
DOCX or PDF course material. Select multiple references in one dialog.
Supply the full syllabus with Module 1 or Unit I headings on separate
lines. Unrecognized headings become one module. Correct module text
and keys in the editable JSON and assign topics copied from that text.
Topic suggestions are provisional, including when they look like headings.
Where modules are absent from the paper, rows cycle through modules as
initial suggestions. Check every assignment and cover all required modules.
Provide references for every topic. A Module 1 book cannot cover a whole
course. The optional past papers supply style examples. Outcomes are
faculty assigned. Include CO, PO, PSO codes and meaning for each row.

LAYOUT
Best control: edit your Word template once. Replace each question body
with a single uniformly formatted placeholder such as {{Q1a|1|8|L2}}
(label, module, marks, Bloom level). Keep printed marks, logos, headers,
instructions, OR and USN boxes in the original. Use ordinary paragraphs
or table cells, not text boxes. Word can repaginate. Confirm printed totals.
PDF detection targets ruled question tables and selected numbered digital
papers. Review detected rows against every original page before use.
Missed rows can leave old questions in place. Images are retained.
Figure rows flagged manual require a question compatible with the figure.
Scanned templates need conversion to a prepared Word template first.
Use a fresh layout without template for simple sequential questions.

OUTPUT
Formatted.pdf or Formatted.docx uses the recognized template. If font,
overflow or layout checks fail, read Layout_warning.txt and shorten or
edit the question. Questions.pdf/docx are always plain reading copies,
omitting choice rules, figures and institutional headers. Faculty_key
contains step marks and outcome labels. Review.json includes private
source passages. Never distribute the full archive to students.

LOCAL DATA AND LIMITS
Originals live in data/<project id>. SQLite data/studio.db stores text
passages, project settings and drafts. Back up the whole data directory
with the app stopped. Files are unencrypted. Use trusted files on a
private computer only. No online accounts, billing or hosted services.
OCR targets low-text image pages. Handwriting, formulae, diagrams and
multilingual text need review. Word is indexed by blocks, not physical
pages. TF-IDF retrieval ranks overlapping passages from this project.
Quote matching and mark sums cannot establish factual accuracy. Recheck
quotes after edits, duplicate questions, outcomes, choice totals and
the final layout before publication. No accuracy or load guarantee.
