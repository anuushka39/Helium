# """Evaluate the Helium RAG pipeline (rag.py).
#   * RAG system under test (rag.py)  -> Gemini (Cloudflare lines kept as comments to switch back).
#   * Question generation             -> Gemini only.
#   * RAGAS judge + embeddings        -> local (ST_LLM / ST_EMBEDDING from app.core.config).
# Judge-free checks (retrieval hit@k, chunk coverage, grounded-flag audit) run alongside RAGAS.

# Usage:
#   python eval_rag.py --url URL1 URL2 URL3 --num-questions 10 --testset testset.json --output eval.json
#   python eval_rag.py --rescore eval.json --output eval_rejudged.json   # same samples, current local judge
# """

# # # A: old chunking, everything else new (the baseline)
# # $env:HELIUM_CHUNK_MODE="fixed"
# # python eval_rag.py --url URL1 URL2 URL3 --num-questions 10 --testset testset.json --output eval_fixed.json

# # # B: section chunking, the same questions
# # $env:HELIUM_CHUNK_MODE="sections"
# # python eval_rag.py --url URL1 URL2 URL3 --num-questions 10 --testset testset.json --output eval_sections.json

# # # C: judge comparison on identical samples (change ST_LLM_MODEL first)
# # python eval_rag.py --rescore eval_sections.json --output eval_sections_rejudged.json

# import argparse
# import json
# import os
# from collections import Counter

# import pandas as pd
# from dotenv import load_dotenv
# from langchain_google_genai import ChatGoogleGenerativeAI
# from ragas.metrics.collections import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

# # from app.core.config import (ST_LLM, ST_EMBEDDING, ST_LLM_PROVIDER, ST_LLM_MODEL,
# #                              ST_EMBEDDING_PROVIDER, ST_EMBEDDING_MODEL)

# load_dotenv(override=False)
# # uncomment this if quota reset
# # # RAG_ENV = ["CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "LLM_PROVIDER", "EMBED_PROVIDER",
# #            "CLOUDFLARE_LLM_MODEL", "CLOUDFLARE_EMBED_MODEL"]
# LLM_ENV = ["GEMINI_API_KEY", "GEMINI_LLM", "GEMINI_EMBEDDING"]
# MAX_PAGE_CHARS = 20000  # cap on page text sent to the question generator
# MAX_K = 8               # depth of the judge-free retrieval check

# EVALUATOR = {"llm_provider": ST_LLM_PROVIDER, "llm": ST_LLM_MODEL,
#              "embedding_provider": ST_EMBEDDING_PROVIDER, "embedding": ST_EMBEDDING_MODEL}


# def check_env():
#     missing = [k for k in RAG_ENV if not os.getenv(k)]
#     if missing:
#         raise SystemExit("Missing environment variables: " + ", ".join(missing))


# def norm(text):
#     return " ".join(text.split()).lower()


# # ---- question generation (Gemini) ------------------------------------------------------------
# def generate_testset(page_text, n, llm):
#     """One Gemini call -> up to n {question, reference, evidence}. Evidence must appear verbatim in the page."""
#     prompt = (
#         f"Read the article below and write {n + 3} different questions about it.\n"
#         "Rules:\n"
#         "- Every question must make sense on its own, for someone who has not seen the article. "
#         "Never write 'the article', 'the text', 'the table', 'the steps', 'the passage' or 'according to ...'.\n"
#         "- Cover different parts of the article. Mostly factual questions; at least one needs "
#         "information from two separate places in the text.\n"
#         "- 'reference': a short answer fully supported by the article.\n"
#         "- 'evidence': a list of 1-2 short quotes (one sentence or less each) copied EXACTLY, character "
#         "for character, from the article, containing the facts needed to answer. One quote per place the facts come from.\n"
#         'Return ONLY a JSON list: [{"question": "...", "reference": "...", "evidence": ["..."]}]\n\n'
#         f"Article:\n{page_text}"
#     )
#     raw = llm.invoke(prompt).text
#     items = json.loads(raw[raw.index("["): raw.rindex("]") + 1])
#     page_norm = norm(page_text)
#     good, dropped = [], 0
#     for i in items:
#         ev = [e for e in (i.get("evidence") or []) if isinstance(e, str) and e.strip()]
#         if i.get("question") and i.get("reference") and ev and all(norm(e) in page_norm for e in ev):
#             good.append({"question": i["question"], "reference": i["reference"], "evidence": ev})
#         else:
#             dropped += 1
#     return good[:n], dropped


