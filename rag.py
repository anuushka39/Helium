import re
import hashlib
import os
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
os.environ.setdefault("USER_AGENT", "Helium/1.0")  # must be set before WebBaseLoader is used
from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_community.document_loaders import WebBaseLoader
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
# from app.core.config import CloudflareEmbeddings
from langchain_openai import ChatOpenAI
# from app.core.config import ( API_BASE_URL, HEADERS, cloudflare_LLM_MODEL, cloudflare_EMBED_MODEL, run)
load_dotenv(override=False) 

# 1 load ---------------------------------------------------------------- 
def keep_article_only(text):
    lines = text.split("\n")
    starts = [i for i, line in enumerate(lines) if line.startswith("Last Updated")]
    ends = [i for i, line in enumerate(lines) if line.strip() == "Comment"]
    if not starts or not ends or ends[-1] <= starts[0]:
        print("  Warning: could not find the article boundaries, keeping the full page.")
        return text
    start = max(starts[0] - 1, 0)  # the line above 'Last Updated' is the page title
    return "\n".join(lines[start:ends[-1]])

def load_pages(urls):
    # separator="\n" keeps line breaks, so the splitter can cut at line boundaries
    # instead of in the middle of sentences.
    loader = WebBaseLoader(urls, bs_get_text_kwargs={"separator": "\n", "strip": True})
    docs = loader.load()
    for doc in docs:
        doc.page_content = keep_article_only(doc.page_content)
        # print(f"Loaded {doc.metadata.get('source')} -> {len(doc.page_content)} characters")
    return docs

# 2) SPLIT---------------------------------------------------------
# def split_pages(docs):
#     splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
#     chunks = splitter.split_documents(docs)
#     if not chunks:
#         raise ValueError("No content extracted from the webpages!")
#     print("Total chunks:", len(chunks))
#     return chunks
CHUNK_MODE = os.getenv("HELIUM_CHUNK_MODE", "sections")  # "sections" or "fixed" (old behaviour, for A/B runs)
MAX_SECTION_CHARS = 1500
NUM_HEADING = re.compile(r"^\s*(\d{1,3})\.(?:\s+\S.*)?\s*$")  # "9." or "9. How can you ..."; not "9.5 GB"

def split_numbered_sections(text):
    """Split at numbered headings, but only when the numbers run 1, 2, 3, ... in order."""
    sections, current, last_num = [], [], 0
    for line in text.split("\n"):
        m = NUM_HEADING.match(line)
        if m and int(m.group(1)) == last_num + 1:
            if current:
                sections.append("\n".join(current))
            current, last_num = [line], last_num + 1
        else:
            current.append(line)
    if current:
        sections.append("\n".join(current))
    return sections if last_num >= 2 else [text]

def split_pages(docs):
    fixed = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
    long_section = RecursiveCharacterTextSplitter(chunk_size=MAX_SECTION_CHARS, chunk_overlap=150)
    chunks = []
    for doc in docs:
        sections = split_numbered_sections(doc.page_content) if CHUNK_MODE == "sections" else [doc.page_content]
        if len(sections) < 3:
            why = "HELIUM_CHUNK_MODE=fixed" if CHUNK_MODE != "sections" else "no numbered sections found"
            # print(f"Chunking: fixed-size splitter ({why})")
            chunks.extend(fixed.split_documents([doc]))
            continue
        # print(f"Chunking: {len(sections)} sections split at numbered headings")
        for section in sections:
            heading = section.split("\n", 1)[0]
            pieces = [section] if len(section) <= MAX_SECTION_CHARS else long_section.split_text(section)
            for j, piece in enumerate(pieces):
                if piece.strip():
                    text = piece if j == 0 else f"{heading}\n{piece}"  # continuation pieces keep their heading
                    chunks.append(Document(page_content=text, metadata=dict(doc.metadata)))
    if not chunks:
        raise ValueError("No content extracted from the webpages!")
    # print("Total chunks:", len(chunks))
    return chunks

