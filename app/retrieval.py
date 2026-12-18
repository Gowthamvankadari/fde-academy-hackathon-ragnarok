"""Hybrid retrieval: filter on metadata, rank with BM25 and embeddings, fuse with reciprocal rank fusion,
then follow cross-references (sections, annexures, endorsements, circular chains, defined terms)."""
import re

import searchindex

EXCLUDED = {"archived", "draft", "other_insurer", "superseded"}  # never a source of LaneSure's rules (manual 2.4, 2.5, 2.7)


def visible(chunk, role):
    vis = chunk["meta"].get("visibility", "all")
    if vis == "manager":
        return role == "claims_manager"
    if vis == "staff":
        return role in ("claims_manager", "claims_executive")
    return True


def _rrf(rank_lists, k=60):
    score = {}
    for ranks in rank_lists:
        for r, i in enumerate(ranks):
            score[i] = score.get(i, 0) + 1.0 / (k + r + 1)
    return score


def search(question, role, k=8, allow=None, doc_types=None, expand=True):
    """Return the top chunks for a question that this role may see, plus the chunks they point to."""
    idx = searchindex.get()
    allow = allow or (lambda c: c["meta"]["status"] not in EXCLUDED)
    ok = [i for i, c in enumerate(idx.chunks) if visible(c, role) and allow(c) and (not doc_types or c["meta"]["doc_type"] in doc_types)]
    if not ok:
        return []
    bm = idx.bm25.get_scores(searchindex.tokenize(question))
    lists = [sorted(ok, key=lambda i: -bm[i])[:60]]
    if idx.vectors is not None:
        try:
            qv = idx.embed_query(question)
            dense = idx.vectors[ok] @ qv
            lists.append([ok[j] for j in (-dense).argsort()[:60]])
        except Exception:
            pass
    fused = _rrf(lists)
    # Small boost for stronger documents (the wording over the FAQ), as a tie-break only.
    ranked = sorted(fused, key=lambda i: -(fused[i] * (1 + 0.04 * (6 - min(idx.chunks[i]["meta"]["authority"], 6)))))
    top = [idx.chunks[i] for i in ranked[:k]]
    return follow_references(top, role) if expand else top


REF_PATTERNS = [
    (re.compile(r"\bsections?\s+(\d{1,2}\.\d{1,2})"), "manual_section"),
    (re.compile(r"\b(\d{1,2}\.\d{1,2})\b"), "manual_section_bare"),
    (re.compile(r"\bclauses?\s+([A-G]\d{1,2}A?)\b"), "clause"),
    (re.compile(r"\bAnnexure\s+([A-E])\b"), "annexure"),
    (re.compile(r"\b(LS/CL/\d{4}/\d+)"), "circular"),
    (re.compile(r"\bSOP section\s+(\d+)"), "sop"),
    (re.compile(r"\bSchedule\s+([A-C])\b"), "schedule"),
]


def follow_references(top, role, limit=8):
    idx = searchindex.get()
    have = {c["source"] for c in top}
    extra = []

    def add(c):
        if c["source"] not in have and visible(c, role) and c["meta"]["status"] not in EXCLUDED and len(extra) < limit:
            have.add(c["source"])
            extra.append(c)

    for c in list(top):
        dt = c["meta"]["doc_type"]
        text = c["text"]
        if dt == "manual" and c["label"].startswith("section "):  # endorsements that amend this section
            sec = c["label"].split()[1]
            for e in idx.chunks:
                if e["file"] == c["file"] and e["meta"].get("amends") == sec:
                    if e["meta"]["status"] in EXCLUDED:
                        continue
                    have.add(e["source"])
                    extra.append(e)  # always shown, whatever its status, so the model sees approved vs proposed
        for pat, kind in REF_PATTERNS:
            for ref in pat.findall(text):
                for e in idx.chunks:
                    m = e["meta"]
                    if kind in ("manual_section", "manual_section_bare") and m["doc_type"] == "manual" and e["label"] == f"section {ref}":
                        if kind == "manual_section" or dt == "manual":
                            add(e)
                    elif kind == "clause" and e["file"] == c["file"] and e["label"] == f"clause {ref}":
                        add(e)
                    elif kind == "annexure" and m["doc_type"] == "manual" and e["label"].startswith(f"Annexure {ref}") and ref != "C":
                        add(e)
                    elif kind == "circular" and m.get("number") == ref:
                        add(e)
                    elif kind == "sop" and m["doc_type"] == "sop" and e["label"] == f"section {ref}":
                        add(e)
                    elif kind == "schedule" and e["file"] == c["file"] and e["label"] == f"Schedule {ref}":
                        add(e)
        # Defined terms of the manual apply wherever the word appears (manual section 1).
        for term, e in defined_terms().items():
            if term in text and not c["label"].endswith(e["label"].split()[-1]):
                add(e)
    return top + extra


_TERMS = None


def defined_terms():
    global _TERMS
    if _TERMS is None:
        _TERMS = {}
        for c in searchindex.get().chunks:
            if c["meta"]["doc_type"] == "manual" and re.match(r"section 1\.\d+$", c["label"]):
                m = re.match(r"\d+\.\d+\s+([A-Z][\w\- ]{2,30}):", c["text"])
                if m and m.group(1) not in ("Wording", "Circular", "Bulletin", "Helpline", "SIU", "Claims Executive", "Claims Manager", "Head of Claims"):
                    _TERMS[m.group(1)] = c
    return _TERMS


def claim_file(claim_no, role):
    """Everything on the claim file that mentions the claim: letters, field notes, chats, recordings, faxes, emails."""
    idx = searchindex.get()
    return [c for c in idx.chunks if claim_no in c["claims"] and visible(c, role) and c["meta"]["status"] not in ("archived", "other_insurer")]


def not_lanesure_hits(question, k=3):
    """Top matches among documents that are not LaneSure's rules, so an answer can say why they were not used."""
    idx = searchindex.get()
    bm = idx.bm25.get_scores(searchindex.tokenize(question))
    cand = [i for i, c in enumerate(idx.chunks) if c["meta"]["status"] in EXCLUDED and bm[i] > 0]
    return [idx.chunks[i] for i in sorted(cand, key=lambda i: -bm[i])[:k]]
