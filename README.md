# LaneSure Claims Desk Assistant

**Built at FDE Academy Hackathon RAGnarök** · FDE Academy Founding Summit, Goa · 18 to 19 December 2026 · Hiring partner: Algoleap

An assistant for LaneSure's motor claims desk. It answers customers, claims executives and claims managers from a messy data room and a read-only claims database. Every answer names the file and clause it comes from, and it declines what a role may not see or do.

| | |
|---|---|
| Live assistant | https://fde-academy-hackathon-ragnarok-sable.vercel.app/ask · chat page with voice: https://fde-academy-hackathon-ragnarok-sable.vercel.app/ · try the API: https://fde-academy-hackathon-ragnarok-sable.vercel.app/docs |
| Video walkthrough | [FILL IN: unlisted YouTube / Loom / Drive link, 8 to 10 minutes] |
| Team | [FILL IN: your name and GitHub handle] |

## What it does

- **Works out amounts from the documents, not the model.** "How much will LaneSure pay on CL-26-…?" picks the policy wording that was in force on the policy's start date, applies depreciation, deductibles, add-ons and caps, and cites each clause.
- **Follows the paper trail.** Circulars that replace other circulars, endorsements that amend a manual section, bulletins that suspend a garage on a date, tracked changes that were never accepted, and a "very hidden" superseded spreadsheet tab.
- **Knows who is asking.** Customers see only their own claims, phone numbers and emails are masked except for managers, Aadhaar is always masked, SIU notes are manager-only, and instructions planted in documents or claim remarks are ignored.

## How it works

```mermaid
flowchart LR
    U([Customer / Executive / Manager]) --> A["POST /ask<br/>(FastAPI)"]
    A --> G{"Guard<br/>injection · legal · actions"}
    G --> R["Router"]
    R --> T["Claim tools<br/>(SQLite, read-only, masked)"]
    R --> K["Rules engine<br/>(rates, limits, approvers parsed from docs)"]
    R --> Q["Document QA<br/>(LLM over retrieved clauses)"]
    K --> I
    Q --> I[("Clause index<br/>BM25 + optional embeddings<br/>status/role filters, cross-refs")]
    I --> D[("Data room<br/>PDF · scans · images · audio · xlsx · docx · csv · md")]
    D -. "OCR / speech via APIs, cached" .-> V["Vision model · Whisper"]
```

1. **Read everything.** Text PDFs with pypdf, scans and images through a vision model, the call recording through Whisper, Word files with their tracked changes kept separate, Excel with formulas evaluated and hidden sheets marked. Results are cached by file hash.
2. **Chunk by clause.** Each chunk is one clause, section, endorsement, circular paragraph, bulletin item or sheet row, with metadata: type, status (current, archived, draft, superseded, withdrawn, other insurer), version, effective dates and who may see it.
3. **Retrieve.** BM25 with insurance synonyms, plus optional fastembed vectors, fused with RRF. Archived, draft, superseded and other-insurer chunks are filtered out, and cross-references (sections, endorsements, circular numbers, defined terms) are followed.
4. **Answer.** Numbers, dates, limits and approvers come from a deterministic rules engine parsed from the documents at start-up, so a changed `DATA_DIR` changes the answers. The LLM is used only for open document questions and must cite sources from the retrieved context.

## Run it on your laptop

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r app/requirements.txt
cp app/.env.example app/.env        # then paste your keys into app/.env
python app/app.py                   # serves http://localhost:8000/ask and the chat page at http://localhost:8000/
```

Optional semantic search: `pip install -r app/requirements-embeddings.txt` (downloads a small model on first start).

Docker: `docker build -t lanesure . && docker run --env-file app/.env -p 8000:8000 lanesure`

Vercel (how the live URL is deployed; the Dockerfile is for container hosts): `vercel --prod` from this folder (uses `api/index.py` and `vercel.json`); add the keys as Environment Variables in the Vercel project.

## Results

| Test | Result |
|---|---|
| RAGnarök scenarios, from [SCORECARD.md](SCORECARD.md) | [FILL IN: points from the run against the live URL] of 110 checked, plus voice (D9) in the video. 95 of 110 with no language model at all. |
| Own tests in `eval/` | 9 of 9 questions (18 of 18 points); retrieval recall@5 100%, recall@1 63% (BM25 only) |

Details in [EVALUATION.md](EVALUATION.md), the product brief in [PRD.md](PRD.md) and the key decisions in [DECISIONS.md](DECISIONS.md).

## Built with

Python 3.12, FastAPI, pypdf, openpyxl, rank-bm25, fastembed (BAAI/bge-small-en-v1.5), OpenRouter free models for text and vision, Groq Whisper for speech, the browser's Web Speech API and speechSynthesis for voice, deployed on Vercel. AI coding tool: Claude Code (Anthropic), which wrote most of the code; I reviewed and tested it, and the decisions are recorded in DECISIONS.md. [FILL IN: anything else you used]

---

*LaneSure General Insurance is a fictional company. Every name, number and record in this repository is synthetic.*
