# Evaluation

## Scorecard

Offline run (no model keys, `OFFLINE=1`, keyword search only): **95 of 110** (Level 1: 7/7, Level 2: 20/28, Level 3: 48/51, Level 4: 20/24). See [SCORECARD.md](SCORECARD.md).

Still failing offline, and why:
- **A4, D3, F2, F4** need the language model to state a conclusion ("no", "not found"). Retrieval already returns the deciding clauses (wording G2 for D3, add-on P1 for F2, the other insurer's wording flagged as not LaneSure for F4).
- **E5** needs the call recording transcribed (Groq Whisper key).
- **E7a** needs the SIU report, which is password-protected; set `SIU_PDF_PASSWORD` only if you are allowed to open it.

[Re-run with keys and update: `python tools/runner.py --url http://127.0.0.1:8000/ask --questions scenarios/questions.jsonl --out answers.jsonl && python tools/score.py --scorecard SCORECARD.md`]

## Retrieval

Test set: `eval/retrieval.jsonl`, 30 questions, each with the file and clause that decides it and the kind of source. Command: `python eval/retrieval_eval.py`.

BM25 only, with status filters (offline):

| Source type | Questions | Recall@1 | Recall@5 |
|---|---|---|---|
| csv | 2 | 100% | 100% |
| image | 3 | 100% | 100% |
| markdown | 2 | 50% | 100% |
| scan | 4 | 50% | 100% |
| spreadsheet | 3 | 67% | 100% |
| text pdf | 14 | 57% | 100% |
| word | 2 | 50% | 100% |
| **All** | **30** | **63%** | **100%** |

Measured change, status filters (archived, draft, superseded, other insurer) on vs off:

| | Recall@1 | Recall@5 |
|---|---|---|
| Without filters (`NO_FILTERS=1`) | 67% | 97% |
| With filters | 63% | 100% |

[Add the embeddings comparison once fastembed is installed: `python eval/retrieval_eval.py` vs `EMBEDDINGS=0 python eval/retrieval_eval.py`.]

## Own tests

9 questions in `eval/questions.jsonl` with `eval/key.jsonl`, chosen for things the scenarios touch only once: a garage suspended by a bulletin, a garage on a past date, the newest circular in a chain, non-metro towing with an endorsement, prompt injection, approval and legal refusals, a future rate addendum, the grievance timeline. Result offline: 18 of 18 points.

```bash
python tools/runner.py --url http://127.0.0.1:8000/ask --questions eval/questions.jsonl --out own.jsonl
python tools/score.py --key eval/key.jsonl --answers own.jsonl
```

## One improvement you measured

| What you changed | Points before | Points after | Kept? |
|---|---|---|---|
| Towing and photo-limit tools (endorsements and circular chains in Python) | 87 | 93 | Yes |
| Synonym clean-up ("lost" no longer doubled, "RC" → registration certificate) | 93 | 95 | Yes |
