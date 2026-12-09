# """Judge-free chunking comparison on the saved test set. No LLM, no Ollama."""
# #uncomment it during test, use ollama, gemini is expensive
# import rag
# import argparse
# import json
# import os
# from app.core import config
# from dotenv import load_dotenv
# from langchain_core.documents import Document
# load_dotenv(override=False) 

# from eval_rag import retrieval_check, summarize_retrieval  # loads the local embedding model (a few seconds)


# def main():
#     p = argparse.ArgumentParser()
#     p.add_argument("--testset", default="testset.json")
#     args = p.parse_args()
#     with open(args.testset, encoding="utf-8") as f:
#         testset = json.load(f)
#     # key = os.environ["GEMINI_API_KEY"]
#     embeddings = config.ST_EMBEDDING
#     pages = {u: rag.load_pages([u])[0].page_content for u in testset}

#     both_results = {}
#     for mode in ("fixed", "sections"):
#         rag.CHUNK_MODE = mode          # split_pages reads this at call time
#         rag.index_cache.clear()        # the cache key ignores chunk mode, so drop old indexes
#         print(f"\n=== chunk mode: {mode} ===")
#         for url, items in testset.items():
#             # index, _ = rag.get_page_index(url, key, page_content=pages[url])
#             chunks = rag.split_pages([Document(page_content=pages[url])])
#             collection_name = f"local_{mode}_{abs(hash(url))}"
#             vectorstore = rag.Chroma.from_documents(documents=chunks, embedding=embeddings, collection_name=collection_name)
#             index = rag.PageIndex(chunks=chunks, retriever=vectorstore.as_retriever(), collection_name=collection_name)
#             # index = rag.Chroma.from_documents(chunks, embeddings)
#             checks = [retrieval_check(index, it) for it in items]
            
#             both_results[url] = {
#                 "num_chunks": len(index.chunks),
#                 "num_questions": len(items),
#                 "metrics": summarize_retrieval(checks, [1, 4, 8]),
#                 "questions": [
#                     {
#                         "question": it["question"],
#                         "rank": c["rank"],
#                         "evidence_in_a_chunk": c["evidence_in_a_chunk"]
#                     }
#                     for it, c in zip(items, checks)
#                 ]
# }
#             print(f"\n{url}  ({len(index.chunks)} chunks, {len(items)} questions)")
#             print(json.dumps(summarize_retrieval(checks, [1, 4, 8])))
#             for it, c in zip(items, checks):
#                 note = "" if c["evidence_in_a_chunk"] else "  <- evidence split across chunks"
#                 print(f"  rank={c['rank']}{note}  {it['question'][:90]}")

#         filename = f"eval_{mode}.json"
#         with open(filename, "w", encoding="utf-8") as f:
#             json.dump(both_results, f, indent=4, ensure_ascii=False)

#         print(f"Saved {filename}")
#     rag.index_cache.clear()


# if __name__ == "__main__":
#     main()