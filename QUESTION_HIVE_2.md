# Question Hive 2.0

Run RUN.bat and reload the browser. Keep the existing Ollama installation and model. Data stays in the local SQLite database. Projects from earlier versions open in place. A new templates table is created on startup. No project conversion or backup job runs.

## Build a paper

1. Upload the syllabus and at least one textbook or set of notes. A previous template is optional. New uploads index detected chapter headings along with page references.
2. In Template, check selected pages and extracted marks. AI pattern review uses the selected local model. Suggestions quote extracted text and never change the marks automatically. Confirm detected rows before opening the builder to edit them.
3. In Pattern, open Structure builder or Template library. A blank structure can be built without a PDF. Use the module wizard for equal-size module patterns.
4. Add a block for each question or independent choice. Give parts answered together the same group and option. For example, a 12-mark question with two six-mark parts on each side of OR uses one group and two options with two rows each. Mark the first row of the second option OR. Set its group attempt to 1. Keep alternatives contiguous when moving rows. For Any 7 of 10, choose Any N, offered 10, attempt 7 and 2 marks each.
5. Validate, resolve discrepancies and save a version. Duplicate starts an independent template. Deleting one version leaves other versions and applied projects intact. Applying replaces current drafts after confirmation. A reusable pattern contains structure and layout settings. Source artwork, uploads and answers stay in the subject project.
6. In Editor, use Preflight to check evidence availability. Generate, review references and correct weak answers. Resume unfinished retries tasks with saved pending flags, including answer-only tasks. Repeat for another task type if needed.
7. Finalize the structure before creating Set B or C. Select a set and generate each separately. The sets share topic, difficulty, marks, paper settings and source files. Questions and answers are stored separately. Pattern edits can flag other sets for review. Use Quality report to inspect repetition and evidence. Offered mark distributions include choices. The attempted total uses group rules.
8. In Header and Footer select Original template, Exam sheet or Table. Original mode reuses recognized artwork. For custom stationery select a region in Template and choose Use as instructions panel. Disable scanned artwork when replacing printed identifiers with editable boxes. Check the barcode before reusing it.
9. Open the language button in Editor. Enter dictionary pairs one per line before translating. Select a single language for a separate download or a paired language for bilingual output. Review each translation. For faculty output enable Translate answer key too. Switch language and export again to obtain separate files.

## Limits

The text model relies on OCR for scanned content. Manual checks remain important for photos, formulas, graphs, complex nesting, printed totals and translation accuracy. The builder supports groups of alternative sets and independent subgroups. A screenshot of an original panel is a single image. Printed fields inside that image are fixed. Word pagination and PDF pagination may differ.

Run the regression suite with the project Python interpreter and the command python -m unittest discover. Browser QA requires the locally installed Playwright and Chromium browser.
