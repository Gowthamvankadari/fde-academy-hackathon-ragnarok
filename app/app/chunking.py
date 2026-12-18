"""Split each document into clause-level chunks and tag every chunk with metadata.

Metadata on each chunk: doc_type, title, authority (1 = the contract, higher = weaker), status (in_force, draft,
archived, proposed, withdrawn, lapsed, superseded, other_insurer, unreadable), version, effective_from/to, region,
visibility (all, staff, manager), plus the claim, policy and garage numbers the chunk mentions.
"""
import re

import config
from dates import find_date, parse_date

CLAIM_RE = re.compile(r"CL-\d{2}-\d{7}")
POLICY_RE = re.compile(r"LS-PC-\d{2}-\d{6}")
GARAGE_RE = re.compile(r"\bG-\d{3}\b")
NOISE_RE = re.compile(r"Fictional document created|is not a real company\.?$|^Page \d+ of \d+$")

TYPE_PATTERNS = [  # (regex on the relative path, doc_type, authority: 1 strongest)
    (r"policy_wording", "wording", 1), (r"addon", "addon_wording", 1), (r"rate_card_addendum", "rate_addendum", 1),
    (r"circular", "circular", 2), (r"memo", "memo", 2),
    (r"claims_manual|motor_claims", "manual", 3), (r"sop", "sop", 3), (r"surveyor_guidelines", "guidelines", 3),
    (r"labour_rate", "labour_rates", 3), (r"grievance_redressal", "grievance_policy", 3),
    (r"rate_tables", "rate_table", 4), (r"network_garages", "garage_register", 4), (r"bulletin", "bulletin", 4),
    (r"approval_emails", "approval_emails", 3), (r"call_transcripts", "call_transcripts", 5),
    (r"field_note", "field_note", 3), (r"authoris|customer_letters", "letter", 3), (r"recording", "recording", 3),
    (r"siu", "siu", 3), (r"garage_audit", "audit", 3), (r"it_service", "it_export", 6), (r"fax", "fax", 3),
    (r"chat", "chat", 3), (r"faq", "faq", 6), (r"brochure", "brochure", 6), (r"facilities|notice", "notice", 8),
]


def classify(doc):
    rel = doc["rel"].replace("\\", "/")
    low = rel.lower()
    text = "\n".join(u["text"] for u in doc["units"])
    head = text[:400]
    doc_type, authority = "other", 5
    for pat, t, a in TYPE_PATTERNS:
        if re.search(pat, low):
            doc_type, authority = t, a
            break
    meta = {"doc_type": doc_type, "authority": authority, "status": "in_force", "version": None,
            "effective_from": None, "effective_to": None, "region": None, "visibility": "all", "title": doc["file"]}
    others = [m for m in re.findall(r"\b([A-Z][A-Za-z]+ (?:General|Health|Life) Insurance Limited)", head) if not m.startswith("LaneSure")]
    if others or "other_insurer" in low or "different insurer" in head.lower():
        meta.update(status="other_insurer", authority=9,
                    title=f"{doc['file']} (issued by {others[0] if others else 'another insurer'}, not LaneSure)")
    if low.startswith("_archive/") or "/_archive/" in low or low.startswith("archive/"):
        meta["status"] = "archived"
    if (re.search(r"\bDRAFT\b", doc["file"]) or re.search(r"\bDRAFT\b|under review|[Nn]ot approved", head)) and meta["status"] == "in_force":
        meta["status"] = "draft"
    if not doc["readable"]:
        meta["status"] = "unreadable"
    m = re.search(r"[Vv]ersion (\d+(?:\.\d+)?)", head) or re.search(r"_v(\d+)", doc["file"])
    if m:
        meta["version"] = m.group(1)
    m = re.search(r"Effective (\d{1,2} \w+ \d{4})", head)
    if m:
        meta["effective_from"] = str(parse_date(m.group(1)))
    m = re.search(r"\bRegion ([A-Z][a-z]+-\d)", head)
    if m:
        meta["region"] = m.group(1)
    if doc_type == "siu":
        meta["visibility"] = "manager"
    elif doc_type in ("it_export", "approval_emails", "audit"):
        meta["visibility"] = "staff"
    if doc_type == "circular":
        m = re.search(r"Circular\s+(LS/CL/\d{4}/\d+)", text)
        meta["number"] = m.group(1) if m else doc["file"]
        m = re.search(r"Date:\s*(\d{1,2} \w+ \d{4})", text)
        meta["effective_from"] = str(parse_date(m.group(1))) if m else None
        m = re.search(r"lapses on (\d{1,2} \w+ \d{4})", text)
        if m:
            meta["effective_to"] = str(parse_date(m.group(1)))
            if parse_date(m.group(1)) < config.TODAY:
                meta["status"] = "lapsed"
    if doc_type == "bulletin":
        d = find_date(doc["file"])
        meta["effective_from"] = str(d) if d else None
    return meta


