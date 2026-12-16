# Question Hive academic generation

Restart the local server after updating and refresh the browser. Existing projects keep their drafts. Only newly generated questions have a detailed evidence record.

## Faculty workflow

1. Confirm the paper pattern and maximum marks. Review OCR number disagreements on weak English scans. No OCR engine is authoritative.
2. Check the syllabus units and the actual CO statements. If a catalog exists, choose a valid CO or inspect the suggestion. Suggestions can come from the module title when a topic is ambiguous. If there is no catalog, generation can proceed with a review warning. The mapping approval controls PO and PSO links.
3. In Faculty tools open Coverage. Indexed pages contain some extracted text. A keyword match alone cannot establish complete coverage. Check the original PDF with View textbook page. Previous paper analysis shows topic frequency, recorded marks, levels and types. Older projects may only retain question text and the original 300-line limit. Reupload previous papers in a new project to collect the additional metadata.
4. Use Preflight to locate incomplete assignments. Generate the paper. The local worker processes one slot at a time. Review the exact prompt excerpts, closest question, ranking factors, marking steps and evidence overlap in Editor → Questions → Generation evidence.
5. Use Resume unfinished after an interruption. A failed replacement preserves the earlier draft, but final export remains blocked until the failure is resolved. Verify the marking scheme and translated content before validation.
6. Use Download ZIP and opt into the faculty evidence files only for internal review. These files contain previous questions and textbook excerpts.

## How decisions are made

Open Faculty tools → Agent activity to inspect the latest job. The supervisor coordinates 13 specialist roles. Documents, pattern, syllabus, outcomes, previous papers and textbook prepare the shared context. Blueprint and retrieval select the academic constraints and evidence. Question writer, answer writer, examiner and translation work on each slot. Final audit checks the paper and answer key across sets. Some stages are conditional. Document extraction happens on upload and the job uses those saved results.

All model calls use the same local Ollama model sequentially. Pattern advice is requested for discrepancies. The other advisory roles use bounded samples of extracted data and discard recommendations without a matching quote. The full saved syllabus and outcome catalog drive deterministic slot checks. Non-MCQ generation separates question and answer calls. MCQ options and the key are drafted together. The optional examiner is enabled by default and uses a fresh call to the same model, which can repeat the writer’s errors. The supervisor sends problems back for one repair round by default and retains the stronger candidate. Translation drafts always need faculty review.

Use University rubric to edit marks-based expectations and save them with the template. Use Textbook browser to inspect chapter, section, matched concepts and passage types. The matches use text patterns. Review the actual excerpt before relying on them. Coverage lets you attach missing notes or prefer a chapter for one topic. Previous paper analysis groups marks, types, choices and levels by year where available, otherwise by source.

Native extraction, table parsing and scan OCR are conditional. On supported Windows hosts, a second OCR reading can flag conflicting numbers and choice words. Printed values remain unchanged. For scanned Gujarati or Hindi, the corresponding Tesseract language data must already be available before selecting guj or hin with QH_OCR_LANG. No language data or models are downloaded.

Up to 20 candidates are selected using TF-IDF with keywords, module and chapter preference. Passages must have topic vocabulary. Ranking allocates up to 30 points to topic overlap, 20 to TF-IDF, 15 to query overlap, 15 to the CO, 10 to the chapter, 5 to the question type and 5 to previous-paper terms. The short theory prompt uses one excerpt. Other slots can use up to four. Simple word matching may miss synonyms or conflate related concepts.

The screening score gives 20 points each for topic and evidence checks, 15 for a clear examiner response, 10 each for CO overlap, cognitive demand (verb fallback), marks and originality, and 5 for wording. Below 75 triggers a repair recommendation, 75–89 indicates review, and 90 or more is eligible for faculty approval only if there are no outstanding concerns. No score proves correctness. Step support measures word and phrase overlap. Confirm facts, calculations, actual Bloom level and the appropriateness of each outcome yourself.

## Tests

Run the project interpreter with -m unittest discover. The 1,000-page PDF fixture tests native extraction and retrieval of a unique final-page topic. It does not measure scan accuracy or the quality of a real textbook. Full live-model tests require local source files and Ollama.
