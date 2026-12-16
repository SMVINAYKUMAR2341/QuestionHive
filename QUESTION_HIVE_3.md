# Question Hive 3.0 testing guide

Start RUN.bat and reload the browser. The database adds local tables on startup. No backup or model download is performed. Selected uploads stay in this browser's IndexedDB until a successful upload. Clear site data to discard them on a shared computer.

1. Check the template pages and correct numbering or marks before confirming. Read the analysis log for OCR passes. On weak English scans the app tries Windows OCR when available. Its words have no confidence score. Check all printed numbers. Only set QH_OCR_LANG to eng+hin or eng+gu if the corresponding Tesseract language data is already installed.
2. Check **Faculty tools → Coverage** for textbook matches. Choose a preferred chapter to boost its ranking. Save a revision before large edits. Restoring a revision saves the current project state first.
3. Use **Generate A, B and C** to fill missing slots sequentially. A locked or validated question is protected from regeneration. Optional examiner review uses another local Qwen call per draft. Check the actual source and marking steps even if a draft passes.
4. After an interruption reopen the project and use **Resume unfinished**. Check history for failures. Compare sets to see overlap and the minimum and maximum marks a student can attempt for each topic.
5. The question bank accepts CSV files with a question column and DOCX files with one question per paragraph. Review imports before saving. Reuse replaces the selected slot's content.
6. Review translations and run the final audit for each set. Select sets, languages and output types in **Download ZIP**. The archive includes analysis.json. Drafts can contain incomplete questions and require faculty review.

Run python -m unittest discover with the project interpreter. The five-paper parser check and live-model checks require local private files and are separate from the unit suite.
