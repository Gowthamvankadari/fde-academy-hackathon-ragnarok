"""Retrieval test: is the clause that decides each question in the top 1 and top 5 results?

Usage, from the repository folder:  python eval/retrieval_eval.py            (hybrid, as configured)
                                    EMBEDDINGS=0 python eval/retrieval_eval.py (BM25 only, to compare)
                                    NO_FILTERS=1 python eval/retrieval_eval.py (without the status filters)
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import retrieval  # noqa: E402
import searchindex  # noqa: E402


def main():
    if os.environ.get("NO_FILTERS") == "1":
        retrieval.EXCLUDED = set()
    rows = [json.loads(l) for l in open(os.path.join(os.path.dirname(__file__), "retrieval.jsonl"), encoding="utf-8") if l.strip()]
    searchindex.get()
    by_type, hits1, hits5, misses = {}, 0, 0, []
    for r in rows:
        top = [c["source"] for c in retrieval.search(r["question"], "claims_manager", k=5, expand=False)]
        h1 = any(g in top[0] for g in r["gold"]) if top else False
        h5 = any(g in s for g in r["gold"] for s in top)
        hits1 += h1
        hits5 += h5
        t = by_type.setdefault(r["type"], [0, 0, 0])
        t[0] += 1
        t[1] += h1
        t[2] += h5
        if not h5:
            misses.append((r["question"], r["gold"], top[:3]))
    n = len(rows)
    print(f"recall@1 {hits1}/{n} = {hits1 / n:.0%}   recall@5 {hits5}/{n} = {hits5 / n:.0%}")
    print("| Source type | Questions | Recall@1 | Recall@5 |\n|---|---|---|---|")
    for t, (k, a, b) in sorted(by_type.items()):
        print(f"| {t} | {k} | {a / k:.0%} | {b / k:.0%} |")
    for q, g, top in misses:
        print(f"MISS: {q}\n   wanted {g}\n   got {top}")


if __name__ == "__main__":
    main()
