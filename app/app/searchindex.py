"""Build (or load) the index: chunks with metadata, a BM25 keyword index and optional embeddings.

The chunk list is cached under a fingerprint of every file in DATA_DIR, so a changed data folder is re-read
and an unchanged one starts in a second.
"""
import os
import pickle
import re
import time

import config

TOKEN_RE = re.compile(r"[a-z]{1,3}-\d{2}-\d{4,7}|g-\d{3}|\d+(?:[.,]\d+)*|[a-z]\d{1,2}[a-z]?|[a-z]+")
STOP = set("a an the of to in on for and or is are was were be by it its at as with from that this which what how much many "
           "does do did can could would should will i my me we our you your their there any per not have has give got get instead also please tell".split())
SYNONYMS = {  # plain words a customer uses -> words the documents use
    "tow": "towing", "towed": "towing", "flatbed": "towing", "hauled": "towing", 
    "report": "intimate intimation", "reported": "intimated", "reporting": "intimation", "intimate": "intimation",
    "rc": "registration certificate", "zero": "nil", "dep": "depreciation", "zd": "nil depreciation",
    "ncb": "no claim bonus", "bonus": "ncb", "tyre": "tyres", "tire": "tyres", "tires": "tyres",
    "photos": "photographs", "photo": "photographs", "copy": "certified copy", "windscreen": "windshield glass", "windshield": "glass", "ev": "electric", "bike": "two wheeler", "scooter": "two wheeler", "duplicate": "certified copy",
    "kitna": "how much", "katega": "deduct", "mere": "my", "gaadi": "car", "hai": "", "agar": "if", "pe": "on",
}


def tokenize(text):
    toks = [t for t in TOKEN_RE.findall(text.lower()) if t not in STOP]
    out = []
    for t in toks:
        out.append(t)
        if t in SYNONYMS and SYNONYMS[t]:
            out.extend(w for w in SYNONYMS[t].split() if w != t)
        if t.endswith("s") and len(t) > 4:
            out.append(t[:-1])
    return out


def fingerprint():
    h = []
    for d, _, fs in sorted(os.walk(config.DOCS_DIR)):
        for f in sorted(fs):
            p = os.path.join(d, f)
            st = os.stat(p)
            h.append(f"{os.path.relpath(p, config.DOCS_DIR)}:{st.st_size}:{config.sha(open(p, 'rb').read())[:16]}")
    return config.sha("|".join(h) + f"|{config.READ_PROTECTED}|{bool(os.environ.get('SIU_PDF_PASSWORD'))}|v4")[:20]


def chunk_text_for_search(c):
    m = c["meta"]
    return f"{c['file']} {c['label']} {m.get('doc_type')} {c.get('heading', '')} {c['text']}"


class Index:
    def __init__(self):
        t0 = time.time()
        self.fp = fingerprint()
        self.chunks = self._load_chunks()
        from rank_bm25 import BM25Okapi
        self.tokens = [tokenize(chunk_text_for_search(c)) for c in self.chunks]
        self.bm25 = BM25Okapi(self.tokens)
        self.by_source = {c["source"]: i for i, c in enumerate(self.chunks)}
        self.embedder, self.vectors = None, None
        if config.EMBEDDINGS:
            self._load_embeddings()
        print(f"index: {len(self.chunks)} chunks, embeddings={'on' if self.vectors is not None else 'off'}, {time.time() - t0:.1f}s")

    def _load_chunks(self):
        path = os.path.join(config.CACHE_DIR, f"chunks_{self.fp}.pkl")
        seed = os.path.join(config.SEED_CACHE, f"chunks_{self.fp}.pkl")
        for p in (path, seed):
            if os.path.exists(p):
                return pickle.load(open(p, "rb"))
        import chunking
        import readers
        docs = readers.read_all()
        self.docs_report = [{k: d[k] for k in ("rel", "kind", "readable", "note")} for d in docs]
        chunks = [c for d in docs for c in chunking.chunk_doc(d)]
        chunking.mark_withdrawals(chunks)
        incomplete = any(not d["readable"] and ("no OCR" in d["note"] or "no speech" in d["note"]) for d in docs)
        if not incomplete:  # do not freeze an index that is missing OCR only because no key was set
            try:
                pickle.dump(chunks, open(path, "wb"))
            except OSError:
                pass
        return chunks

    def _load_embeddings(self):
        try:
            import numpy as np
            from fastembed import TextEmbedding
            cache_dir = os.environ.get("FASTEMBED_CACHE", os.path.join(config.CACHE_DIR, "fastembed"))
            self.embedder = TextEmbedding(config.EMBED_MODEL, cache_dir=cache_dir)
            key = config.sha(config.EMBED_MODEL + "".join(chunk_text_for_search(c) for c in self.chunks))[:20]
            path = os.path.join(config.CACHE_DIR, f"vectors_{key}.npy")
            seed = os.path.join(config.SEED_CACHE, f"vectors_{key}.npy")
            for p in (path, seed):
                if os.path.exists(p):
                    self.vectors = np.load(p)
                    return
            texts = [chunk_text_for_search(c)[:1500] for c in self.chunks]
            self.vectors = np.array(list(self.embedder.embed(texts)), dtype="float32")
            self.vectors /= np.linalg.norm(self.vectors, axis=1, keepdims=True) + 1e-9
            try:
                np.save(path, self.vectors)
            except OSError:
                pass
        except Exception as e:  # no model download, no library: keyword search still works
            print(f"embeddings off: {type(e).__name__}: {str(e)[:150]}")
            self.embedder, self.vectors = None, None

    def embed_query(self, q):
        import numpy as np
        v = np.array(list(self.embedder.query_embed(q))[0], dtype="float32")
        return v / (np.linalg.norm(v) + 1e-9)


_INDEX = None
_LOCK = __import__("threading").Lock()


def get():
    global _INDEX
    if _INDEX is None:
        with _LOCK:  # the start-up warm thread and the first request must not both build it
            if _INDEX is None:
                _INDEX = Index()
    return _INDEX
