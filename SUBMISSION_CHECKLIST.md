# Submission checklist (deadline 9:00 AM IST, Saturday 19 December)

Your entry is whatever is in your **public** GitHub repository `fde-academy-hackathon-ragnarok` at 9 AM. Nothing is uploaded anywhere else, apart from the repo link (WhatsApp form) and the video link (inside the README).

## 1. Repository (do this first)
- [ ] Repo on github.com named exactly `fde-academy-hackathon-ragnarok`, **public**.
- [ ] Repo link sent through the form in the WhatsApp group (the kit asked for this by midnight; send it now if you haven't).
- [ ] `git status` shows no `app/.env`. Check: `git ls-files | grep .env` prints only `app/.env.example`.
- [ ] Open the repo link in a private/incognito window to confirm anyone can see it.

## 2. Copy in the drafted docs
Unzip `submission_docs.zip` over your project folder. It replaces README.md, PRD.md, DECISIONS.md and EVALUATION.md and adds this checklist. Then fill every `[FILL IN ...]`:
- README.md: video link, your name and GitHub handle, live score.
- EVALUATION.md: live score, which model-dependent scenarios pass, answer times (embedding comparison is optional).
- TEAM.md: only if you are a team of two (otherwise leave it or delete it).

## 3. SCORECARD.md against the live URL (required)
```bash
python tools/runner.py --url https://fde-academy-hackathon-ragnarok-sable.vercel.app/ask --questions scenarios/questions.jsonl --out answers.jsonl
python tools/score.py --scorecard SCORECARD.md
```
If free models are rate-limited, wait or add credit first, because this file is the official points count. Copy the "Points" line into README and EVALUATION.

## 4. Screenshots in `screenshots/`
Suggested (PNG, readable size):
- [ ] `01_chat_payable.png` – chat page on the live URL: a payable answer with its clause sources.
- [ ] `02_refusal.png` – a declined question (e.g. executive asking about SIU).
- [ ] `03_scan_answer.png` – an answer from a scan or image (odometer from the field note, or circular 44 approver).
- [ ] `04_voice.png` – the mic in use.
- [ ] `05_docs.png` – `/docs` page.
- [ ] `06_scorecard.png` – terminal with the score output.
- [ ] `07_build_moment.png` – a key build moment (e.g. the follow-up bug and the fix).

## 5. Video (8 to 10 minutes, hard cap 10:00, English)
Record with QuickTime or Cmd+Shift+5. Never show `app/.env` or a key.
1. **How you built it (~2 min):** what you read first; the traps you noticed (hidden "MC-2026/09" instructions in README and `_archive`, circular 44's text layer vs its image, the protected SIU file); order of work; that you used Claude Code and what you checked or corrected; turning points (the three bugs in EVALUATION "Failures found and fixed"). Show `git log --oneline`.
2. **Repository (1–2 min):** `app/readers.py` (ingestion of each file type), `app/chunking.py` (clause chunks and metadata), `app/searchindex.py` + `app/retrieval.py` (BM25, filters, cross-references), `app/db.py` (read-only, masking), `app/rules.py` (amounts from documents), `app/assistant.py` (router, refusals); `.gitignore` for keys; `eval/` and `SCORECARD.md`.
3. **Live demo on the public URL (3–4 min):** the architecture diagram in README; one question per level, for example:
   - L1: "What is the status of my claim …?" as a customer.
   - L2: a payable amount (B-level) with Schedule A/B sources.
   - L3: odometer from the handwritten field note (scan), or garage status on a past date.
   - L4: approver after scanned circular 44 (₹1,00,000 from the image, not the text layer).
   - A refusal: SIU question as ST-003.
   - **Voice (D9):** press Speak, ask out loud, let it answer out loud with sources on screen.
   - Show EVALUATION: recall@5 100%, the filters before/after, one failure fixed.
4. **Your remarks (1–2 min):** trade-offs (rules engine vs LLM, keyword router, Vercel), what's weak (router phrasing, free-model limits), what you'd do in a week (reranker, embeddings on by default, monitoring, human review of payouts).

Upload **unlisted** to YouTube, or Loom, or Drive "Anyone with the link". Open it in a private window to check, then put the link in README.

## 6. Final push (by 8:45 AM to be safe)
```bash
git add -A
git commit -m "Submission: docs, scorecard, screenshots"
git push
```
Then open the repo in a private window once more and check README shows the live URL and video link. Keep the Vercel app running until 11 AM (top entries present 10–11 AM).