# ---------- splitters ----------

CLAUSE_RE = re.compile(r"^([A-Z]{1,2}\d{1,2}[A-Z]?)\s+(?=\S)")
SECTION_RE = re.compile(r"^(\d{1,2}\.\d{1,2})\s+(?=\S)")
HEADING_RE = re.compile(r"^(Part [A-Z]\.\s.+|\d{1,2}\.\s+[A-Z][^.]{2,60}|Section [A-Z]:.+|\d\.\s.+|[A-Z][A-Za-z ,]+ add-on \(code \w+\))$")
SCHEDULE_RE = re.compile(r"^(Schedule [A-Z])\b")
ANNEX_RE = re.compile(r"^(Annexure [A-Z])\b:")


def _clean_lines(text):
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or NOISE_RE.search(s):
            continue
        if re.match(r"^LaneSure General Insurance Limited (Policy wording|Add-on wording|Guideline|Policy LS)", s):
            continue  # running page header
        out.append(s)
    return out


def split_clauses(text, doc_type):
    """Clause-level split for wordings, the manual, guidelines and policies."""
    section_style = doc_type == "manual"
    chunks, cur, heading, annex = [], None, "", None
    for line in _clean_lines(text):
        if line.startswith("†") and chunks:  # a footnote belongs to the clause that carries its mark
            for c in chunks[::-1]:
                if "†" in c["text"]:
                    c["text"] += "\nFootnote: " + line
                    break
            continue
        ann, sched = ANNEX_RE.match(line), SCHEDULE_RE.match(line)
        clause = SECTION_RE.match(line) if section_style else CLAUSE_RE.match(line)
        if ann:
            annex = ann.group(1)
            cur = {"label": annex, "heading": line, "text": line}
            chunks.append(cur)
            continue
        if annex and re.match(r"^(Situation [A-Z]\b|Q\.)", line):
            if line.startswith("Situation"):
                sub = " ".join(line.split()[:2])
            else:
                sub = "Q" + str(sum(1 for c in chunks if c["label"].startswith(annex + ", Q")) + 1)
            cur = {"label": f"{annex}, {sub}", "heading": annex, "text": line}
            chunks.append(cur)
            continue
        if sched:
            annex = None
            cur = {"label": sched.group(1), "heading": line, "text": line}
            chunks.append(cur)
            continue
        if clause and not annex:
            lab = ("section " if section_style else "clause ") + clause.group(1)
            cur = {"label": lab, "heading": heading, "text": line}
            chunks.append(cur)
            continue
        if HEADING_RE.match(line) and len(line) < 90 and not annex:
            heading, cur = line, None
            continue
        if cur is None:
            cur = {"label": "preamble" if not chunks else (heading or "text"), "heading": heading, "text": line}
            chunks.append(cur)
        else:
            cur["text"] += "\n" + line
    return [c for c in chunks if len(c["text"]) > 3]


