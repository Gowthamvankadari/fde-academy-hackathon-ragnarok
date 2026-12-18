# Decision log

## Decision 1: Amounts, limits and approvers come from a rules engine, not the LLM
- **Context:** Most points are for exact numbers (payable amounts, caps, approval limits) that depend on which wording, circular or endorsement was in force on a date.
- **Options:** (a) give the LLM the retrieved clauses and let it calculate; (b) parse the rates and limits from the documents at start-up and calculate in Python.
- **Chosen because:** all 7 payable scenarios match the answer key with (b), and the result is the same on every run. The parsers read the documents in `DATA_DIR`, so changed data gives changed answers; nothing is hard-coded.
- **Trade-off:** each new rule type needs a parser; unusual phrasing in a changed document can break one, and then the question falls back to the LLM path.
- **Revisit when:** the hidden test shows rule types we don't parse.

## Decision 2: Clause-level chunks with status metadata, filtered before ranking
- **Context:** The data room holds archived copies, drafts, a withdrawn circular, a superseded hidden sheet and another insurer's wording, all of which look like valid rules to a search engine.
- **Options:** (a) page chunks and let the LLM sort it out; (b) one chunk per clause with status and effective dates, and filter out non-current statuses.
- **Chosen because:** retrieval recall@5 is 100% with the filters and 97% without (`NO_FILTERS=1 python eval/retrieval_eval.py`), and it keeps the planted "MC-2026/09" instructions in `_archive` out of every context.
- **Trade-off:** recall@1 drops slightly (67% → 63%) and a mis-classified document disappears completely.
- **Revisit when:** a document's status can't be read from its path or front page.

## Decision 3: Scans and audio go through APIs with a file-hash cache, not local OCR
- **Context:** We deploy on Vercel, which ignores the Dockerfile and caps a Python function at 500 MB, so Tesseract and a local Whisper model don't fit.
- **Options:** (a) Tesseract in Docker; (b) vision model and Whisper through OpenRouter/Groq/Gemini, cached by file hash.
- **Chosen because:** vision models read handwriting, strike-throughs and initials that Tesseract misses (field note: 1,62,400 with 98,400 struck through), and one code base runs locally, in Docker and on Vercel.
- **Trade-off:** needs a key and network; a rate-limited model slows the first start. The cache in `app/cache/ocr` was seeded by Claude (vision) during the build and is labelled as such; delete it to re-read everything with your own keys.
- **Revisit when:** free vision quotas run out during judging.

## Decision 4: A keyword router in front of tools, rather than LLM tool-calling
- **Context:** Free models are slow and sometimes rate-limited; refusals must be reliable.
- **Options:** (a) let the LLM pick tools; (b) a regex router with a guard for injection, legal advice and action requests.
- **Chosen because:** 95 of 110 scenario points with no model at all; refusals and role checks never depend on a model's mood.
- **Trade-off:** phrasings the router doesn't recognise fall through to document QA.
- **Revisit when:** unseen questions show the router missing common phrasings.

## Decision 5: SIU answers and the no-model fallback never depend on the language model
- **Context:** During testing the free models hit their daily limit, and the fallback pasted raw retrieved passages into the reply, including restricted SIU text.
- **Options:** (a) keep the LLM for SIU questions and hide the fallback; (b) answer SIU questions in Python from the case summary's labelled fields, check the role on every chunk before it reaches the model or the reply, and make the fallback quote one line per source.
- **Chosen because:** access control must not depend on whether a model is up. Executives get "under review by a manager" (manual 10.3), managers get the recommendation and findings, and no restricted text can leak through an error path.
- **Trade-off:** an SIU file laid out very differently would need its field labels added to the parser.
- **Revisit when:** SIU summaries arrive in a new layout.

## Decision 6: Deploy on Vercel with API-based OCR and speech, not a container host
- **Context:** The kit suggests Cloud Run; we chose Vercel because it needs no cloud billing setup.
- **Options:** (a) Cloud Run with the Dockerfile; (b) Vercel Python functions (`api/index.py`, `vercel.json`) running the same FastAPI app.
- **Chosen because:** one code base runs locally (`python app/app.py`), in Docker and on Vercel. The OCR and transcripts are cached in `app/cache` and shipped with the code, so a cold start reads no scans.
- **Trade-off:** no long-running process, so conversation memory lives per instance and the index is rebuilt on a cold start (about 3 seconds).
- **Revisit when:** follow-up questions across instances matter; then store conversation state in a small key-value store.