# 3) EMBED + 4) STORE----------------------------------------
def build_retriever(chunks, api_key=None, collection_name=None):
    # No task_type here on purpose: the library then uses RETRIEVAL_DOCUMENT for
    # chunks and RETRIEVAL_QUERY for questions. Setting task_type forces ONE
    # type for both, which hurts matching.
    embeddings = GoogleGenerativeAIEmbeddings(model=os.getenv("GEMINI_EMBEDDING"), google_api_key=api_key)
    # embeddings = CloudflareEmbeddings(api_key=api_key)
    # FIX: Chroma's in-memory client is shared by the whole process, and the default
    # collection name ("langchain") is shared too. Without a unique name, every request
    # added its chunks to ONE global collection: duplicates piled up and other pages'
    # chunks could be retrieved. A unique collection per index keeps pages isolated.
    collection_name = collection_name or f"helium_{uuid.uuid4().hex[:16]}"
    vectorstore = Chroma.from_documents(chunks, embeddings, collection_name=collection_name)
    # Plain similarity search: return the 4 chunks closest to the question.
    return vectorstore.as_retriever(search_kwargs={"k": 4})

# 5) AUGMENT + GENERATE -------------------------------------
PROMPT = ChatPromptTemplate.from_template(
    """You are Helium, an AI web assistant.
Answer the question using only the context below.
Start directly with the answer. Do not greet the user or introduce yourself.
Give a clear, complete answer in a few short paragraphs or bullet points.
If the context only covers part of the question, answer that part and say what is missing.
Say "I don't know" only if the context has nothing relevant.

Context:
{context}

Conversation so far (only to understand follow-up questions; the facts must come from the context):
{history}

Question:
{question}"""
)

# MODEL_NAME = "gemini-3.5-flash-lite"  # if it stays busy, try "gemini-3.6-flash"
MODEL_NAME = os.getenv("GEMINI_LLM")
def build_llm(api_key=None):
    return ChatGoogleGenerativeAI(
        model=MODEL_NAME,
        google_api_key=api_key,
        max_output_tokens=8192,
        timeout=60,      # give up after 60s instead of hanging forever
        max_retries=1,   # our own retry loop in ask() handles the rest
    )

# def build_llm(api_key=None):
#     return ChatOpenAI(
#         model=cloudflare_LLM_MODEL,
#         base_url=API_BASE_URL.replace("/ai/run/", "/ai/v1/"),
#         api_key=api_key,
#         max_tokens=8192,
#         timeout=60,
#         max_retries=1,
#     )

MAX_ATTEMPTS = 3
TRANSIENT_MARKERS = ("UNAVAILABLE", "503", "OVERLOADED", "DEADLINE", "TIMEOUT", "TIMED OUT", "INTERNAL")

def is_transient(error):
    """True only for errors worth retrying. 401/403/429 are NOT: retrying cannot fix them."""
    text = f"{type(error).__name__} {error}".upper()
    return any(marker in text for marker in TRANSIENT_MARKERS)

def ask(question, retriever, llm, history="(none)", search_query=None):
    # Retrieval uses the standalone version of the question (if there is one);
    # the prompt below still gets the original question and the chat history.
    docs = retriever.invoke(search_query or question)
    # print("\n--- RETRIEVED CONTEXT ---")
    for i, doc in enumerate(docs, 1):
        preview = doc.page_content[:200].replace("\n", " ")
        # print(f"Chunk {i} [{doc.metadata.get('source')}]: {preview}...")
    context = "\n\n---\n\n".join(
        f"[Source: {doc.metadata.get('source')}]\n{doc.page_content}" for doc in docs
    )

    # print("\n--- CALLING MODEL ---")
    response = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = (PROMPT | llm).invoke({"context": context, "question": question, "history": history})
            break
        except Exception as e:
            # FIX: only transient errors (Gemini busy / timeout) are retried. Everything
            # else (invalid key, quota, permission) is raised immediately so the API layer
            # can map it with handle_rag_error(), and no failure text is saved as an "answer".
            if attempt == MAX_ATTEMPTS or not is_transient(e):
                raise
            print(f"Attempt {attempt} failed (transient): {type(e).__name__}: {str(e)[:150]}")
            time.sleep(5 * attempt)

    # Debug info: remove once answers look right.
    # print("finish_reason:", response.response_metadata.get("finish_reason"))
    # print("usage:", response.usage_metadata)

    if response.response_metadata.get("finish_reason") == "MAX_TOKENS":
        print("Warning: the answer was cut off. Raise max_output_tokens.")
    if not response.text.strip():
        print("Empty text. Raw content was:", repr(response.content)[:500])

    # print("\n--- ANSWER ---")
    return response.text, docs  # docs are returned so the API can show them as sources

