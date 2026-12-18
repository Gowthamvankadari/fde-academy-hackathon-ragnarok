"""Vercel entry point. Vercel runs Python functions from api/, not the Dockerfile; this imports the same FastAPI app."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("DATA_DIR", os.path.join(ROOT, "data"))
os.environ.setdefault("EMBEDDINGS", "0")      # keyword search only: keeps the bundle small and cold starts fast
os.environ.setdefault("WARM_ON_START", "0")   # build on the first request instead of in a background thread

from server import app  # noqa: E402,F401
