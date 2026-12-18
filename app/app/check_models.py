"""Ping every model in LLM_CHAIN and VISION_CHAIN with your keys and say which ones answer.
Run from the repository folder:  python app/check_models.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402,F401  (loads app/.env)
import llm  # noqa: E402

for var, default in (("LLM_CHAIN", llm.DEFAULT_LLM_CHAIN), ("VISION_CHAIN", llm.DEFAULT_VISION_CHAIN)):
    print(var)
    for base_url, model, key_env in llm._chain(var, default):
        client = llm._client(base_url, key_env, 30)
        if client is None:
            print(f"  skip  {model}  ({key_env} is empty)")
            continue
        try:
            out = client.chat.completions.create(model=model, max_tokens=20, temperature=0,
                                                 messages=[{"role": "user", "content": "Reply with the word OK."}])
            print(f"  OK    {model}  -> {(out.choices[0].message.content or '').strip()[:30]!r}")
        except Exception as e:
            print(f"  FAIL  {model}  {type(e).__name__}: {str(e)[:110]}")
