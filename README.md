# Question Hive

Question Hive turns a syllabus, teaching material and an exam pattern into an editable question paper and faculty answer key. It runs on a local FastAPI server with SQLite, scikit-learn and Ollama. The browser provides the editor, preview and review tools.

**What grounds an answer?** The syllabus defines what can be tested. The exam pattern defines what students must attempt. Textbooks and notes provide evidence. Previous question papers (PYQs) inform style and repetition checks. Faculty decide whether each draft is suitable for use.

[Project overview](#project-overview) · [Faculty workflow](#faculty-workflow) · [RAG diagram](#how-retrieval-augmented-generation-works) · [Quality checks](#how-to-read-a-quality-score) · [Architecture](#application-architecture) · [API](#api-reference) · [Verification](#verification) · [Deployment](#deployment)

## Project overview

Question Hive helps faculty prepare exams across subjects and universities. A paper can follow a module-based engineering format, a numbered exam with internal choices, or a mix of short answers, MCQs and longer tasks. The reusable part is the structure. A new subject still needs its own syllabus, reference material and outcome review.

### What each input contributes

| Input | How Question Hive uses it | Common mistake to check |
| --- | --- | --- |
| Syllabus | Supplies units, topic names and scope for the question planner | A combined semester PDF includes topics from unrelated courses |
| Textbooks and notes | Supply passages for drafting and checking answer steps | The PDF opens visually but scanned pages contain little extractable text |
| Exam template | Supplies printed instructions, numbering, marks, choices and supported header artwork | A subquestion number or MCQ option is interpreted as a new main question |
| CO / PO / PSO document | Supplies the course outcome catalog and mapping context | An outcome shares a keyword but assesses a different skill |
| Previous question papers | Supply past wording, patterns and material for similarity checks | Using the same file as both template and PYQ still leaves the answer without textbook evidence |

### What gets produced

- **For students** — a question paper with instructions, attempt rules, marks, identification fields and selected language versions. Check that no answer hints or keyed options appear.
- **For examiners** — a model answer key, marking steps, outcome mappings and source references. Check each allocation against the marks available for that question.
- **For the next examination** — reusable patterns, question bank entries and project revisions. Saving a template or a corrected question does not retrain Qwen.

The application can run locally once its dependencies, OCR resources and model are installed. A public tunnel changes who can reach the application. See [Deployment](#deployment) before sharing an exam.

## Faculty workflow

| Step | What to do | What to verify |
| --- | --- | --- |
| 1. Documents | Enter a title and upload the syllabus and textbooks or notes. Add a template, outcome document and PYQs when available. | Wait for extraction after upload. Check the correct course and semester were selected. |
| 2. Template | Inspect the source beside the detected structure or build a pattern manually. | Check numbering, marks, OR boundaries, instruction rows and language versions. |
| 3. Syllabus | Review units, headings and topics. | Correct merged units and assign missing topics before generation. |
| 4. Outcomes | Inspect course outcomes (COs) and links to programme outcomes (POs) and programme-specific outcomes (PSOs). | Confirm suggestions against the actual statements and approve mappings. |
| 5. Pattern | Set available questions, attempt counts, marks, types and difficulty. Save a reusable template if appropriate. | Compare calculated attempted marks with the printed total. Run Coverage and Preflight. |
| 6. Editor | Generate, inspect evidence, revise questions and answers, then review translations and export. | Check both the student paper and faculty key, including pagination. |

For example, **answer any 7 of 10 at 2 marks each** requires 10 generated questions and contributes 14 attempted marks. For two complete alternatives separated by OR, count one branch. If the calculated paper totals 52 and the header says 50, resolve the discrepancy against the original paper before approval.

## How retrieval-augmented generation works

The diagram follows the data from upload to export. The upper half runs during document analysis. The lower half repeats for each question slot, meaning one question or subquestion to be written.

```mermaid
flowchart TD
    subgraph Ingest["1. Upload and analyse"]
        Books["Textbooks and notes"] --> Extract["Extract page text or use OCR"]
        Extract --> Clean["Remove repeated edges and detect chapters"]
        Clean --> Chunk["Split within each page<br/>220 words, stride 185"]
        Chunk --> DB[("SQLite chunks<br/>project, source, text")]
        Syllabus["Syllabus"] --> Topics["Units, headings and topics"]
        Template["Exam template or manual pattern"] --> Rules["Groups, choices and marks"]
        Outcomes["Outcome document"] --> CO["CO statements and mappings"]
        PYQ["Previous papers"] --> History["Past questions and style cues"]
    end
    subgraph Plan["2. Prepare a generation job"]
        Topics --> Slot["Faculty-reviewed slot<br/>topic, marks, type, difficulty and Bloom level"]
        Rules --> Slot
        CO --> Slot
        DB --> Index["In-memory TF-IDF index"]
    end
    subgraph Generate["3. Repeat for each slot"]
        Slot --> Search["Search topic and heading<br/>up to 20 candidates"]
        Index --> Search
        Search --> Rank["Remove duplicates, check topic alignment<br/>and rank evidence"]
        History --> Rank
        Rank --> Enough{"Relevant passages?"}
        Enough -->|No| Review["Review topic or add notes"]
        Review --> Search
        Enough -->|Yes| Prompt["Selected excerpts, slot rules and avoid list"]
        History --> Prompt
        Prompt --> Model["Local Ollama / Qwen<br/>question, answer and marking steps"]
        Model --> Check{"Check evidence, marks,<br/>originality and format"}
        Check -->|Retry available| Prompt
        Check -->|Save result or flag issue| Draft[("Project drafts and job progress")]
    end
    Draft --> Faculty["Faculty review, corrections and translation approval"]
    Faculty --> Audit{"Final audit"}
    Audit -->|Resolve issues| Faculty
    Audit -->|Approved| Export["Student paper and faculty outputs<br/>PDF, Word or ZIP"]
```

### 1. Extract and index the material

- **Reference documents.** `app.py:text_pages` reads native PDF text first. For a PDF page with fewer than 30 stripped characters and embedded images, it tries OCR. TXT and DOCX references each produce one logical block. A DOCX page label therefore cannot establish a physical Word page number.
- **Exam templates.** `docengine.py` uses layout coordinates, table boundaries, line grouping and conditional OCR. Scans may need deskewing and grid removal. Windows OCR can provide a second reading for English scans. Review disagreements about numbers and choice words against the image.
- **Cleanup.** `studio_v3.clean_pages` suppresses repeated page edges and skips pages whose first line exactly matches selected headings such as “Index” or “Copyright”. The indexer carries forward detected chapter, unit or module headings and highlights subheadings such as examples and exercises.
- **Chunking.** A passage contains up to 220 words. The next starts 185 words later, giving 35 words of overlap between full windows. Windows restart on each page. SQLite stores the project ID, text and a source label with the original filename, one-based page and detected chapter when available.

A 1,000-page PDF is processed page by page. Empty pages contribute no passages. A high passage count alone cannot establish full coverage. Check a distinctive topic near the end of the book in **Faculty tools → Coverage** and inspect the cited PDF page. The PDF viewer's page number may differ from the number printed in the book.

### 2. Choose a topic and retrieve evidence

The generation job loads the project's saved passages and builds a searchable TF-IDF matrix. The vectorizer uses individual words and adjacent word pairs, English stop-word filtering and sublinear term frequency. Retrieval runs locally without an embedding service. Qwen receives selected excerpts instead of the entire textbook.

The generator uses the assigned topic or tries to match the original question to syllabus topics in the assigned module. An unresolved topic can stop that slot. Fix the assignment in Syllabus or the editor. A missing CO catalog limits outcome review.

`examplan.retrieve` searches with the topic and heading, using module context and any preferred chapter. It takes up to 20 candidates, removes identical normalized passages and rejects passages without topic alignment. It then adds the following ranking contributions.

| Ranking factor | Maximum points |
| --- | ---: |
| Topic vocabulary overlap | 30 |
| TF-IDF similarity | 20 |
| Topic and heading wording | 15 |
| Course outcome wording | 15 |
| Chapter relevance or faculty preference | 10 |
| Question-type cues, such as calculation examples | 5 |
| Previous-question wording | 5 |

These weights rank passages. They do not measure the probability that an answer is correct. Synonyms, OCR errors and translated terms can reduce recall. If evidence is weak, inspect the text, choose a better chapter or attach missing notes and rerun coverage.

### 3. Generate and check one question

The supervisor coordinates **13 specialist roles plus the supervisor**. These are workflow responsibilities sharing a local model. Some use deterministic Python checks, and some call Qwen sequentially.

| Stage | Roles | Result |
| --- | --- | --- |
| Context | Documents, pattern, syllabus, outcomes, previous papers, textbook | Reuse extracted records and flag inconsistencies |
| Planning | Blueprint, retrieval | Select constraints and supporting excerpts |
| Drafting | Question writer, answer writer | Produce the question, model answer and marking steps |
| Review | Examiner, translation, final audit | Check the slot, optional language versions and paper-level consistency |

Short theory-style questions worth up to three marks use a compact prompt with one excerpt. Other paths can select up to four excerpts. The prompt also includes relevant constraints and questions to avoid. Generation defaults to three attempts and can change or shorten the evidence on retry.

**Example.** For a hard situation-based MCQ on cloud deployment, enter a scenario such as “A hospital must keep patient records on site while scaling its public appointment portal during peak demand.” The prompt asks for a decision involving competing requirements. Inspect all four choices, the keyed answer, the explanation and the supporting passage. A separate solver pass can flag disagreement. Regenerating distractors preserves the stem and keyed answer. Regenerate the whole MCQ if the key itself is wrong.

### 4. Inspect, revise and export

1. Open **Agent activity** for job progress. Use **Resume unfinished** after interruptions and inspect failed replacements before final export.
2. In **Editor → Questions → Generation evidence**, compare the excerpts, ranking factors, closest question and marking steps with the original source. Word overlap can miss factual errors. Check calculations, diagrams and Bloom level manually.
3. Review question bank entries, revisions and sets A/B/C where used. Compare attempted marks, coverage, difficulty and repeated questions across sets.
4. For Gujarati or Hindi, check protected terms, numbers, MCQ options and answer keys alongside the English source. Review translations again after edits.
5. Check header artwork, identification boxes, signatures and instructions. A scanned panel may already contain printed boxes. Disable that panel before replacing them with editable fields.
6. Run the final audit. Preview PDF and Word separately. Keep answer keys, marking schemes, outcome reports and evidence bundles private. Evidence files can contain textbook excerpts and earlier exam questions.

## Worked example — a 50-mark Cloud Computing paper

This illustrative blueprint shows how the number of generated slots differs from the number of answers a student writes. It is a custom example, not a transcription of a university paper.

| Group | Offered | Student instruction | Attempted marks |
| --- | ---: | --- | ---: |
| Q1. Short answers | 10 | Answer any 7 at 2 marks each | 14 |
| Q2. Cloud architecture | 4 | Answer both 6-mark parts of either branch | 12 |
| Q3. Deployment decisions | 4 | Answer both 6-mark parts of either branch | 12 |
| Q4. Applied problems | 3 | Answer any 2 at 6 marks each | 12 |
| **Total** | **21** | **13 answers** | **50** |

For Q2, the valid combinations are **A1 + A2** or **B1 + B2**. Mixing A1 with B2 would change the exam rule. In the preview, check that OR sits between the two complete branches.

### Trace one slot from syllabus to answer key

1. Select **Cloud deployment models** in the syllabus. Assign Q3 A1 six marks and Bloom level L4. Select an outcome that explicitly calls for comparing deployment choices.
2. Choose a hard situation-based question. Supply two constraints, such as keeping clinical records on site while scaling a public booking service during peak demand.
3. Inspect the retrieved evidence. A passage defining public cloud alone cannot justify the entire decision. Look for coverage of private infrastructure, integration and elasticity.
4. An example prompt for the student is “Which deployment model would you choose for the hospital? Explain how it meets each constraint and identify one operational trade-off.”
5. An illustrative rubric awards **1** for the model, **2** for explaining data placement, **2** for scaling the public service and **1** for a justified trade-off. Verify that the answer and references support all six marks.
6. Open the student preview and faculty key separately. Confirm the student sees only the task and the examiner can trace each credited point to supporting material.

## How to read a quality score

The retrieval score ranks **source passages**. The screening score in [examplan.py](examplan.py) evaluates **a generated question and answer**. Each passed check earns its full weight.

| Draft check | Points | What faculty should inspect |
| --- | ---: | --- |
| Topic alignment | 20 | Is the question within the assigned syllabus topic? |
| Evidence for every step | 20 | Does each excerpt actually justify the answer claim? |
| Examiner review | 15 | Did the reviewer flag ambiguity or a factual issue? |
| Outcome overlap | 10 | Does the task assess the intended outcome? |
| Cognitive demand | 10 | Does the reasoning match the Bloom level? A verb match is a fallback. |
| Mark allocation | 10 | Do marking steps add up correctly? |
| Originality | 10 | Is the closest comparison below the 0.60 similarity threshold? |
| Complete wording | 5 | The basic check requires four question words and a nonempty answer. |

Below **75** the screening decision is **Repair**. From **75 to 89** it is **Review**. At **90 or above**, unresolved issues still require review. A high score alone cannot establish factual correctness. For example, a response can share every important term with the source and still reverse the relationship between two concepts.

### Recovery and multiple paper sets

| Action | Expected behaviour |
| --- | --- |
| Generate missing questions | Targets empty eligible slots in the active set. Existing drafts remain in place. |
| Retry failed | Revisits failed slots in the active set and uses each saved task type. |
| Resume unfinished | Uses pending question and answer tasks across sets. Check job history after a restart. |
| Regenerate one slot | An edited question requires explicit replacement. Locked and validated rows are skipped. |
| Generate sets A, B and C | Creates missing sets from the current structure, clears draft content in the new rows and queues eligible work sequentially. |
| Restore a revision | Saves the current project state before applying the selected snapshot. Uploaded files are managed separately. |

For parallel exams, compare both branches of each OR group across sets. Equal total marks can hide differences in difficulty or topic coverage. Check repeated questions manually when the available references cover only a narrow range of topics.

## Application architecture

```mermaid
flowchart LR
    UI["Faculty browser<br/>JavaScript editor and preview"] -->|HTTP| API["FastAPI<br/>app.py"]
    API -->|Save and load| SQL[("SQLite<br/>studio.db")]
    API -->|Originals and OCR cache| Files["Project folders"]
    API -->|Analyse uploads| Parser["PDF, DOCX and OCR extraction"]
    Parser -->|Page passages| SQL
    API -->|Start or resume| Worker["Generation worker<br/>one active job"]
    SQL -->|Project context| Worker
    Worker --> Search["Local TF-IDF retrieval"]
    Search -->|Ranked excerpts| Worker
    Worker -->|Sequential requests| Ollama["Ollama<br/>Qwen 2.5 3B"]
    Ollama -->|Drafts and reviews| Worker
    Worker -->|Checkpoints and results| SQL
    API --> PDF["Print HTML through Edge or Chrome"]
    API --> Word["Editable DOCX via python-docx"]
```

### Where project data lives

The default database is `data/studio.db`. Project files live under `data/<project-id>/`. Changing `QH_DATA_DIR` changes the root for both. A new empty directory opens a separate workspace.

| SQLite tables | Stored information |
| --- | --- |
| `projects`, `chunks` | Project state and searchable passages with source labels |
| `templates` | Saved patterns keyed by template ID and version |
| `generation_jobs`, `job_tasks` | Job snapshots and individual slot statuses |
| `revisions` | Earlier project states available for restoration |
| `question_bank`, `question_usage` | Reusable questions and records of reuse |
| `glossaries`, `reviews` | Terminology and review records |

The live worker and its locks run inside the backend process. SQLite preserves saved progress. After an interruption, check the last completed slot and resume pending work. For troubleshooting, inspect `logs/app.log` and remove private content before sharing logs.

### Windows storage map

These are the paths on the development PC. Other installations can use different drives.

| Location | Contents | When it matters |
| --- | --- | --- |
| `D:\Question_Hive_RAG_Repair\data\studio.db` | Saved papers, extracted passages, templates, job records and other SQLite tables listed above | Restoring the project database |
| `D:\Question_Hive_RAG_Repair\data\<project-id>\` | Uploaded source files and, when created, `ocr_cache.json` | Viewing source pages, reviewing scans and reanalysing documents |
| `D:\Question_Hive_RAG_Repair\logs\app.log` | Backend diagnostics | Investigating extraction and generation failures |
| `D:\Question_Hive_RAG_Repair\temp\` | Temporary rendering files | Troubleshooting PDF creation |
| `D:\AI\Models\` | Ollama model library, configured through `OLLAMA_MODELS` | Moving models or estimating disk usage |
| Browser download location | PDF, DOCX and ZIP files saved by the user | Finding exported papers and protecting answer keys |

**What survives a restart?** SQLite and the project folders retain the saved material. The TF-IDF search matrix is built in memory from stored passages. Ollama keeps model files on disk and loads weights into GPU or system memory for inference. An idle model can leave VRAM while remaining installed. Check `ollama list` before downloading anything again.

Ollama manages the files inside `blobs`, `manifests`, `manifests-v2` and `metadata` on this PC. Avoid renaming individual files. When migrating offline, stop Ollama and copy the entire model library separately from the Question Hive data directory. Configure `OLLAMA_MODELS` for the account running Ollama, restart Ollama and verify the library with `ollama list`. See the [Ollama storage FAQ](https://docs.ollama.com/faq#where-are-models-stored).

### Model choices for the 6 GB GTX 1660 Ti

| Ollama tag | Local status | Suggested evaluation |
| --- | --- | --- |
| `qwen2.5:3b` | Installed, 1.9 GB on disk | Baseline for this project. Previously passed a local inference test. |
| `qwen2.5:1.5b` | Installed, 986 MB on disk | Smaller option for quick drafts. Compare accuracy and MCQ distractors with 3B. |
| [llama3.2:3b](https://ollama.com/library/llama3.2:3b) | Optional, untested here | Compare English question writing and structured answer output at a similar parameter count. |
| [qwen2.5:7b](https://ollama.com/library/qwen2.5:7b) | Optional, untested here | Evaluate complex questions if memory permits. CPU offload or slower generation is possible. |

Disk size does not predict total VRAM use. Runtime buffers, context and other applications also use memory. The current generation client requests a 4,096-token context. Use a local instruction-following model that can return the requested JSON. Embedding-only models cannot write the questions.

**Selecting a model.** In System Status, choose an installed tag and run the inference test. The selection lasts for the backend process. To select 3B on every launch, set `QH_MODEL` in your launcher before starting the app. If the requested tag is missing, the automatic picker prefers the first available Qwen chat model, then another non-embedding model. This can select 1.5B when both are installed.

```powershell
# Inspect installed models, currently loaded models and the configured directory.
ollama list
ollama ps
$env:OLLAMA_MODELS
ollama show qwen2.5:3b
```

Before switching a live paper, duplicate it and test the same short answer, hard scenario MCQ and translated question with each candidate. Compare answer correctness, passage support, valid JSON, translation quality, elapsed time and GPU placement. The built-in inference test only establishes that the model can respond.

## API reference

Open the local [interactive API documentation](http://127.0.0.1:8765/docs) while the server is running. Replace `{id}` with the project ID. Row index `{i}` starts at zero and can differ from printed question numbers.

| Method and route | Purpose |
| --- | --- |
| `GET /api/health` | Inspect Ollama connectivity, selected and loaded models, GPU, OCR and the last test |
| `POST /api/health/test` | Run actual inference and record timing |
| `GET /api/projects` | List project summaries |
| `GET /api/templates` | List saved exam patterns |
| `GET /api/p/{id}/pattern/match` | Find similar templates for faculty review |
| `GET /api/p/{id}/coverage` | Inspect syllabus and reference coverage |
| `GET /api/p/{id}/generation/preflight` | Identify readiness issues before generation |
| `POST /api/p/{id}/generate` | Start generation for eligible slots |
| `GET /api/p/{id}/generation/jobs` | Read saved job history |
| `POST /api/p/{id}/job/cancel` | Request cancellation of the current job |
| `POST /api/p/{id}/generation/resume` | Continue unfinished tasks |
| `GET /api/p/{id}/evidence/{i}` | Inspect a slot's generation evidence |
| `GET /api/p/{id}/sets/compare` | Compare the project's paper sets |
| `GET /api/p/{id}/audit/final` | Combine paper and answer-key export issues with the academic report |
| `POST /api/p/{id}/export/bundle` | Build a ZIP of selected outputs |

### Read-only project check in PowerShell

Run the first two lines to find the intended project. Replace the placeholder with its ID before running the remaining commands. These calls do not start generation.

```powershell
$qhBase = 'http://127.0.0.1:8765/api'
Invoke-RestMethod "$qhBase/projects" | ForEach-Object { $_ } | Select-Object id, title
$projectId = 'REPLACE_WITH_PROJECT_ID'
Invoke-RestMethod "$qhBase/p/$projectId/generation/preflight"
Invoke-RestMethod "$qhBase/p/$projectId/coverage"
Invoke-RestMethod "$qhBase/p/$projectId/audit/final"
```

## Code map

| Files | Responsibility |
| --- | --- |
| [app.py](app.py), [index.html](index.html), [public](public/) | FastAPI routes, ingestion, SQLite access, browser UI and generation jobs |
| [docengine.py](docengine.py), [layouts.py](layouts.py), [marks.py](marks.py) | Document geometry, layout and marks rules |
| [generator.py](generator.py), [examplan.py](examplan.py), [supervisor.py](supervisor.py) | TF-IDF search, ranking, prompts, checks and orchestration |
| [llm.py](llm.py), [coengine.py](coengine.py), [languages.py](languages.py) | Ollama client, outcomes and translation |
| [studio_v2.py](studio_v2.py), [studio_v3.py](studio_v3.py), [academic.py](academic.py) | Extended studio workflows and academic analysis |
| [wordexport.py](wordexport.py), [public/studio.js](public/studio.js) | Editable Word output and browser preview |

See the [2.0 notes](QUESTION_HIVE_2.md), [3.0 notes](QUESTION_HIVE_3.md) and [academic generation guide](QUESTION_HIVE_4.md) for additional details.

## Verification

From the project directory after setup, run the automated suite against an isolated data folder.

```powershell
$env:QH_DATA_DIR = Join-Path $env:TEMP ("qh-tests-" + [guid]::NewGuid())
.\.venv\Scripts\python.exe -m unittest discover -v
Remove-Item Env:QH_DATA_DIR
```

The long-document fixture checks retrieval from a synthetic final page. For a live acceptance check, upload a known syllabus and book, generate one short question and one scenario MCQ, verify their references against the source, then compare the student PDF and faculty Word key. Confirm the student copy hides the correct answer.

## Deployment

### 1. Prepare a Windows host

Use 64-bit Python 3.12, Ollama and Chrome or Edge for PDF export. The existing setup uses Qwen 2.5 3B on a GTX 1660 Ti with 6 GB VRAM. Install Tesseract for scans and the relevant language data for regional OCR. Ensure the browser and Word have fonts for the selected scripts.

```powershell
git clone https://github.com/SMVINAYKUMAR2341/QuestionHive.git
Set-Location QuestionHive
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama list
```

Skip cloning for an existing checkout. Start the Ollama desktop app or run `ollama serve` in a separate terminal if the service is stopped. Only run `ollama pull qwen2.5:3b` if the model is missing and you want to download it.

### 2. Start the application

```powershell
$env:QH_MODEL = 'qwen2.5:3b'
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8765 --workers 1
```

Open [Question Hive](http://127.0.0.1:8765/) and select **System Status → Run inference test**. Alternatively, run [Start.bat](Start.bat) for the Windows launcher. Use one backend worker because model locking and active job state are process-local.

| Setting | Purpose |
| --- | --- |
| `QH_MODEL` | Preferred installed Ollama model |
| `OLLAMA_HOST` | Ollama HTTP address, default `127.0.0.1:11434` |
| `QH_DATA_DIR` | Persistent storage, default `data` under the project root |
| `QH_OCR_LANG` | Template OCR language, default `eng`. Use installed codes such as `guj` or `hin` |
| `QH_NO_BROWSER=1` | Skip automatic browser launch when running app.py |

### 3. Verify readiness

Run these commands in another PowerShell window.

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/health
Invoke-RestMethod http://127.0.0.1:8765/api/health/test -Method Post -ContentType application/json -Body '{}'
ollama ps
```

Check the selected model, a successful test response and the loaded model list. Ollama can unload idle models. The first request may take longer while weights load. If the test fails, check Ollama connectivity and `logs/app.log`. A successful homepage request alone only verifies the web server.

### 4. Share a temporary demonstration

**Anyone with the link may access or modify projects through the app.** Use an isolated demo data folder with sample documents. Set `QH_DATA_DIR` before launching the backend in step 2. Never expose confidential exam materials or the Ollama port.

With cloudflared installed and local checks passing, run in another terminal:

```powershell
cloudflared tunnel --url http://127.0.0.1:8765
```

Open the generated HTTPS address and check its `/api/health` endpoint. Keep both processes running. Ctrl+C in the tunnel terminal ends sharing. A new tunnel usually receives a new address.

| Symptom | Check |
| --- | --- |
| DNS lookup fails | Confirm the tunnel is active and use its current hostname. Run `Resolve-DnsName` with just that hostname. |
| 502 Bad Gateway | Wait for local startup and verify port 8765 responds. |
| 403 Forbidden host | Check the host and browser Origin against the guard in app.py. Preserve the public hostname through the tunnel. |
| Blank page | Check browser network errors for JavaScript and API requests, then hard-refresh. |

### 5. Operate a persistent installation

For faculty use, keep the app on a trusted host with a persistent local disk. Run Ollama and one backend instance under supervised startup. Keep SQLite and the entire project directory tree under `QH_DATA_DIR` together. For a consistent offline backup, stop writes and copy that directory, including `studio.db` and project uploads. Verify restoration in a separate folder.

For remote access, place an authenticated HTTPS reverse proxy or private access gateway in front of the loopback server. Configure the exact trusted hostname and matching HTTPS origin in the application guard before using a custom domain. Restrict direct access to the backend and Ollama. Confirm that anonymous requests are denied and test upload, generation, save and export through the gateway before sharing with faculty.
