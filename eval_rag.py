"""Evaluate the Helium RAG pipeline (rag.py) with RAGAS.
Strict provider separation:
  * RAG system under test (rag.py)  -> Cloudflare only (configured via env / app.core.config).
  * Question generation + RAGAS     -> Gemini only (one LLM, GEMINI_LLM, plus GEMINI_EMBEDDING).
There is no fallback: if a Gemini or Cloudflare call fails, the error is reported, never rerouted.

Only answers grounded in retrieved page chunks are scored. Ungrounded (general-knowledge fallback)
answers and failed RAG calls are listed separately in the JSON and excluded from the averages.
Usage:
  python eval_rag.py --url "<article url>" --num-questions 5 --output rag_eval_scores.json
"""
import argparse
import json
import os
import pandas as pd
from dotenv import load_dotenv

#gemini llm,embedding imports------
# from google import genai
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
# from ragas.embeddings import GoogleEmbeddings
# from ragas.llms import llm_factory

from ragas import EvaluationDataset, evaluate
# from ragas.embeddings import LangchainEmbeddingsWrapper
# from ragas.llms import LangchainLLMWrapper
from ragas.metrics.collections import ( Faithfulness, ContextPrecision, ContextRecall, AnswerRelevancy,)
from ragas.run_config import RunConfig

from app.core.config import ST_LLM, ST_EMBEDDING

load_dotenv()  # same .env the application uses

#uncomment this if quota reset
# RAG_ENV = ["CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "LLM_PROVIDER", "EMBED_PROVIDER",
#            "CLOUDFLARE_LLM_MODEL", "CLOUDFLARE_EMBED_MODEL"]
RAG_ENV = ["GEMINI_API_KEY", "GEMINI_LLM", "GEMINI_EMBEDDING"]
# EVAL_ENV = ["GEMINI_API_KEY", "GEMINI_LLM", "GEMINI_EMBEDDING"]
EVAL_ENV = []

MAX_PAGE_CHARS = 20000  # cap on page text sent to the question generator (cost control)

# Local RAGAS evaluator
# evaluator_llm = LangchainLLMWrapper(ST_LLM)
# evaluator_embeddings = LangchainEmbeddingsWrapper(ST_EMBEDDING)
evaluator_llm = ST_LLM
evaluator_embeddings = ST_EMBEDDING

def check_env():
    missing = [k for k in RAG_ENV + EVAL_ENV if not os.getenv(k)]
    if missing:
        raise SystemExit("Missing environment variables: " + ", ".join(missing))
    #uncomment this if quota reset
    # for k in ("LLM_PROVIDER", "EMBED_PROVIDER"):
    #     if os.environ[k].strip().lower() != "cloudflare":
    #         raise SystemExit(f"{k} must be 'cloudflare' for the RAG system under test (got {os.environ[k]!r}).")


def generate_testset(page_text, n, llm):
    """One Gemini call -> n {question, reference} pairs drawn from the page text."""
    prompt = (
        f"Read the article below and write {n} different questions a reader might ask about it.\n"
        "Cover different parts of the article. Include mostly factual questions and at least "
        "one that needs information from two places in the text.\n"
        "For each question give a short reference answer that is fully supported by the article.\n"
        'Return ONLY a JSON list: [{"question": "...", "reference": "..."}]\n\n'
        f"Article:\n{page_text}"
    )
    raw = llm.invoke(prompt).text
    items = json.loads(raw[raw.index("["): raw.rindex("]") + 1])
    return [i for i in items if i.get("question") and i.get("reference")][:n]