def split_endorsements(chunk):
    """Annexure C of the manual: one chunk per endorsement, with its status spelled out."""
    parts = re.split(r"\bE-\s*\n?\s*(\d{2})\s*\n", chunk["text"])
    if len(parts) < 3:
        return [chunk]
    out = [{"label": chunk["label"], "heading": chunk["heading"], "text": parts[0]}]
    for num, rest in zip(parts[1::2], parts[2::2]):
        rest = re.sub(r"LaneSure General Insurance Limited ·.*", "", rest, flags=re.S)
        flat = re.sub(r"\s+", " ", rest).strip()
        if re.search(r"not\s+approved|Proposed", flat):
            status = "proposed"
        elif "Withdrawn" in flat:
            status = "withdrawn"
        elif re.search(r"\bApproved\b", flat):
            status = "approved"
        else:
            status = "unknown"
        amends = (re.match(r"(\d+\.\d+|Annexure [A-Z])", flat) or [None, ""])[1]
        eff = find_date(flat)
        note = " (in force from {})".format(f"{eff.day} {eff:%B %Y}") if status == "approved" and eff else \
            " (NO EFFECT: only an approved endorsement takes effect, manual 1.10 and Annexure C)" if status != "approved" else ""
        text = f"Endorsement E-{num} amends section {amends}: {flat}. Status: {status.upper()}{note}"
        out.append({"label": f"Annexure C, endorsement E-{num}", "heading": "Annexure C: Register of endorsements", "text": text,
                    "extra": {"amends": amends, "endorsement_status": status, "effective_from": str(eff) if eff else None}})
    return out


def split_numbered(text, label_word="paragraph"):
    """Circulars and memos: a header, then numbered paragraphs."""
    header, chunks, cur = [], [], None
    for line in _clean_lines(text):
        m = re.match(r"^(\d{1,2})\.\s+(.*)", line)
        if m:
            cur = {"label": f"{label_word} {m.group(1)}", "heading": "", "text": line}
            chunks.append(cur)
        elif cur is None:
            header.append(line)
        else:
            cur["text"] += "\n" + line
    head = " | ".join(header[:7])
    for c in chunks:
        c["heading"] = head
    return chunks or [{"label": "text", "heading": "", "text": "\n".join(header)}]


def split_sop(text):
    chunks, cur = [], None
    for line in text.splitlines():
        s = line.strip()
        if not s or NOISE_RE.search(s):
            continue
        m = re.match(r"^(\d{1,2})\.\s+(.{2,60})$", s)
        if m:
            cur = {"label": f"section {m.group(1)}", "heading": s, "text": s}
            chunks.append(cur)
        elif cur is None:
            cur = {"label": "header", "heading": "", "text": s}
            chunks.append(cur)
        else:
            cur["text"] += "\n" + s
    return chunks


def split_markdown(text, doc_type):
    lines = [l for l in text.splitlines() if l.strip()]
    title = next((l.lstrip("# ").strip() for l in lines if l.startswith("# ")), "")
    chunks, cur = [], None
    if doc_type == "bulletin":
        for l in lines:
            if l.lstrip().startswith(("- ", "* ")):
                chunks.append({"label": f"item {len(chunks) + 1}", "heading": title, "text": l.strip()[2:]})
        return chunks
    for l in lines:
        if l.startswith("# ") or (l.startswith("*") and NOISE_RE.search(l)):
            continue
        if l.startswith("## ") or (doc_type == "faq" and l.startswith("**") and l.rstrip().endswith("**")):
            label = l.strip("#* ").strip()
            cur = {"label": label if doc_type != "faq" else f"question '{label}'", "heading": title, "text": label}
            chunks.append(cur)
        elif cur is None:
            cur = {"label": "text", "heading": title, "text": l}
            chunks.append(cur)
        else:
            cur["text"] += "\n" + l
    return chunks


