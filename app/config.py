"""Settings, paths and a small file cache shared by every module."""
import datetime
import hashlib
import json
import os
import tempfile

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)

# Read app/.env if it exists. A variable already set in the environment wins (so a judge's DATA_DIR applies).
_ENV = os.path.join(APP_DIR, ".env")
if os.path.exists(_ENV):
    for _line in open(_ENV, encoding="utf-8-sig"):
        _key, _eq, _val = _line.strip().partition("=")
        if _eq and not _key.startswith("#") and _val.strip():
            os.environ.setdefault(_key.strip(), _val.strip().strip('"').strip("'"))

DATA_DIR = os.path.abspath(os.environ.get("DATA_DIR") or os.path.join(ROOT, "data"))
DOCS_DIR = os.path.join(DATA_DIR, "documents")
TODAY = datetime.date.fromisoformat(os.environ.get("TODAY", "2026-12-18"))  # the scenario date in hackathon/DATA.md

EMBEDDINGS = os.environ.get("EMBEDDINGS", "1") != "0"          # local fastembed model; set 0 to use BM25 only
EMBED_MODEL = os.environ.get("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
READ_PROTECTED = os.environ.get("READ_PROTECTED", "1") != "0"   # open password-protected PDFs when a password is known
OFFLINE = os.environ.get("OFFLINE", "0") == "1"                 # never call a model API (tests, CI)


def db_path():
    folder = os.path.join(DATA_DIR, "database")
    for name in sorted(os.listdir(folder)):
        if name.endswith(".db"):
            return os.path.join(folder, name)
    raise FileNotFoundError(f"no .db file in {folder}")


# Cache: results of OCR, transcription, embeddings and model calls, keyed by a content hash.
# app/cache is committed (seed), so a deploy on a read-only host (Vercel) still has every OCR result.
SEED_CACHE = os.path.join(APP_DIR, "cache")


def _writable(folder):
    try:
        os.makedirs(folder, exist_ok=True)
        probe = os.path.join(folder, ".probe")
        open(probe, "w").close()
        os.remove(probe)
        return True
    except OSError:
        return False


CACHE_DIR = os.environ.get("CACHE_DIR") or (SEED_CACHE if _writable(SEED_CACHE) else os.path.join(tempfile.gettempdir(), "ragnarok_cache"))


def sha(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def cache_get(kind, key):
    for base in (CACHE_DIR, SEED_CACHE):
        path = os.path.join(base, kind, key + ".json")
        if os.path.exists(path):
            try:
                return json.load(open(path, encoding="utf-8"))
            except (OSError, ValueError):
                pass
    return None


def cache_put(kind, key, value):
    folder = os.path.join(CACHE_DIR, kind)
    try:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, key + ".json"), "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=1)
    except OSError:
        pass  # a read-only host simply does not cache


BUILD = "2026-12-19 build 6"  # shown on /health so you can check which code is live


def code_sha():
    """Short hash of the app's Python files: compare it with the one printed by  python app/app.py --version."""
    import glob
    h = hashlib.sha256()
    here = os.path.dirname(os.path.abspath(__file__))
    for f in sorted(glob.glob(os.path.join(here, "*.py"))):
        h.update(os.path.basename(f).encode())
        h.update(open(f, "rb").read().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:10]