def extract_answer(response):
    content = response.content
    if isinstance(content, list):
        return "\n".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict)
        )
    return content

def rewrite_question(question, history, llm):
    """Turn a follow-up like "why?" into a standalone question, so retrieval finds the right chunks."""
    if history == "(none)":  # first question in this chat: nothing to rewrite
        return question
    prompt = f"""Rewrite the user's last question as ONE standalone question that makes sense
without the conversation. Replace words like "it", "that", "the second one" with what they refer to.
If it is already standalone, return it unchanged. Return only the question, nothing else.

Conversation so far:
{history}

Last question: {question}"""
    try:
        rewritten = extract_answer(llm.invoke(prompt)).strip()
    except Exception as e:  # if the rewrite fails, just search with the original question
        print("Rewrite failed, using original question:", e)
        return question
    # print("Search query:", rewritten or question)
    return rewritten or question

def final_answer(question, context, rag_answer, llm, history="(none)"):
    # NEW: Skip evaluation if RAG couldn't find an answer.
    if not rag_answer or "i don't know" in rag_answer.lower():

        general_prompt = f"""
        Answer the following question accurately and comprehensively
        using your own knowledge.
        Conversation so far (use it to understand follow-up questions):
        {history}
        User Question: {question}
        The webpage context was insufficient, so you may use your
        general knowledge. Do not invent facts.
        """
        response = llm.invoke(general_prompt)
        return extract_answer(response), True
    evaluation_prompt = f"""You are checking an answer that was written from webpage excerpts.
Conversation so far: {history}
User question: {question}
Webpage excerpts (the ONLY context the answer was allowed to use): {context}
Answer to check: {rag_answer}
Reply SUFFICIENT only if BOTH are true:
1. The answer gives the information the question asks for.
2. Every key fact in the answer can be found in the excerpts above.
Reply INSUFFICIENT if the answer says the information is missing, says "I don't know",
contains facts that are not in the excerpts, or does not answer the question.
Reply with exactly one word: SUFFICIENT or INSUFFICIENT."""
    verdict = extract_answer(llm.invoke(evaluation_prompt)).strip().upper()
    if verdict.startswith("SUFFICIENT"):  # "INSUFFICIENT" does not start with it
        return rag_answer, False
        
    general_prompt = f"""
    Answer the following question accurately and comprehensively
    using your own knowledge.
    Conversation so far (use it to understand follow-up questions):
    {history}
    User Question: {question}
    The webpage context was insufficient, so you may use your
    general knowledge. Do not invent facts.
    """
    response = llm.invoke(general_prompt)
    return extract_answer(response), True  # True = answered from general knowledge, not the page

# 6) PER-PAGE INDEX CACHE ------------------------------------
# Splitting + embedding + building Chroma used to run on EVERY question. The index only
# depends on the page text, so we keep it and reuse it for follow-up questions.
INDEX_CACHE_SIZE = int(os.getenv("HELIUM_INDEX_CACHE_SIZE", "8"))
INDEX_CACHE_TTL_SECONDS = int(os.getenv("HELIUM_INDEX_CACHE_TTL", "1800"))  # idle time

@dataclass
class PageIndex:
    retriever: object
    chunks: list
    collection_name: str
    last_used: float = field(default_factory=time.time)

    def close(self):
        """Free this page's Chroma collection (the client is process-wide)."""
        try:
            self.retriever.vectorstore.delete_collection()
        except Exception:
            pass

