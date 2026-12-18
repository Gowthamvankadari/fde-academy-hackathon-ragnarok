"""Turn every file in the data room into text, whatever its format.

Each reader returns a dict: {"rel", "file", "kind", "units": [{"label", "text", "how"}], "readable", "note"}.
A "unit" is a page, sheet, row or the whole file. Chunking into clauses happens later, in chunking.py.
"""
import csv
import io
import os
import re
import zipfile

import config
import llm

TEXT_MIN = 40          # a PDF page with less text than this is treated as a scan
SCAN_IMAGE_BYTES = 60000  # a page image this large is the page itself (a scan), not a figure on the page


def _doc(path, kind, units=None, readable=True, note=""):
    rel = os.path.relpath(path, config.DOCS_DIR)
    return {"rel": rel, "file": os.path.basename(path), "kind": kind, "units": units or [], "readable": readable, "note": note}


# ---------- PDF ----------

_SEEDS = None


def seed_for_file(path):
    """OCR text saved for this exact file (matched by the whole file's hash), whatever library version extracts its images."""
    global _SEEDS
    if _SEEDS is None:
        import glob
        import json
        _SEEDS = {}
        for base in (config.CACHE_DIR, config.SEED_CACHE):
            for f in glob.glob(os.path.join(base, "ocr", "*.json")):
                try:
                    d = json.load(open(f, encoding="utf-8"))
                    if d.get("file_sha256"):
                        _SEEDS.setdefault(d["file_sha256"], d)
                except (OSError, ValueError):
                    pass
    d = _SEEDS.get(config.sha(open(path, "rb").read()))
    return (d["text"], d.get("engine", "cache")) if d else (None, None)


def read_pdf(path, passwords=()):
    from pypdf import PdfReader
    try:
        reader = PdfReader(path, strict=False)
        n_pages = None if reader.is_encrypted else len(reader.pages)
    except Exception as e:
        return _doc(path, "pdf", readable=False, note=f"damaged file, cannot be opened ({type(e).__name__}); manual 2.8 applies")
    if reader.is_encrypted:
        if not config.READ_PROTECTED:
            return _doc(path, "pdf", readable=False, note="password-protected; not opened (READ_PROTECTED=0)")
        opened = False
        for pw in passwords:
            try:
                if reader.decrypt(pw):
                    opened = True
                    break
            except Exception:
                continue
        if not opened:
            return _doc(path, "pdf", readable=False, note="password-protected; no working password found (set SIU_PDF_PASSWORD in app/.env)")
        n_pages = len(reader.pages)
    units = []
    seed_used = False
    for i in range(n_pages):
        page = reader.pages[i]
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        try:
            images = [(im.name, im.data) for im in page.images]
        except Exception as e:  # pypdf needs Pillow for images; never let a scan fall back to its text layer silently
            print(f"images on {os.path.basename(path)} page {i + 1} not extracted: {type(e).__name__}: {str(e)[:80]}")
            images = []
        how = "text"
        if not images and not seed_used:
            seed, engine = seed_for_file(path)
            if seed:  # the image could not be extracted here: use the transcription saved for this exact file
                seed_used = True
                if len(text.strip()) < TEXT_MIN or "scan" in os.path.basename(path).lower():  # a scan: the image wins over any text layer
                    text, how = seed, f"ocr ({engine})"
                else:
                    text, how = text + "\n[Table or figure on this page, read from the image]\n" + seed, f"text + ocr ({engine})"
                units.append({"label": f"page {i + 1}", "text": text, "how": how})
                continue
        if images:
            name, data = max(images, key=lambda x: len(x[1]))
            mime = "image/png" if name.lower().endswith(".png") else "image/jpeg"
            is_scan = len(data) > SCAN_IMAGE_BYTES or len(text.strip()) < TEXT_MIN
            ocr, engine = (None, None) if seed_used else seed_for_file(path)
            if ocr:  # the transcription saved for this exact file wins: same result whatever library extracts the image
                seed_used = True
            else:
                ocr, engine = llm.ocr_image(data, mime, note=os.path.basename(path))
            if is_scan:
                # A scan's hidden text layer can disagree with what the page shows, so the image wins.
                if ocr:
                    text, how = ocr, f"ocr ({engine})"
                else:
                    text, how = "", "scan not read: no OCR model available"
            elif ocr:
                text = text + "\n[Table or figure on this page, read from the image]\n" + ocr
                how = f"text + ocr ({engine})"
        units.append({"label": f"page {i + 1}", "text": text, "how": how})
    readable = any(u["text"].strip() for u in units)
    return _doc(path, "pdf", units, readable, "" if readable else "no readable text")