def main():
    parser = argparse.ArgumentParser(description="Evaluate rag.py (Cloudflare) with RAGAS (Gemini)")
    parser.add_argument("--url", required=True, help="Web page to index and evaluate on")
    parser.add_argument("--num-questions", type=int, default=5)
    parser.add_argument("--output", default="rag_eval_scores.json")
    args = parser.parse_args()
    if args.num_questions < 1:
        parser.error("--num-questions must be at least 1")

    check_env()
    import rag  # imported only after the env check: app.core.config reads these variables
    #uncomment this if quota reset
    # rag_key = os.environ["CLOUDFLARE_API_TOKEN"]
    rag_key = os.environ["GEMINI_API_KEY"]
    gemini_key = os.environ["GEMINI_API_KEY"]
    gemini_model = os.environ["GEMINI_LLM"]

    # Gemini only: one LLM for question generation and judging, plus the evaluation embeddings.
    gemini_llm = ChatGoogleGenerativeAI(model=gemini_model, google_api_key=gemini_key, temperature=0, max_retries=1)
    # gemini_emb = GoogleGenerativeAIEmbeddings(model=os.environ["GEMINI_EMBEDDING"], google_api_key=gemini_key)

    # 1) Load the page once with the app's loader; page_content below avoids a second download.
    page_text = rag.load_pages([args.url])[0].page_content

    # 2) Build the (unverified) evaluation set with Gemini.
    try:
        testset = generate_testset(page_text[:MAX_PAGE_CHARS], args.num_questions, gemini_llm)
    except Exception as e:
        raise SystemExit(f"Question generation failed ({type(e).__name__}): {str(e)[:300]}\n"
                         "No fallback provider is used. Check the Gemini key/quota and retry.")
    print(f"Generated {len(testset)} questions")

    # 3) Run the real pipeline (Cloudflare). Only grounded answers with their real retrieved chunks are scored.
    rows, ungrounded, rag_failures = [], [], []
    for item in testset:
        try:
            out = rag.answer_with_sources(args.url, item["question"], rag_key, page_content=page_text)
        except Exception as e:
            rag_failures.append({"question": item["question"], "error": f"{type(e).__name__}: {str(e)[:200]}"})
            continue
        if not out["grounded"] or not out["sources"]:
            # The entry point returns no chunks for general-knowledge fallbacks, so there is nothing to score.
            ungrounded.append({"question": item["question"], "answer": out["answer"],
                               "reference": item["reference"], "grounded": out["grounded"]})
            continue
        rows.append({"user_input": item["question"], "retrieved_contexts": [s["text"] for s in out["sources"]],
                     "response": out["answer"], "reference": item["reference"]})

    # 4) RAGAS scoring with Gemini as judge and embeddings (skipped when nothing is scorable).
     # 4) RAGAS scoring: collections API, one sample at a time, Gemini judge only.
     #4 ) # RAGAS scoring with local Qwen LLM and Sentence Transformers embeddings
    metrics = {
        "faithfulness": Faithfulness(llm=evaluator_llm),
        "answer_relevancy": AnswerRelevancy(llm=evaluator_llm, embeddings=evaluator_embeddings),
        "context_precision": ContextPrecision(llm=evaluator_llm),
        "context_recall": ContextRecall(llm=evaluator_llm),
    }
    names = list(metrics)

    def metric_kwargs(name, row):
        if name == "faithfulness":
            return dict(user_input=row["user_input"], response=row["response"],
                        retrieved_contexts=row["retrieved_contexts"])
        if name == "answer_relevancy":
            return dict(user_input=row["user_input"], response=row["response"])
        # context_precision, context_recall
        return dict(user_input=row["user_input"], reference=row["reference"],
                    retrieved_contexts=row["retrieved_contexts"])

    scores, failed, samples = {n: None for n in names}, {n: 0 for n in names}, []
    if rows:
        per_row = []
        for row in rows:
            row_scores = {}
            for n in names:
                try:
                    row_scores[n] = float(metrics[n].score(**metric_kwargs(n, row)).value)
                except Exception as e:  # no fallback provider: record the failure and move on
                    row_scores[n] = None
                    failed[n] += 1
                    print(f"[{n}] scoring failed: {type(e).__name__}: {str(e)[:200]}")
            per_row.append(row_scores)

        df = pd.DataFrame(per_row, columns=names).astype(float)
        means = df.mean()  # NaN (failed) samples are skipped
        scores = {n: (None if pd.isna(means[n]) else round(float(means[n]), 4)) for n in names}
        samples = [{"user_input": r["user_input"], "response": r["response"],
                    "reference": r["reference"], **s} for r, s in zip(rows, per_row)]
     

    answered = len(rows) + len(ungrounded)
    report = {
        "url": args.url,
        "num_questions_generated": len(testset),
        "num_scored": len(rows),
        "num_ungrounded": len(ungrounded),
        "num_rag_failed": len(rag_failures),
        "grounded_rate": (len(rows) / answered) if answered else None,
        "scores_cover": "grounded answers only; ungrounded answers and failed RAG calls are excluded",
        "scores": scores,
        "failed_samples_per_metric": failed,
        #uncomment this if quota reset
        # "rag_system": {"provider": "cloudflare", "llm": os.environ["CLOUDFLARE_LLM_MODEL"],
        #                "embedding": os.environ["CLOUDFLARE_EMBED_MODEL"]},
        "rag_system": {
            "provider": "gemini",
            "llm": os.environ["GEMINI_LLM"],
            "embedding": os.environ["GEMINI_EMBEDDING"]
        },
        # "evaluator": {"provider": "gemini", "llm": gemini_model,  # question generation + judging
        #               "embedding": os.environ["GEMINI_EMBEDDING"]},
        "evaluator": {
            "llm_provider": "ollama",
            "llm": "qwen2.5:3b",
            "embedding_provider": "sentence-transformers",
            "embedding": "sentence-transformers/multi-qa-MiniLM-L6-cos-v1",
            "question_generation_provider": "gemini",
            "question_generation_llm": gemini_model
        },
        "reference_note": "References are LLM-generated from the page and NOT human-verified ground truth.",
        "samples": samples,
        "ungrounded_answers": ungrounded,
        "rag_failures": rag_failures,
    }
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(json.dumps({k: report[k] for k in ("num_questions_generated", "num_scored", "num_ungrounded",
                                              "num_rag_failed", "grounded_rate", "scores",
                                              "failed_samples_per_metric")}, indent=2))
    print(f"Saved to {args.output}")
    rag.index_cache.clear()  # free the in-memory Chroma collection

    if not rows:
        raise SystemExit("No grounded answers to score (all RAG calls failed or fell back to general knowledge).")
    if any(failed.values()):
        # print("\nWARNING: some Gemini evaluation jobs failed (e.g. quota or rate limits). The underlying errors "
        #       "are logged above by RAGAS. No other provider was used; failed samples are null in the JSON.")
        print("\nWARNING: some local RAGAS evaluation jobs failed")
    if all(v == len(rows) for v in failed.values()):
        raise SystemExit("All evaluation jobs failed, so no scores were produced. Check the local evaluator and RAGAS errors above.")


if __name__ == "__main__":
    main()