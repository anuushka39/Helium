# Helium

**A Chrome extension for contextual question-answering over webpages, powered by retrieval-augmented generation (RAG).**

![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-teal)
![RAG](https://img.shields.io/badge/RAG-orange)
![Langchain](https://img.shields.io/badge/langchain-white)
![License](https://img.shields.io/badge/license-MIT-green)

Try it out :
**Microsoft Edge Add-ons:** Coming soon! Submission under review.

Manual Installation (Available Now)

**[⬇️ Download Helium for Microsoft Edge](../../releases/latest)**

#### Installation Steps

1. Download the latest `Helium.zip` package.
2. Extract the ZIP file.
3. Open `edge://extensions/` in Microsoft Edge.
4. Enable **Developer mode**.
5. Click **Load unpacked**.
6. Select the extracted Helium folder containing `manifest.json`.

That's it! Helium is ready to use.

Backend Status : Helium's backend is hosted on Render.

API Key : You'll need your own Gemini API key to use the extension.

-----


Helium lets users ask questions about the webpage they are currently viewing. A Chrome extension provides the chat interface, while a FastAPI backend extracts and processes page content, retrieves relevant passages from a ChromaDB vector store, and uses Google Gemini to generate answers with supporting source excerpts.

## Features

- **Contextual webpage Q&A:** Ask questions about the active webpage from the browser extension.
- **Source-aware answers:** Return the retrieved passages used to answer a question.
- **RAG pipeline:** Extract webpage text, split it into chunks, generate embeddings, retrieve relevant chunks, and generate an answer with Gemini.
- **Section-aware chunking:** Split pages at sequential numbered headings where possible, with fixed-size chunking as a fallback.
- **Per-page vector isolation:** Build uniquely named ChromaDB collections for page indexes to avoid mixing chunks from different pages.
- **Per-page index reuse:** Reuse an existing retriever for repeated questions about the same page.
- **Conversation history:** Store chat history in Redis, with a configured history limit and expiry.
- **Encrypted chat history:** The backend configuration requires a chat-encryption key, and the chat routes handle Fernet `InvalidToken` errors when reading history.
- **Failure handling:** Retry selected transient model failures while allowing non-transient failures to reach the API error handler.

## Architecture

The following diagram summarizes the main request path visible in the backend. The extension communicates with FastAPI; the backend coordinates Redis-backed chat history and the RAG pipeline. The RAG pipeline uses ChromaDB for vector retrieval and Gemini for embeddings and generation.

```mermaid
flowchart TD
    U[User] --> EXT[Chrome Extension<br/>Chat UI]
    EXT -->|HTTP JSON request| API[FastAPI Application]

    API --> ROUTES[API Routers<br/>/ask · /history · /verify-key]
    ROUTES --> CHAT[Chat Service]
    CHAT <--> REDIS[(Redis<br/>Conversation History)]

    ROUTES --> RAG[RAG Orchestrator]
    RAG --> PAGE[Webpage Content<br/>Extraction / Preprocessing]
    PAGE --> SPLIT[Section-aware Chunking<br/>Fixed-size fallback]
    SPLIT --> EMB[Gemini Embeddings]
    EMB --> CHROMA[(ChromaDB<br/>Page-specific Collection)]

    RAG --> RET[Similarity Retrieval<br/>Top 4 Chunks]
    CHROMA --> RET
    RET --> CTX[Retrieved Context +<br/>Conversation History]
    CTX --> LLM[Gemini LLM]
    LLM --> CHECK[Answer Sufficiency Check]
    CHECK --> OUT[Answer + Source Excerpts]
    OUT --> API
    API --> EXT
    EXT --> U
```

### Main components

| Component | Responsibility |
|---|---|
| Chrome extension | Provides the browser-side chat experience and sends webpage questions to the backend. |
| FastAPI | Exposes the application endpoints and coordinates chat and RAG operations. |
| RAG pipeline (`rag.py`) | Loads or receives page text, chunks it, builds/reuses a retriever, retrieves context, and generates answers. |
| Google Gemini | Supplies text embeddings and LLM responses. |
| ChromaDB | Stores vectors and supports similarity retrieval. Each page index is assigned a distinct collection name. |
| Redis | Stores conversation history. The chat configuration defines a maximum history length and a 30-day TTL. |
| In-process index cache | Reuses page retrievers within the running backend process using an LRU and idle-time policy. |

## Request lifecycle

1. The user opens the extension and submits a question about a webpage.
2. The extension sends the question, page URL, page content, and the user's Gemini API key to the FastAPI `/ask` endpoint.
3. The chat route loads the conversation history from Redis and formats it for the RAG pipeline.
4. The RAG layer obtains a page index. If page text is supplied by the request, it is used; otherwise, the backend can load the URL with LangChain's `WebBaseLoader`.
5. The page is split into numbered sections when the expected sequential headings are present. If suitable sections are not found, fixed-size splitting is used.
6. The backend creates or reuses a page-specific ChromaDB retriever and retrieves the four closest chunks for the query.
7. Gemini generates an answer using the retrieved context and conversation history. A follow-up question can first be rewritten into a standalone search query.
8. A sufficiency check determines whether the answer is supported by the retrieved page excerpts. If the page context is insufficient, the current implementation can fall back to a general-knowledge answer.
9. The route saves the conversation and returns the answer, source excerpts, and a cache-hit indicator to the extension.

```mermaid
sequenceDiagram
    actor User
    participant Ext as Chrome Extension
    participant API as FastAPI
    participant Redis
    participant RAG as RAG Pipeline
    participant Cache as In-process Index Cache
    participant DB as ChromaDB
    participant Gemini

    User->>Ext: Ask question about current page
    Ext->>API: POST /ask
    API->>Redis: Load conversation history
    Redis-->>API: Previous messages
    API->>RAG: Question + URL + page text + history
    RAG->>Cache: Lookup page index
    alt Cache hit
        Cache-->>RAG: Existing retriever
    else Cache miss
        RAG->>RAG: Extract and chunk page content
        RAG->>Gemini: Generate document embeddings
        Gemini-->>RAG: Embeddings
        RAG->>DB: Create page-specific vector collection
        DB-->>RAG: Retriever
        RAG->>Cache: Store page index
    end
    RAG->>Gemini: Rewrite follow-up if needed
    RAG->>DB: Retrieve top 4 chunks
    DB-->>RAG: Relevant passages
    RAG->>Gemini: Generate and check answer
    Gemini-->>RAG: Answer
    RAG-->>API: Answer + sources + cache status
    API->>Redis: Save conversation history
    API-->>Ext: JSON response
    Ext-->>User: Display answer and sources
```

## Retrieval-augmented generation

The RAG implementation is organized around the following stages:

1. **Content loading:** The backend accepts page content from the request. It also contains a `WebBaseLoader` path for loading a URL when page content is not supplied.
2. **Preprocessing:** A page-cleaning helper attempts to retain the article region between page markers. If the markers are not found, it keeps the full extracted text.
3. **Chunking:** The default chunk mode is `sections`. Sequential numbered headings are detected and used as boundaries. Long sections are further split; pages without enough numbered sections use a recursive fixed-size splitter (1,000-character chunks with 150-character overlap).
4. **Embedding and storage:** `GoogleGenerativeAIEmbeddings` generates vectors, which are stored in ChromaDB.
5. **Retrieval:** The retriever requests the four chunks most similar to the query.
6. **Generation:** Gemini receives the retrieved passages, question, and conversation history. The prompt instructs it to answer from the supplied context and identify missing information.
7. **Source handling:** Retrieved passages are returned as sources when the answer is grounded in the page. When the fallback uses general knowledge, the source list is empty and the response marks the answer as not grounded in the page.

For follow-up questions, the pipeline can rewrite a short question (for example, “why?”) into a standalone search query using the conversation history. If rewriting fails, it falls back to the original question.

## Caching and storage

Helium uses two distinct storage/caching mechanisms. They serve different purposes.

### Redis: conversation history

The chat service is called by the `/ask`, `/history`, and `DELETE /history` routes. The configuration includes Redis connection settings, a maximum of 10 history messages, and a 30-day chat TTL. A `CHAT_ENCRYPTION_KEY` is required by the backend configuration; the chat routes also handle Fernet `InvalidToken` errors when history cannot be decrypted.

Redis is used for chat-history persistence. It should not be described as the vector-index cache or as a response cache.

### In-process page-index cache

`rag.py` also defines a thread-safe LRU cache for page indexes:

- Default maximum entries: **8**
- Default idle TTL: **1,800 seconds (30 minutes)**
- Cache key: derived from the page URL, page text hash, and a hash of the supplied API key.
- Concurrent requests for the same key use a per-key build lock to avoid building the same index simultaneously.
- Expired or least-recently-used entries are evicted, and their associated ChromaDB collections are deleted.

This cache avoids repeating page splitting, document embedding, and retriever construction for repeated questions about an unchanged page. A changed page body produces a different content hash and therefore a new index.

## Security and reliability

- **API-key verification:** `POST /verify-key` sends a short generation request to Gemini and returns whether the verification request succeeded. Verification therefore depends on the selected Gemini model being available, not solely on whether the key string is syntactically valid.
- **Key handling:** The `/ask` request schema accepts a Gemini API key for the RAG call. Keep real keys out of source control, logs, screenshots, and shared configuration files.
- **Chat-history protection:** The backend requires `CHAT_ENCRYPTION_KEY`; Fernet token errors are handled by the chat routes. The key must be configured consistently anywhere encrypted history is read.
- **Page isolation:** Each page index uses a distinct ChromaDB collection name, avoiding a shared default collection for unrelated page content.
- **CORS:** The FastAPI application restricts allowed origins to the configured extension ID. When no ID is configured, it uses a Chrome-extension-origin pattern as a development fallback. CORS is an origin policy, not user authentication.
- **Transient failures:** The RAG call retries errors classified as temporary (such as service unavailability, overload, deadline, and timeout conditions), with increasing waits between attempts. Non-transient errors are raised to the API layer rather than being returned as normal answer text.
- **Redis failures:** The history routes return a service-unavailable response when Redis cannot be reached.


## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/` | Basic API health/message response. |
| `POST` | `/verify-key` | Tests the supplied Gemini key by making a small Gemini generation request. |
| `POST` | `/ask` | Generates a webpage-grounded answer and returns sources and cache status. |
| `GET` | `/history?url=...` | Retrieves conversation history for a webpage. |
| `DELETE` | `/history?url=...` | Deletes conversation history for a webpage. |

The exact request and response fields are defined by the Pydantic schemas in `app/models/schemas.py`.

## Performance evaluation

The following values are from the project's supplied benchmark comparison. They are observations from those runs, not a controlled proof that any single change caused the full latency difference.

| Metric | Baseline | Improved | Observed change |
|---|---:|---:|---:|
| Successful questions | 25 | 40 | Different sample counts |
| Error events | 35 | 20 | Fewer observed errors |
| Median response latency | 48.652 s | 36.590 s | 24.8% lower |
| P95 response latency | 102.299 s | 63.078 s | 38.3% lower |
| Embedding texts per question | 59.720 | 10.800 | 81.9% lower |
| Embedding time per question | 1.950 s | 0.482 s | 75.3% lower |
| LLM calls per question | 2.080 | 2.000 | 3.8% lower |
| Input tokens per question | 9,823.240 | 9,400.050 | 4.3% lower |
| Output tokens per question | 1,684.720 | 1,595.700 | 5.3% lower |
| Index-cache hit rate | — | 80% | — |

**How to read the latency metrics:** Median is the middle response time: half of successful responses were faster and half slower. P95 is the 95th-percentile response time: 95% of successful responses completed within that time.

**Retrieval experiment:** In a 10-question evaluation on one substantive webpage, section-aware chunking changed Hit@1 from **0.50 to 1.00** and MRR from **0.733 to 1.00**. Hit@4 remained 1.00 in both configurations. This is an encouraging, narrow result; it does not establish the same improvement across arbitrary webpages or multi-hop questions.

**Benchmark limitations:** The latency comparison had different successful-question counts (25 versus 40) and different error-event counts (35 versus 20). Treat the latency values as observed benchmark results, not a directly controlled attribution to a particular optimization. The section-chunking evaluation used a small question set on one substantive page, so broader generalization has not been established.

## Technology stack

| Technology | Role |
|---|---|
| Python | Backend and RAG implementation |
| FastAPI | HTTP API and request routing |
| Chrome Extension APIs | Browser extension integration and local extension functionality |
| LangChain | Document loading, prompt composition, splitting, embeddings and retriever integration |
| Google Gemini | Text embeddings and answer generation |
| ChromaDB | Vector storage and similarity retrieval |
| Redis | Conversation-history storage |
| Fernet (`cryptography`) | Encrypted chat-history token handling |
| Pydantic | Request-schema validation |
| Uvicorn | ASGI development/runtime server |

## Project structure

The repository includes the following main areas:

```text
Helium/
├── app/
│   ├── core/          # Application configuration
|   ├── database/      #redis client.py 
│   ├── models/        # Request/response schemas
│   ├── routers/       # Chat and API-key routes
│   └── services/      # Chat-history and error-handling services
├── extension/         # Chrome extension UI and browser-side logic
├── evals/             # Evaluation scripts and results
├── stories/           # Project-related supporting material
├── chroma_db/         # Local ChromaDB data directory
├── main.py            # FastAPI application entry point
├── rag.py             # RAG pipeline, retrieval and page-index cache
├── eval_rag.py        # RAG evaluation entry point
├── requirements.txt   # Python dependencies
└── sampleDotEnv.txt   # Example environment configuration
```

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/anuushka39/Helium.git
cd Helium
```

### 2. Create and activate a virtual environment

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root. Use the sample configuration as a starting point and provide your own values.

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_LLM=your_available_gemini_model
GEMINI_EMBEDDING=your_gemini_embedding_model

REDIS_HOST=your_redis_host
REDIS_PORT=your_redis_port
REDIS_USERNAME=default
REDIS_PASSWORD=your_redis_password
REDIS_SSL=false

CHAT_ENCRYPTION_KEY=your_fernet_key
EXTENSION_ID=your_chrome_extension_id
```

Generate a Fernet key for `CHAT_ENCRYPTION_KEY` using a trusted local method, and keep it private. Do not commit `.env` or real credentials to Git.

The backend configuration requires `CHAT_ENCRYPTION_KEY`. Redis connection settings must match the Redis instance you use. Set `REDIS_SSL=true` when your Redis provider requires TLS.

### 5. Start the backend

From the repository root:

```bash
uvicorn main:app --reload
```

The API is then available locally at:

```text
https://helium-6cnm.onrender.com
```

The root endpoint can be used for a basic startup check. Interactive API documentation is available at `/docs` while the development server is running.

### 6. Load the Chrome extension

1. Open `chrome://extensions` in Chrome.
2. Enable **Developer mode**.
3. Select **Load unpacked**.
4. Choose the extension directory from the cloned repository.
5. Copy the extension ID into `EXTENSION_ID` in `.env` if you want to use the explicit origin allowlist.
6. Restart the FastAPI server after changing environment configuration.

Use the extension's key-verification flow to provide a Gemini API key. A temporary Gemini model outage or quota restriction can cause verification to fail even when the key itself is valid.

## Configuration reference

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Server-side Gemini client configuration used by the application. |
| `GEMINI_LLM` | Gemini generation model name. |
| `GEMINI_EMBEDDING` | Gemini embedding model name. |
| `REDIS_HOST` / `REDIS_PORT` | Redis connection address. |
| `REDIS_USERNAME` / `REDIS_PASSWORD` | Redis credentials. |
| `REDIS_SSL` | Enables TLS for Redis when set to `true`. |
| `CHAT_ENCRYPTION_KEY` | Key required by the chat-history encryption configuration. |
| `EXTENSION_ID` | Optional explicit Chrome extension ID used by the CORS allowlist. |
| `HELIUM_CHUNK_MODE` | Chunking mode: `sections` by default, or `fixed`. |
| `HELIUM_INDEX_CACHE_SIZE` | Maximum in-process page-index cache entries; default `8`. |
| `HELIUM_INDEX_CACHE_TTL` | Idle expiry for cached page indexes in seconds; default `1800`. |

## Current limitations and future work

- Expand retrieval evaluation across more webpages, document structures, and multi-hop questions.
- Run matched, repeated latency benchmarks with the same questions and comparable success criteria.
- Add explicit cache invalidation and observability documentation as the cache lifecycle evolves.
- Review production deployment settings, secret management, request limits, and authentication beyond extension-origin CORS.
- Evaluate whether answer sufficiency checks and general-knowledge fallback should be configurable for stricter page-grounded use cases.

## License

MIT

---

**Repository:** https://github.com/anuushka39/Helium
