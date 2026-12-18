# Set up and run on a Mac

## 1. Unzip and open a terminal in the folder
```bash
cd ~/Downloads/fde-academy-hackathon-ragnarok     # wherever you unzipped it
```

## 2. Python 3.12 and a virtual environment
```bash
python3 --version            # 3.11 or 3.12 is fine. If missing: brew install python@3.12
python3 -m venv .venv
source .venv/bin/activate
pip install -r app/requirements.txt
pip install -r app/requirements-embeddings.txt     # optional: semantic search (downloads ~130 MB once)
```

## 3. Keys
```bash
cp app/.env.example app/.env
open -e app/.env
```
Fill in:
- `OPENROUTER_API_KEY` – your existing OpenRouter key. Used for answers and for reading scans and images.
- `GROQ_API_KEY` – free at console.groq.com. Used to transcribe the call recording and spoken questions.
- `GEMINI_API_KEY` – optional fallback (aistudio.google.com).
- `SIU_PDF_PASSWORD` – only if you decide the SIU report may be opened.

`app/.env` is in `.gitignore`. Never commit it.

Check which models answer with your keys:
```bash
python app/check_models.py
```
The first model, `google/gemini-2.5-flash`, is paid but very cheap (a few cents for the whole night); it needs a few dollars of OpenRouter credit. Without credit it fails at once and the free models are used instead (free models allow about 20 requests a minute and 200 a day).

## 4. Start the assistant
```bash
python app/app.py
```
The first start reads every file (about a minute with keys, because the audio is transcribed); later starts take seconds.
- Chat page with voice: http://localhost:8000/  (use Chrome for the microphone)
- API docs to try /ask: http://localhost:8000/docs
- Health and model errors: http://localhost:8000/health

## 5. Score it (second terminal, same folder, `source .venv/bin/activate` first)
```bash
python tools/runner.py --url http://127.0.0.1:8000/ask --questions scenarios/questions.jsonl --out answers.jsonl
python tools/score.py --scorecard SCORECARD.md
```
Own tests and retrieval test:
```bash
python tools/runner.py --url http://127.0.0.1:8000/ask --questions eval/questions.jsonl --out own.jsonl
python tools/score.py --key eval/key.jsonl --answers own.jsonl
python eval/retrieval_eval.py
```

## 6. Docker (optional check)
```bash
docker build -t lanesure .
docker run --env-file app/.env -p 8000:8000 lanesure
```

## 7. Deploy on Vercel
Run the app locally once with your keys first (step 4): it writes the OCR, transcript and index files into `app/cache/`, and those get deployed with the code so Vercel starts fast.
```bash
npm i -g vercel
vercel login
vercel              # first deploy: accept the defaults, framework "Other"
```
Then in the Vercel dashboard: Project → Settings → Environment Variables, add `OPENROUTER_API_KEY`, `GROQ_API_KEY` (and the others you use), and redeploy with `vercel --prod`.
Your endpoint is `https://<project>.vercel.app/ask`, the chat page is `https://<project>.vercel.app/`.

## If something fails
- `/health` shows `recent_model_errors`: a model ID was retired or rate-limited. Change `LLM_CHAIN` in `app/.env` (format `base_url|model|KEY_NAME`, comma-separated).
- To run without any model (tests only): `OFFLINE=1 python app/app.py`.