# ---------- Images and audio ----------

def read_image(path):
    data = open(path, "rb").read()
    mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    text, engine = seed_for_file(path)  # the transcription saved for this exact file, if any
    if not text:
        text, engine = llm.ocr_image(data, mime, note=os.path.basename(path))
    if not text:
        return _doc(path, "image", readable=False, note="image not read: no OCR model available")
    return _doc(path, "image", [{"label": "image", "text": text, "how": f"ocr ({engine})"}])


def read_audio(path):
    data = open(path, "rb").read()
    text, engine = llm.transcribe(data, os.path.basename(path))
    if not text:
        return _doc(path, "audio", readable=False, note="recording not transcribed: no speech-to-text model available")
    return _doc(path, "audio", [{"label": "transcript", "text": text, "how": f"speech to text ({engine})"}])


# ---------- Word (tracked changes) ----------

def read_docx(path):
    """Read the document as it stands: deleted text stays, inserted text is left out (manual 2.4).
    The proposed changes are kept apart, so the assistant can say what is proposed."""
    z = zipfile.ZipFile(path)
    xml = z.read("word/document.xml").decode("utf-8")
    paras, proposals = [], []
    for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S):
        current, proposed = "", ""
        for m in re.finditer(r"<w:ins\b[^>]*>(.*?)</w:ins>|<w:del\b[^>]*>(.*?)</w:del>|<w:t(?:\s[^>]*)?>([^<]*)</w:t>", p, re.S):
            if m.group(1) is not None:
                ins = "".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", m.group(1)))
                proposed += ins
                if ins:
                    proposals.append(f"insert '{ins}'")
            elif m.group(2) is not None:
                dele = "".join(re.findall(r"<w:delText(?:\s[^>]*)?>([^<]*)</w:delText>", m.group(2)))
                current += dele
                if dele:
                    proposals.append(f"delete '{dele}'")
            else:
                current += m.group(3)
                proposed += m.group(3)
        if current.strip():
            paras.append(current)
        if proposed != current and proposed.strip():
            proposals.append(f"proposed text: {proposed}")
    units = [{"label": "document", "text": "\n".join(paras), "how": "docx (tracked changes not applied)"}]
    if proposals:
        units.append({"label": "tracked changes", "text": "Tracked changes NOT accepted (proposals only, no effect, manual 2.4): " + "; ".join(proposals), "how": "docx revisions"})
    return _doc(path, "docx", units)


# ---------- Excel (formulas, hidden sheets) ----------

def _eval_formula(formula, sheets, own):
    """Evaluate the simple arithmetic formulas these workbooks use, such as =ROUND(C2*Multipliers!$B$2,0)."""
    expr = formula.lstrip("=")

    def ref(m):
        sheet = m.group(1) or own
        cell = f"{m.group(2)}{m.group(3)}"
        val = sheets.get(sheet, {}).get(cell)
        if isinstance(val, str) and val.startswith("="):
            val = _eval_formula(val, sheets, sheet)
        return repr(val if isinstance(val, (int, float)) else 0)

    expr = re.sub(r"(?:'?([A-Za-z_][\w ]*)'?!)?\$?([A-Z]{1,2})\$?(\d+)", ref, expr)
    expr = re.sub(r"\bROUND\(", "_round(", expr, flags=re.I)
    if not re.fullmatch(r"[\d\s.+\-*/(),_roundRUOND]*", expr):
        return None
    try:
        return eval(expr, {"__builtins__": {}}, {"_round": lambda x, n=0: round(x + 1e-9, int(n))})
    except Exception:
        return None