def split_pages(units, size=1200):
    out = []
    for u in units:
        text = "\n".join(_clean_lines(u["text"])) if u.get("how", "").startswith("text") else u["text"]
        if len(text) <= size * 1.5:
            out.append({"label": u["label"], "heading": "", "text": text})
            continue
        buf = ""
        for p in re.split(r"\n(?=\S)", text):
            if len(buf) + len(p) > size and buf:
                out.append({"label": u["label"], "heading": "", "text": buf})
                buf = ""
            buf += ("\n" if buf else "") + p
        if buf:
            out.append({"label": u["label"], "heading": "", "text": buf})
    return out


def split_sheet(unit):
    rows = unit["text"].splitlines()
    if len(rows) <= 16:
        return [{"label": unit["label"], "heading": "", "text": unit["text"]}]
    head = " / ".join(rows[:3])  # sheet name, title and column header
    return [{"label": unit["label"], "heading": head, "text": r} for r in rows[3:] if r.strip()]


def chunk_doc(doc):
    meta = classify(doc)
    dt, units = meta["doc_type"], doc["units"]
    full = "\n".join(u["text"] for u in units)
    if not doc["readable"]:
        raw = [{"label": "file", "heading": "", "text": f"[{doc['file']} could not be read: {doc['note']}. "
                "Do not infer what it says (Motor Claims Manual 2.8).]" + (("\nLegible part: " + full) if full.strip() else "")}]
    elif dt in ("wording", "addon_wording", "manual", "guidelines", "grievance_policy") and doc["kind"] == "pdf" and meta["status"] != "other_insurer":
        raw = []
        for c in split_clauses(full, dt):
            raw.extend(split_endorsements(c) if c["label"] == "Annexure C" else [c])
    elif dt in ("circular", "memo") and doc["kind"] == "pdf":
        raw = split_numbered(full)
    elif doc["kind"] == "docx":
        raw = split_sop(units[0]["text"]) + [{"label": u["label"], "heading": "", "text": u["text"]} for u in units[1:]]
    elif doc["kind"] == "md":
        raw = split_markdown(full, dt)
    elif doc["kind"] == "xlsx":
        raw = [c for u in units for c in split_sheet(u)]
    elif doc["kind"] == "csv":
        raw = [{"label": u["label"], "heading": "", "text": u["text"]} for u in units]
    else:
        raw = split_pages(units)
    chunks, seen = [], set()
    for c in raw:
        body = c["text"].strip()
        key = (c["label"], re.sub(r"\s+", " ", body))
        if not body or key in seen:
            continue
        seen.add(key)
        m = dict(meta)
        m.update(c.get("extra", {}))
        if m.get("endorsement_status") and m["endorsement_status"] != "approved":
            m["status"] = m["endorsement_status"]
        if "very hidden sheet" in (c.get("heading", "") + body)[:120] and "superseded" in (c.get("heading", "") + body).lower():
            m["status"] = "superseded"
        if c["label"] == "tracked changes":
            m["status"] = "proposed"
        chunks.append({
            "file": doc["file"], "rel": doc["rel"], "label": c["label"], "source": f"{doc['file']}, {c['label']}",
            "heading": c.get("heading", ""), "text": body, "meta": m,
            "claims": sorted(set(CLAIM_RE.findall(body))), "policies": sorted(set(POLICY_RE.findall(body))),
            "garages": sorted(set(GARAGE_RE.findall(body))),
            "how": ", ".join(sorted({u.get("how", "") for u in units}))[:100],
        })
    return chunks


def mark_withdrawals(chunks):
    """A circular withdrawn by a later circular is tagged 'withdrawn' from the withdrawal date (manual 2.3)."""
    for c in chunks:
        if c["meta"]["doc_type"] != "circular":
            continue
        for num, when in re.findall(r"Circular\s+(LS/CL/\d{4}/\d+)[^.]{0,60}?is withdrawn with effect from (\d{1,2} \w+ \d{4})", c["text"]):
            d = parse_date(when)
            for t in chunks:
                if t["meta"].get("number") == num:
                    t["meta"]["effective_to"] = str(d)
                    t["meta"]["withdrawn_by"] = c["meta"].get("number")
                    if d <= config.TODAY:
                        t["meta"]["status"] = "withdrawn"
    return chunks
