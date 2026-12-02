# Helium 

Helium is a Retrieval-Augmented Generation (RAG) assistant that answers questions about the web page a user is reading. It indexes the page text on demand, retrieves the most relevant passages, and generates an answer grounded in those passages, returning the supporting chunks as sources.

![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-teal)
![RAG](https://img.shields.io/badge/RAG-orange)
![Langchain](https://img.shields.io/badge/langchain-white)
![License](https://img.shields.io/badge/license-MIT-green)


---

## 1. Introduction

**What it is.** A page-aware Q&A assistant. The prompt in `rag.py` identifies it as *"Helium, an AI web assistant"* and instructs it to answer *only* from the retrieved context.

**Problem addressed.** Long web pages are slow to read and general-purpose chat models answer without reference to the page. Helium narrows the model's input to the passages of the current page that best match the question, and tells the user when the page was not enough.

**Key capabilities (verified in `rag.py`)**

| Capability | Where |
|---|---|
| Load a page, or accept page text supplied by the caller | `load_pages`, `get_page_index(page_content=...)` |
| Trim the page to its article body | `keep_article_only` |
| Chunk, embed and store per page | `split_pages`, `build_retriever` |
| Reuse the index for follow-up questions | `IndexCache`, `get_page_index` |
| Follow-up questions ("why?") rewritten into standalone search queries | `rewrite_question` |
| Grounded answer + source chunks | `ask`, `answer_with_sources` |
| Sufficiency check with explicit general-knowledge fallback | `final_answer` |
| Retry of transient LLM failures only | `is_transient`, `ask` |


---

## 2. Technology Stack

Verified from imports and calls in `rag.py`.

| Technology | Purpose in Helium |
|---|---|
| Python | Implementation language |
| LangChain (`langchain_core`, `langchain_community`, `langchain_text_splitters`) | Prompt templates, `Document` type, `WebBaseLoader`, `RecursiveCharacterTextSplitter` |
| ChromaDB via `langchain_chroma` | Vector store; one collection per page index |
| Cloudflare Workers AI | Embeddings (`CloudflareEmbeddings` from `app.core.config`) and chat model (`ChatOpenAI` client pointed at the endpoint derived from `API_BASE_URL`, `/ai/run/` → `/ai/v1/`; model names `LLM_MODEL`, `EMBED_MODEL` come from `app.core.config`) |
| `python-dotenv` | Loads `.env` |
| `hashlib`, `threading`, `OrderedDict` (stdlib) | Cache keys, thread-safe LRU/TTL cache |
| FastAPI | Referenced in `rag.py` comments ("FastAPI runs sync endpoints in a thread pool");|
| Chrome extension (Manifest V3?) | `extension/` and `manifest.json` exist in the repo;|
| Redis ||
| RAGAS + Gemini + OLLAMA + sentence transformers | Offline evaluation in `eval_rag.py` (see §9) |

---

## 3. System Architecture

### 3.1 Verified RAG core

The diagram below covers only what `rag.py` implements. The API layer is drawn as a single caller because `rag.py` references it ("the API layer can map it with `handle_rag_error()`", "the API can show them as sources") but its code was not inspected.

```mermaid
flowchart LR
    API["API layer<br/>(caller of answer_with_sources)"]

    subgraph RAG["rag.py"]
        direction TB
        KEY["get_page_index<br/>key = sha256(url + text)[:16]<br/>+ sha256(api_key)[:8]"]
        CACHE{{"IndexCache<br/>LRU max 8, idle TTL 1800 s"}}
        LOAD["load_pages + keep_article_only<br/>(only when page_content is empty)"]
        SPLIT["split_pages<br/>1000 chars, 150 overlap"]
        STORE[("Chroma collection<br/>helium_key, in-memory")]
        RW["rewrite_question<br/>(follow-ups only)"]
        RET["Retriever<br/>top-4 similarity"]
        GEN["ask: PROMPT + LLM<br/>retry transient errors x3"]
        JUDGE["final_answer<br/>SUFFICIENT or INSUFFICIENT"]
        GK["General-knowledge answer<br/>grounded=false, sources=[]"]
    end

    EMB["Cloudflare embeddings"]
    LLM["Cloudflare chat model"]
    WEB["Web page (WebBaseLoader)"]

    API -->|"url, question, api_key,<br/>history, page_content"| KEY
    KEY --> CACHE
    CACHE -->|"miss"| LOAD
    LOAD -.-> WEB
    LOAD --> SPLIT
    SPLIT --> EMB
    EMB --> STORE
    CACHE -->|"hit: reuse index"| RET
    STORE --> RET
    API --> RW
    RW --> LLM
    RW --> RET
    RET --> GEN
    GEN --> LLM
    GEN --> JUDGE
    JUDGE --> LLM
    JUDGE -->|"SUFFICIENT"| API
    JUDGE -->|"INSUFFICIENT"| GK
    GK --> API
```

**Component responsibilities**

| Component | Responsibility |
|---|---|
| API layer *(not inspected)* | Receives the request, calls `answer_with_sources`, maps exceptions to HTTP responses |
| `get_page_index` | Builds the cache key and returns `(PageIndex, cache_hit)` |
| `IndexCache` | Thread-safe LRU + idle-TTL cache of page indexes, single-flight builds |
| `build_retriever` | Embeds chunks and writes them to a uniquely named Chroma collection |
| `ask` | Retrieves 4 chunks, builds the prompt, calls the LLM with retry |
| `final_answer` | LLM-based sufficiency check; falls back to general knowledge when insufficient |.

---

## 4. Core Workflow

`answer_with_sources(url, question, api_key, history="(none)", page_content="")` is the single entry point (`answer_from_page` is a thin wrapper returning only the answer text).

```mermaid
sequenceDiagram
    participant API as API layer
    participant R as rag.py
    participant C as IndexCache
    participant V as Chroma
    participant E as Embeddings
    participant L as LLM

    API->>R: answer_with_sources(url, question, api_key, history, page_content)
    R->>C: get_or_build(key)
    alt cache miss
        C->>R: build(): split_pages(docs)
        R->>E: embed chunks
        R->>V: create collection helium_key
    else cache hit
        C-->>R: existing PageIndex
    end
    opt history is not "(none)"
        R->>L: rewrite_question
        L-->>R: standalone search query
    end
    R->>E: embed search query
    R->>V: similarity search, k=4
    V-->>R: 4 chunks
    R->>L: ask(): PROMPT(context, history, question)
    L-->>R: RAG answer
    R->>L: final_answer(): sufficiency check against full page text
    alt SUFFICIENT
        R-->>API: answer, sources = 4 chunks, grounded = true
    else INSUFFICIENT
        R->>L: general-knowledge prompt
        L-->>R: answer
        R-->>API: answer, sources = [], grounded = false
    end
```

Returned structure: `{"answer", "sources": [{"id", "text"}], "grounded", "cache_hit"}`.

**Observations from the implementation**

- The sufficiency check in `final_answer` is given **all chunks of the page** (`"\n\n".join(doc.page_content for doc in index.chunks)`), not just the 4 retrieved ones. "Sufficient" therefore means *the answer is adequate*, not *the retrieved chunks supported it*.
- LLM calls per request: 2 on the common path (`ask` + `final_answer`); +1 for a follow-up (rewrite); +1 on fallback.
- Embedding calls: all chunks once per cache miss, plus one query embedding per question.

---

## 5. Retrieval-Augmented Generation Pipeline

| Stage | Implementation | Why it matters |
|---|---|---|
| Loading | `WebBaseLoader(..., bs_get_text_kwargs={"separator": "\n", "strip": True})` | Line breaks are preserved so the splitter can cut on line boundaries rather than mid-sentence |
| Extraction | `keep_article_only` keeps text from the line above `Last Updated` to the last `Comment` line; otherwise prints a warning and keeps the full page | Removes navigation and footer noise. The markers are site-specific, so other sites fall back to the full page |
| Chunking | `RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)` | Recursive splitting; overlap reduces answers lost at chunk edges. **Not section-aware** — no heading-based chunking exists in `rag.py` |
| Empty page | `split_pages` raises `ValueError("No content extracted from the webpages!")` | Fails fast instead of indexing nothing |
| Embedding | `CloudflareEmbeddings(api_key=...)`; no `task_type` is set (comment documents the choice from the earlier Gemini embeddings) | — |
| Storage | `Chroma.from_documents(..., collection_name="helium_<key>")` | Per-page collection (see §7) |
| Retrieval | `as_retriever(search_kwargs={"k": 4})`, plain similarity search | Simple and predictable; no re-ranking or hybrid search |
| Query rewrite | `rewrite_question` turns follow-ups into standalone queries; returns the original question on failure | Retrieval does not see chat history, so "why?" would otherwise retrieve poorly |
| Generation | `PROMPT | llm`; answer from context only; says what is missing for partial coverage; "I don't know" only if nothing is relevant | Grounding |
| Attribution | `sources` = the retrieved chunks, empty when the answer came from general knowledge | The UI never shows sources for an answer they did not support |

---

## 6. Caching and Performance Optimization

### 6.1 What exists in `rag.py`: a per-page, in-process index cache

Before this cache, splitting, embedding and building Chroma ran on every question. The index depends only on the page text, so `IndexCache` keeps it.

| Property | Implementation |
|---|---|
| Type | In-process memory; **not Redis** |
| Cached value | `PageIndex(retriever, chunks, collection_name, last_used)` — i.e. the embedded Chroma collection |
| Key | `sha256(url + "\0" + page_text)[:16]` + `"_"` + `sha256(api_key)[:8]` |
| Why the key hash | The cached retriever embeds queries with the key it was built with; sharing it across users would bill one user's quota for another |
| Eviction | LRU, `HELIUM_INDEX_CACHE_SIZE` (default 8); idle TTL, `HELIUM_INDEX_CACHE_TTL` seconds (default 1800) |
| Cleanup | Evicted/cleared entries call `delete_collection()` on their Chroma collection |
| Concurrency | One global lock for the table, plus a per-key build lock so concurrent requests for the same page build it once |
| Invalidation | Implicit: changed page text → different hash → new index. No explicit invalidate API; `clear()` drops everything |
| Observability | `stats()` returns hits, misses, size, hit_rate; every response carries `cache_hit` |

**Limitations:** the cache is per process (lost on restart, not shared between workers) and the hit rate applies to *indexes*, not to answers — every question still calls the LLM.



### 6.3 Other optimisations in the code

- Page text can be supplied by the caller (`page_content`), which avoids a second download.
- Single-flight index builds avoid duplicate embedding work under concurrency.
- `max_tokens=8192`, `timeout=60`, `max_retries=1` bound LLM calls.

---

## 7. Security and Data Protection

| Topic | What `rag.py` actually does |
|---|---|
| API key handling | Passed in per call (`api_key` argument) and handed to the LLM/embedding clients. `rag.py` does not store it |
| Key in cache key | SHA-256 of the key, truncated to 8 hex characters, partitions the cache. This is **hashing for partitioning, not encryption** |
| Encryption |
| Data isolation | Each page index has its own Chroma collection `helium_<content-hash>_<key-hash>`. The comment in `build_retriever` records the earlier bug: all requests shared the default `langchain` collection, causing duplicates and retrieval of other pages' chunks |
| Prompt handling | Context is wrapped as `[Source: url]` blocks and the prompt restricts answers to that context. Page text is untrusted input and is placed in the prompt; prompt-injection hardening is not implemented here |
| Storage | The Chroma client is in-memory and process-wide (per the code comment); nothing is persisted by `rag.py` |

---

## 8. Error Handling and Reliability

| Case | Behaviour |
|---|---|
| Transient LLM error | `is_transient` matches `UNAVAILABLE`, `503`, `OVERLOADED`, `DEADLINE`, `TIMEOUT`, `TIMED OUT`, `INTERNAL` in the exception type/message. `ask` retries up to `MAX_ATTEMPTS = 3` with sleeps of 5 s then 10 s |
| Permanent error (invalid key 401/403, quota 429) | Not retried (retrying cannot fix them); re-raised immediately so the API layer can map it with `handle_rag_error()` |
| No failure text as answer | Exceptions propagate; an error message is never stored as an answer |
| Client-level retry | `ChatOpenAI(max_retries=1, timeout=60)` adds one client retry underneath the loop |
| Rewrite failure | `rewrite_question` catches the exception and searches with the original question |
| Empty page | `ValueError` from `split_pages` |
| Sufficiency check / fallback call | No retry or try/except in `final_answer`; its failure propagates |

---

## 9. Performance Evaluation

`eval_rag.py` is a standalone RAGAS harness. Per its docstring: the RAG system (`rag.answer_with_sources`) is the system under test, question/reference generation and judging use Gemini, only grounded answers with their retrieved chunks are scored, and fallback answers and failed calls are reported separately. Metrics: faithfulness, answer relevancy, context precision, context recall. Results are written to JSON.

| Metric | Before | After | Source |
|---|---|---|---|
| Embedding workload reduction | — | — | *not yet populated* |
| Embedding execution time | — | — | *not yet populated* |
| Cache hit rate | — | — | *not yet populated* |
| Median / p95 latency | — | — | *not yet populated* |
| Retrieval Hit@1 / MRR | — | — | *not yet populated* |
| RAGAS scores (4 metrics) | — | — | *not yet populated* |

**Evaluation caveats to state alongside the numbers:** references are LLM-generated and not human-verified; scores come from a small question set; when the judge and the RAG model are the same family, scores are biased upward; ungrounded (fallback) answers are excluded from RAGAS averages, so scores describe only answers the pipeline grounded in the page.

---

## 10. Challenges and Engineering Decisions

Each item below is documented by a comment or code path in `rag.py`.

| Challenge | Decision |
|---|---|
| Re-embedding the page on every question | `IndexCache` keyed on URL + page text + key hash |
| Pages contaminating each other | Unique Chroma collection per index (`helium_<key>`) instead of the shared default collection |
| Concurrent requests building the same index | Per-key build locks (single-flight) |
| Stale or unbounded memory | LRU size limit, idle TTL, `delete_collection()` on eviction |
| Follow-up questions retrieving poorly | `rewrite_question` produces a standalone search query; the original question and history still go into the prompt |
| Retrieval noise from page chrome | `keep_article_only`; line-preserving text extraction |
| Wasteful retries | Only transient errors are retried; 401/403/429 fail fast |
| Page does not contain the answer | Sufficiency check + explicit general-knowledge fallback, with `grounded` and empty `sources` so the UI is not misleading |

---

## 11. Conclusion and Future Scope

**Summary.** `rag.py` is a compact, well-instrumented RAG core: per-page isolated vector collections, a thread-safe index cache, follow-up-aware retrieval, selective retries and an honest grounded/ungrounded signal.

---

## Appendix A — Configuration read by `rag.py`

| Variable | Used for | Default |
|---|---|---|
| `HELIUM_INDEX_CACHE_SIZE` | Max cached page indexes | `8` |
| `HELIUM_INDEX_CACHE_TTL` | Idle seconds before eviction | `1800` |
| `USER_AGENT` | Set to `Helium/1.0` if unset, before `WebBaseLoader` is used | `Helium/1.0` |
| `API_BASE_URL`, `HEADERS`, `LLM_MODEL`, `EMBED_MODEL`, `CloudflareEmbeddings`, `run` | Imported from `app.core.config` | defined there |