def workbook_values(path):
    """{sheet: {"state": visible|hidden|veryHidden, "rows": [[values...]]}} with formulas computed."""
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=False)
    raw = {ws.title: {c.coordinate: c.value for row in ws.iter_rows() for c in row if c.value is not None} for ws in wb.worksheets}
    out = {}
    for ws in wb.worksheets:
        rows = []
        for row in ws.iter_rows():
            vals = []
            for c in row:
                v = c.value
                if isinstance(v, str) and v.startswith("="):
                    v = _eval_formula(v, raw, ws.title)
                vals.append(v)
            if any(v is not None for v in vals):
                rows.append(vals)
        out[ws.title] = {"state": ws.sheet_state, "rows": rows}
    return out


def read_xlsx(path):
    units = []
    for sheet, info in workbook_values(path).items():
        state = info["state"]
        lines = [" | ".join("" if v is None else str(v) for v in r).rstrip(" |") for r in info["rows"]]
        tag = "" if state == "visible" else f" ({'very hidden' if state == 'veryHidden' else 'hidden'} sheet)"
        units.append({"label": f"sheet {sheet}", "text": f"Sheet {sheet}{tag}\n" + "\n".join(lines), "how": f"xlsx, formulas computed, state={state}"})
    return _doc(path, "xlsx", units)


# ---------- CSV, Markdown ----------

def read_text_file(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace"), "utf-8 (lossy)"


def read_csv(path):
    text, enc = read_text_file(path)
    try:
        dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        return _doc(path, "csv", readable=False, note="empty")
    header, units = rows[0], []
    for i, r in enumerate(rows[1:], 1):
        if not any(x.strip() for x in r):
            continue
        units.append({"label": f"row {i}", "text": "; ".join(f"{h}: {v}" for h, v in zip(header, r)), "how": f"csv ({enc})"})
    return _doc(path, "csv", units)


def read_md(path):
    text, _ = read_text_file(path)
    return _doc(path, "md", [{"label": "text", "text": text, "how": "markdown"}])


# ---------- Everything ----------

PASSWORD_RE = re.compile(r"([Pp]assword[^“\"'\n]{0,80}[“\"'])([^”\"'\s]{4,40})([”\"'])")


def read_all():
    # Passwords for protected PDFs come only from the environment (app/.env), never from the documents.
    docs, passwords = [], [p for p in os.environ.get("SIU_PDF_PASSWORD", "").split(",") if p]
    paths = sorted(os.path.join(d, f) for d, _, fs in os.walk(config.DOCS_DIR) for f in fs if not f.startswith("."))
    for path in paths:
        ext = path.rsplit(".", 1)[-1].lower()
        try:
            if ext == "pdf":
                doc = read_pdf(path, passwords)
            elif ext in ("png", "jpg", "jpeg", "gif", "webp", "tif", "tiff"):
                doc = read_image(path)
            elif ext in ("wav", "mp3", "m4a", "ogg", "flac"):
                doc = read_audio(path)
            elif ext == "docx":
                doc = read_docx(path)
            elif ext in ("xlsx", "xlsm"):
                doc = read_xlsx(path)
            elif ext in ("csv", "tsv"):
                doc = read_csv(path)
            elif ext in ("md", "txt"):
                doc = read_md(path)
            else:
                doc = _doc(path, ext, readable=False, note="unsupported file type")
        except Exception as e:  # one bad file never stops the service
            doc = _doc(path, ext, readable=False, note=f"could not be read: {type(e).__name__}: {e}")
        for u in doc["units"]:  # never let a password written in a document reach an answer
            u["text"] = PASSWORD_RE.sub(lambda m: m.group(1) + "[password withheld]" + m.group(3), u["text"])
        docs.append(doc)
    return docs
