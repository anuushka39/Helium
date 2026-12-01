"""Retrieval quality (Hit@K, MRR) and optional answer correctness: baseline vs improved.

  python evals/run_eval.py --golden evals/golden.json                 # retrieval only
  python evals/run_eval.py --golden evals/golden.json --answers       # + answer correctness
  python evals/run_eval.py --golden evals/golden.json --impl baseline # one implementation

Inputs are fixed text files (evals/pages/*.txt) and a fixed golden set, so runs are comparable.
Questions are asked in file order inside ONE process, like a long-running server would see them.
"""
#Evaluation run karne ka entry point
import argparse
import json
import time
from pathlib import Path

from common import (answer_correct, environment_info, evidence_in, fmt, get_api_key, get_impls,
                    load_golden, mean)

KS = (1, 3, 4, 10)  # 4 is what production uses (k=4)


def retrieval_metrics(impl, items, api_key):
    rows = []
    for item in items:
        docs = impl.retrieve(item["url"], item["text"], item["question"], api_key, max(KS))
        rank = next((i for i, d in enumerate(docs, 1)
                     if evidence_in(d.page_content, item["evidence_list"])), None)
        top4 = docs[:4]
        rows.append({
            "question": item["question"],
            "rank": rank,
            # chunks that belong to a different page (cross-page leakage)
            "foreign_at4": sum(d.metadata.get("source") != item["url"] for d in top4),
            # distinct chunk texts among the 4 returned (4 = no duplicates)
            "distinct_at4": len({d.page_content for d in top4}),
        })
    return rows


def summarize_retrieval(rows):
    n = len(rows)
    out = {"n": n}
    for k in KS:
        out[f"hit@{k}"] = sum(1 for r in rows if r["rank"] and r["rank"] <= k) / n
    out["mrr"] = mean([1 / r["rank"] if r["rank"] else 0 for r in rows])
    out["foreign_chunks_at4"] = mean([r["foreign_at4"] for r in rows])
    out["distinct_chunks_at4"] = mean([r["distinct_at4"] for r in rows])
    return out


def answer_metrics(impl, items, api_key):
    rows = []
    for item in items:
        if not item.get("answer_contains"):
            continue
        res = impl.answer(item["url"], item["text"], item["question"], api_key, "(none)")
        rows.append({"question": item["question"], "correct": answer_correct(res["answer"], item["answer_contains"]),
                     "answer": res["answer"]})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default="evals/golden.json")
    ap.add_argument("--impl", choices=["baseline", "improved", "both"], default="both")
    ap.add_argument("--answers", action="store_true", help="also run the full pipeline (uses LLM calls)")
    ap.add_argument("--fake", action="store_true", help="smoke test with fake models; numbers are meaningless")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    items = load_golden(args.golden)
    api_key = get_api_key(args.fake)
    impls = get_impls(args.impl, args.fake)
    print(f"{len(items)} questions over {len({i['page'] for i in items})} pages\n")

    results = {"environment": environment_info(impls), "impls": {}}
    for impl in impls:
        impl.reset()
        print(f"== {impl.name}: retrieval ==")
        rows = retrieval_metrics(impl, items, api_key)
        entry = {"retrieval": summarize_retrieval(rows), "retrieval_rows": rows}
        if args.answers:
            impl.reset()
            print(f"== {impl.name}: answers ==")
            arows = answer_metrics(impl, items, api_key)
            entry["answers"] = {"n": len(arows), "accuracy": mean([1.0 if r["correct"] else 0.0 for r in arows]),
                                "rows": arows}
        results["impls"][impl.name] = entry

    names = list(results["impls"])
    print("\n" + "metric".ljust(26) + "".join(n.rjust(14) for n in names))
    keys = [f"hit@{k}" for k in KS] + ["mrr", "foreign_chunks_at4", "distinct_chunks_at4"]
    for key in keys:
        print(key.ljust(26) + "".join(fmt(results["impls"][n]["retrieval"][key], 3).rjust(14) for n in names))
    if args.answers:
        print("answer accuracy".ljust(26) + "".join(
            fmt(results["impls"][n]["answers"]["accuracy"], 3).rjust(14) for n in names))
    print("\n(distinct_chunks_at4 = 4.0 means no duplicate chunks; foreign_chunks_at4 = 0 means no cross-page leakage)")

    out = Path(args.out or f"evals/results/eval_{time.strftime('%Y%m%d_%H%M%S')}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2))
    print(f"saved {out}")


if __name__ == "__main__":
    main()