class IndexCache:
    """Small thread-safe LRU + idle-TTL cache (FastAPI runs sync endpoints in a thread pool)."""

    def __init__(self, max_size, ttl_seconds):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self.hits = 0
        self.misses = 0
        self._entries = OrderedDict()
        self._build_locks = {}
        self._lock = threading.Lock()

    def _evict_expired(self):  # caller holds self._lock
        now = time.time()
        for key in [k for k, e in self._entries.items() if now - e.last_used > self.ttl_seconds]:
            self._entries.pop(key).close()

    def _touch(self, key):  # caller holds self._lock
        entry = self._entries[key]
        entry.last_used = time.time()
        self._entries.move_to_end(key)
        self.hits += 1
        return entry

    def get_or_build(self, key, builder):
        """Return (entry, cache_hit). Concurrent requests for one key build it only once."""
        with self._lock:
            self._evict_expired()
            if key in self._entries:
                return self._touch(key), True
            build_lock = self._build_locks.setdefault(key, threading.Lock())
        try:
            with build_lock:
                with self._lock:
                    if key in self._entries:  # another request finished building it meanwhile
                        return self._touch(key), True
                entry = builder()
                with self._lock:
                    self.misses += 1
                    self._entries[key] = entry
                    self._entries.move_to_end(key)
                    while len(self._entries) > self.max_size:
                        self._entries.popitem(last=False)[1].close()
                return entry, False
        finally:
            with self._lock:
                self._build_locks.pop(key, None)

    def clear(self):
        with self._lock:
            for entry in self._entries.values():
                entry.close()
            self._entries.clear()
            self.hits = self.misses = 0

    def stats(self):
        with self._lock:
            total = self.hits + self.misses
            return {"hits": self.hits, "misses": self.misses, "size": len(self._entries),
                    "hit_rate": (self.hits / total) if total else None}

index_cache = IndexCache(INDEX_CACHE_SIZE, INDEX_CACHE_TTL_SECONDS)

def get_page_index(url, api_key, page_content=""):
    """Return (PageIndex, cache_hit). The key covers URL + exact page text + the user's key.

    - Text changes (SPA / dynamic page)  -> different hash -> fresh index.
    - The key hash is included because the cached retriever embeds queries with the key it
      was built with; sharing it across users would bill one user's quota for another.
    """
    if page_content.strip():
        docs = [Document(page_content=page_content, metadata={"source": url})]
    else:
        docs = load_pages([url])
    text = "\n".join(doc.page_content for doc in docs)
    content_hash = hashlib.sha256(f"{url}\0{text}".encode()).hexdigest()
    key_hash = hashlib.sha256((api_key or "").encode()).hexdigest()
    key = f"{content_hash[:16]}_{key_hash[:8]}"

    def build():
        chunks = split_pages(docs)
        return PageIndex(
            retriever=build_retriever(chunks, api_key, collection_name=f"helium_{key}"),
            chunks=chunks,
            collection_name=f"helium_{key}",
        )

    return index_cache.get_or_build(key, build)

# 7) ENTRY POINTS --------------------------------------------
def answer_with_sources(url, question, api_key, history="(none)", page_content=""):
    index, cache_hit = get_page_index(url, api_key, page_content)
    llm = build_llm(api_key)
    search_query = rewrite_question(question, history, llm)
    rag_answer, docs = ask(question, index.retriever, llm, history, search_query)
    # context = "\n\n".join(doc.page_content for doc in index.chunks)
    context = "\n\n".join(doc.page_content for doc in docs)   # was: index.chunks
    answer, used_general_knowledge = final_answer(question, context, rag_answer, llm, history)
    # If the page was not enough, the answer did not come from these chunks: show no sources.
    # grounded = answer is supported by the chunks listed in "sources".
    sources = [] if used_general_knowledge else [
        {"id": i, "text": doc.page_content} for i, doc in enumerate(docs, 1)
    ]
    return {
        "answer": answer,
        "sources": sources,
        "grounded": not used_general_knowledge,
        "cache_hit": cache_hit,
    }

def answer_from_page(url, question, api_key, history="(none)", page_content=""):
    """Backwards-compatible wrapper: returns only the answer text."""
    return answer_with_sources(url, question, api_key, history, page_content)["answer"]