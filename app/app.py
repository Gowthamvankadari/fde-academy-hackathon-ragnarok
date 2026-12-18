"""LaneSure claims-desk assistant. Run from the repository folder:  python app/app.py
Serves POST /ask (hackathon/API.md), GET /health, the chat page with voice at /, and /docs."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from server import app  # noqa: E402,F401

if __name__ == "__main__":
    import config
    if "--version" in sys.argv:
        print(config.BUILD, "code_sha", config.code_sha())
        raise SystemExit
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