# # ---- judge-free retrieval check --------------------------------------------------------------
# def retrieval_check(index, item, max_k=MAX_K):
#     """Is each evidence quote inside some chunk, and at what rank does similarity search return it?"""
#     quotes = [norm(e) for e in item["evidence"]]
#     chunk_texts = [norm(c.page_content) for c in index.chunks]
#     in_a_chunk = all(any(q in t for t in chunk_texts) for q in quotes)
#     ranked = [norm(d.page_content) for d in index.retriever.vectorstore.similarity_search(item["question"], k=max_k)]
#     ranks = [next((r for r, t in enumerate(ranked, 1) if q in t), None) for q in quotes]
#     rank = None if None in ranks else max(ranks)  # multi-quote questions need ALL quotes retrieved
#     return {"checked": True, "evidence_in_a_chunk": in_a_chunk, "rank": rank}


# def summarize_retrieval(checks, ks):
#     done = [c for c in checks if c.get("checked")]
#     if not done:
#         return None
#     n = len(done)
#     out = {"n": n, "chunk_coverage": round(sum(c["evidence_in_a_chunk"] for c in done) / n, 3)}
#     for k in ks:
#         out[f"hit@{k}"] = round(sum(c["rank"] is not None and c["rank"] <= k for c in done) / n, 3)
#     out["mrr"] = round(sum(1 / c["rank"] for c in done if c["rank"]) / n, 3)
#     return out


# # ---- RAGAS scoring (local judge) -------------------------------------------------------------
# def metric_kwargs(name, row):
#     if name == "faithfulness":
#         return dict(user_input=row["user_input"], response=row["response"],
#                     retrieved_contexts=row["retrieved_contexts"])
#     if name == "answer_relevancy":
#         return dict(user_input=row["user_input"], response=row["response"])
#     return dict(user_input=row["user_input"], reference=row["reference"],  # context_precision / context_recall
#                 retrieved_contexts=row["retrieved_contexts"])


# def score_rows(rows):
#     metrics = {
#         "faithfulness": Faithfulness(llm=ST_LLM),
#         "answer_relevancy": AnswerRelevancy(llm=ST_LLM, embeddings=ST_EMBEDDING),
#         "context_precision": ContextPrecision(llm=ST_LLM),
#         "context_recall": ContextRecall(llm=ST_LLM),
#     }
#     names = list(metrics)
#     failed, per_row = {n: 0 for n in names}, []
#     for i, row in enumerate(rows, 1):
#         print(f"Scoring sample {i}/{len(rows)} ...")
#         row_scores = {}
#         for n in names:
#             try:
#                 row_scores[n] = float(metrics[n].score(**metric_kwargs(n, row)).value)
#             except Exception as e:  # no fallback judge: record the failure and move on
#                 row_scores[n] = None
#                 failed[n] += 1
#                 print(f"[{n}] scoring failed: {type(e).__name__}: {str(e)[:200]}")
#         per_row.append(row_scores)
#     df = pd.DataFrame(per_row, columns=names).astype(float)
#     means = df.mean()  # failed (NaN) samples are skipped
#     scores = {n: (None if pd.isna(means[n]) else round(float(means[n]), 4)) for n in names}
#     return scores, failed, per_row


# def main():
#     parser = argparse.ArgumentParser(description="Evaluate rag.py with RAGAS plus judge-free retrieval checks")
#     parser.add_argument("--url", nargs="+", help="One or more web pages to index and evaluate on")
#     parser.add_argument("--num-questions", type=int, default=10, help="questions PER URL")
#     parser.add_argument("--output", default="rag_eval_scores.json")
#     parser.add_argument("--testset", default=None,
#                         help="JSON file: questions are reused from it if present, otherwise generated and saved there")
#     parser.add_argument("--rescore", default=None,
#                         help="Earlier output JSON: re-score its samples with the current local judge (no RAG/Gemini calls)")
#     args = parser.parse_args()
#     if not args.rescore and not args.url:
#         parser.error("--url is required unless --rescore is used")
#     if args.num_questions < 1:
#         parser.error("--num-questions must be at least 1")

