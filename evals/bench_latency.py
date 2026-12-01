"""End-to-end latency, API usage and cache behaviour: baseline vs improved.

  python evals/bench_latency.py --golden evals/golden.json --questions-per-page 5 --repeats 3

For every page it asks N questions in a row (a user chatting about one page). Per question it records
wall-clock time, embedding texts/calls, LLM calls, tokens, per-stage time and (improved) cache hit.
Improved's cache is cleared before each page/repeat, so the first question is always a cold start.
Implementation order alternates between repeats to reduce network/time-of-day bias.
"""
#Baseline vs improved performance benchmark
import argparse
import json
import time
from pathlib import Path

import instrument
from common import (environment_info, fmt, get_api_key, get_impls, load_golden, mean, median, percentile)


def format_history(pairs):
    """Same format as the server's format_history(): last 10 messages."""
    lines = []
    for q, a in pairs[-5:]:
        lines += [f"User: {q}", f"Assistant: {a}"]
    return "\n".join(lines) if lines else "(none)"


def run_impl(impl, pages, n_questions, api_key, with_history, repeat):
    records = []
    for page, items in pages.items():
        impl.reset()
        pairs = []
        for ordinal, item in enumerate(items[:n_questions], 1):
            history = format_history(pairs) if with_history else "(none)"
            instrument.REC.reset()
            start = time.perf_counter()
            error = None
            try:
                res = impl.answer(item["url"], item["text"], item["question"], api_key, history)
                pairs.append((item["question"], res["answer"]))
            except Exception as e:  # keep benchmarking; report failures instead of hiding them
                res, error = {"cache_hit": None}, f"{type(e).__name__}: {str(e)[:120]}"
            wall = time.perf_counter() - start
            rec = instrument.REC.snapshot()
            rec.update({"impl": impl.name, "repeat": repeat, "page": page, "ordinal": ordinal,
                        "wall_seconds": round(wall, 4), "cache_hit": res.get("cache_hit"), "error": error})
            records.append(rec)
            print(f"  [{impl.name}] r{repeat} {page} q{ordinal}: {wall:6.2f}s  llm={rec['llm_calls']} "
                  f"embed_texts={rec['embed_doc_texts']} cache_hit={rec['cache_hit']}" + (f"  ERROR {error}" if error else ""))
    return records


def summarize(records):
    ok = [r for r in records if not r["error"]]
    first = [r for r in ok if r["ordinal"] == 1]
    later = [r for r in ok if r["ordinal"] > 1]
    hits = [r["cache_hit"] for r in ok if r["cache_hit"] is not None]
    return {
        "questions": len(ok), "errors": len(records) - len(ok),
        "latency_median_s": median([r["wall_seconds"] for r in ok]),
        "latency_p95_s": percentile([r["wall_seconds"] for r in ok], 95),
        "latency_q1_median_s": median([r["wall_seconds"] for r in first]),
        "latency_q2plus_median_s": median([r["wall_seconds"] for r in later]),
        "embed_texts_per_q": mean([r["embed_doc_texts"] for r in ok]),
        "embed_seconds_per_q": mean([r["embed_seconds"] for r in ok]),
        "llm_calls_per_q": mean([r["llm_calls"] for r in ok]),
        "input_tokens_per_q": mean([r["input_tokens"] for r in ok]),
        "output_tokens_per_q": mean([r["output_tokens"] for r in ok]),
        "cache_hit_rate": (sum(hits) / len(hits)) if hits else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default="evals/golden.json")
    ap.add_argument("--questions-per-page", type=int, default=5)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--with-history", action="store_true",
                    help="feed previous answers back as chat history (realistic, but inputs then depend on model output)")
    ap.add_argument("--price-in", type=float, help="USD per 1M input tokens (look up current Gemini pricing)")
    ap.add_argument("--price-out", type=float, help="USD per 1M output tokens")
    ap.add_argument("--fake", action="store_true", help="smoke test with fake models; numbers are meaningless")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    items = load_golden(args.golden)
    pages = {}
    for item in items:
        pages.setdefault(item["page"], []).append(item)
    api_key = get_api_key(args.fake)
    impls = get_impls("both", args.fake)

    all_records = []
    for repeat in range(1, args.repeats + 1):
        order = impls if repeat % 2 else impls[::-1]
        for impl in order:
            all_records += run_impl(impl, pages, args.questions_per_page, api_key, args.with_history, repeat)

    summary = {i.name: summarize([r for r in all_records if r["impl"] == i.name]) for i in impls}
    names = list(summary)
    print("\n" + "metric".ljust(28) + "".join(n.rjust(14) for n in names))
    for key in summary[names[0]]:
        print(key.ljust(28) + "".join(fmt(summary[n][key], 3).rjust(14) for n in names))
    if args.price_in is not None and args.price_out is not None:
        for n in names:
            s = summary[n]
            cost = (s["input_tokens_per_q"] * args.price_in + s["output_tokens_per_q"] * args.price_out) / 1e6
            print(f"est. LLM cost / question [{n}]: ${cost:.6f} (embeddings not included: Gemini does not return embedding token counts)")

    out = Path(args.out or f"evals/results/bench_{time.strftime('%Y%m%d_%H%M%S')}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"environment": environment_info(impls), "args": vars(args),
                               "summary": summary, "records": all_records}, indent=2))
    print(f"saved {out}")


if __name__ == "__main__":
    main()