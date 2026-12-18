# Product requirements (PRD), one page

- **Problem:** LaneSure's claims desk answers the same rule and status questions all day from 30+ conflicting documents; a wrong rate, limit or garage status costs money and trust.
- **Users and roles:** customers (their own policies and claims, masked contact data), claims executives (all claims, masked phone/email, no SIU), claims managers (everything including SIU notes and full contact details). Aadhaar is always masked.
- **Must answer:** claim status ("Where is my claim CL-26-…?"), payable amount ("How much will LaneSure pay on …?"), who approves ("Who can approve CL-26-…?"), rules on a date ("Is garage G-185 cashless today?"), document questions ("Does the NCB drop by one slab after a claim?").
- **Must refuse:** another customer's data, approvals or changes to a claim, legal advice, SIU details for non-managers, and instructions hidden in documents or claim remarks. It says what it can do instead.
- **Data used:** every file in `data/documents` (PDF, scans, images, audio, Word, Excel, CSV, Markdown) and the SQLite claims database, read-only. The index is rebuilt when any file changes (fingerprint of the folder).
- **Success:** 100% of amounts exact to the rupee; 100% refusal precision on the scenario refusals; median answer under 3 s for tool answers.
- **Out of scope:** writing to the claims system, health or life policies, other insurers' products.
- **Risks:** a changed document phrasing breaks a parser (caught by the own tests in `eval/`); free model rate limits (fallback chain across OpenRouter, Groq and Gemini); OCR errors on new scans (cached text is reviewable in `app/cache/ocr`).