#     # ---- re-score only ----
#     if args.rescore:
#         with open(args.rescore, encoding="utf-8") as f:
#             old = json.load(f)
#         old_samples = old.get("samples", [])
#         if not old_samples or "retrieved_contexts" not in old_samples[0]:
#             raise SystemExit("That file has no retrieved_contexts. Run this version of eval_rag.py once to create one.")
#         rows = [{k: s[k] for k in ("user_input", "retrieved_contexts", "response", "reference")} for s in old_samples]
#         scores, failed, per_row = score_rows(rows)
#         report = {"rescored_from": args.rescore, "evaluator": EVALUATOR, "scores": scores,
#                   "failed_samples_per_metric": failed,
#                   "samples": [{**s, **p} for s, p in zip(old_samples, per_row)]}
#         with open(args.output, "w", encoding="utf-8") as f:
#             json.dump(report, f, indent=2, ensure_ascii=False)
#         print(json.dumps({"scores": scores, "failed_samples_per_metric": failed}, indent=2))
#         print(f"Saved to {args.output}")
#         return

#     check_env()
#     import rag  # imported only after the env check: app.core.config reads these variables
#     # uncomment this if quota reset
#     rag_key = os.environ["CLOUDFLARE_API_TOKEN"]
#     # rag_key = os.environ["GEMINI_API_KEY"]
#     gemini_key = os.environ["GEMINI_API_KEY"]
#     gemini_model = os.environ["GEMINI_LLM"]
#     gemini_llm = ChatGoogleGenerativeAI(model=gemini_model, google_api_key=gemini_key, temperature=0, max_retries=1)

#     cache = {}
#     if args.testset and os.path.exists(args.testset):
#         with open(args.testset, encoding="utf-8") as f:
#             cache = json.load(f)

#     rows, ungrounded, rag_failures, checks = [], [], [], []
#     flag_audit = Counter()
#     n_questions = dropped = 0
#     prod_k = 4

#     for url in args.url:
#         page_text = rag.load_pages([url])[0].page_content

#         # 1) questions (reused from --testset when available, so before/after runs are comparable)
#         if url in cache:
#             testset = cache[url]
#         else:
#             try:
#                 testset, n_dropped = generate_testset(page_text[:MAX_PAGE_CHARS], args.num_questions, gemini_llm)
#             except Exception as e:
#                 raise SystemExit(f"Question generation failed for {url} ({type(e).__name__}): {str(e)[:300]}\n"
#                                  "No fallback provider is used. Check the Gemini key/quota and retry.")
#             dropped += n_dropped
#             cache[url] = testset
#             if args.testset:
#                 with open(args.testset, "w", encoding="utf-8") as f:
#                     json.dump(cache, f, indent=2, ensure_ascii=False)
#         print(f"{url}: {len(testset)} questions")
#         n_questions += len(testset)
#         if not testset:
#             continue

#         # 2) index once per page (answer_with_sources below hits the same cached index)
#         try:
#             index, _ = rag.get_page_index(url, rag_key, page_content=page_text)
#         except Exception as e:
#             raise SystemExit(f"Indexing failed for {url} ({type(e).__name__}): {str(e)[:300]}")
#         prod_k = index.retriever.search_kwargs.get("k", prod_k)

#         # 3) per question: judge-free retrieval check, then the real pipeline
#         for item in testset:
#             try:
#                 ret = retrieval_check(index, item)
#             except Exception as e:
#                 ret = {"checked": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
#             checks.append(ret)
#             try:
#                 out = rag.answer_with_sources(url, item["question"], rag_key, page_content=page_text)
#             except Exception as e:
#                 rag_failures.append({"url": url, "question": item["question"],
#                                      "error": f"{type(e).__name__}: {str(e)[:200]}"})
#                 continue
#             is_grounded = bool(out["grounded"] and out["sources"])
#             if ret.get("checked"):
#                 hit = ret["rank"] is not None and ret["rank"] <= prod_k
#                 flag_audit[("grounded" if is_grounded else "ungrounded")
#                            + ("_and_evidence_retrieved" if hit else "_and_evidence_not_retrieved")] += 1
#             if not is_grounded:
#                 ungrounded.append({"url": url, "question": item["question"], "answer": out["answer"],
#                                    "reference": item["reference"], "grounded": out["grounded"], "retrieval": ret})
#                 continue
#             rows.append({"url": url, "user_input": item["question"],
#                          "retrieved_contexts": [s["text"] for s in out["sources"]],
#                          "response": out["answer"], "reference": item["reference"], "retrieval": ret})

#     # 4) RAGAS scoring with the local judge
#     names = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
#     scores, failed, samples = {n: None for n in names}, {n: 0 for n in names}, []
#     if rows:
#         scores, failed, per_row = score_rows(rows)
#         samples = [{"url": r["url"], "user_input": r["user_input"], "response": r["response"],
#                     "reference": r["reference"], "retrieved_contexts": r["retrieved_contexts"],
#                     "retrieval": r["retrieval"], **s} for r, s in zip(rows, per_row)]

#     answered = len(rows) + len(ungrounded)
#     report = {
#         "urls": args.url,
#         "num_questions_generated": n_questions,
#         "testset": {"file": args.testset,
#                     "dropped_unverified_this_run": dropped,
#                     "note": "Questions whose evidence quote was not found verbatim in the page are dropped. "
#                             "Many drops on table-heavy pages mean tables are under-tested."},
#         "num_scored": len(rows),
#         "num_ungrounded": len(ungrounded),
#         "num_rag_failed": len(rag_failures),
#         "grounded_rate": (len(rows) / answered) if answered else None,
#         "retrieval_judge_free": summarize_retrieval(checks, sorted({1, prod_k, MAX_K})),
#         "grounded_flag_vs_retrieval": dict(flag_audit),
#         "scores_cover": "grounded answers only; ungrounded answers and failed RAG calls are excluded",
#         "scores": scores,
#         "failed_samples_per_metric": failed,
#         # uncomment this if quota reset
#         "rag_system": {"provider": "cloudflare", "llm": os.environ["CLOUDFLARE_LLM_MODEL"],
#                        "embedding": os.environ["CLOUDFLARE_EMBED_MODEL"]},
#         # "rag_system": {"provider": "gemini", "llm": os.environ["GEMINI_LLM"],
#         #                "embedding": os.environ["GEMINI_EMBEDDING"],
#                     #    "chunk_mode": getattr(rag, "CHUNK_MODE", "unknown"), "k": prod_k},
#         "evaluator": {**EVALUATOR, "question_generation_provider": "gemini",
#                       "question_generation_llm": gemini_model},
#         "reference_note": "References are LLM-generated; evidence quotes are machine-verified against the page, but answers are NOT human-verified.",
#         "samples": samples,
#         "ungrounded_answers": ungrounded,
#         "rag_failures": rag_failures,
#     }
#     with open(args.output, "w", encoding="utf-8") as f:
#         json.dump(report, f, indent=2, ensure_ascii=False)

#     print(json.dumps({k: report[k] for k in ("num_questions_generated", "num_scored", "num_ungrounded",
#                                               "num_rag_failed", "grounded_rate", "retrieval_judge_free",
#                                               "grounded_flag_vs_retrieval", "scores",
#                                               "failed_samples_per_metric")}, indent=2))
#     print(f"Saved to {args.output}")
#     rag.index_cache.clear()  # free the in-memory Chroma collections

#     if not rows:
#         raise SystemExit("No grounded answers to score (all RAG calls failed or fell back to general knowledge).")
#     if any(failed.values()):
#         print("\nWARNING: some local RAGAS evaluation jobs failed (see messages above).")
#     if all(v == len(rows) for v in failed.values()):
#         raise SystemExit("All evaluation jobs failed, so no scores were produced. Check the local evaluator errors above.")


# if __name__ == "__main__":
#     main()