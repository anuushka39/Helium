"""Runtime instrumentation for Helium's RAG code. Nothing here changes behaviour.

It wraps (monkeypatches) the places where cost is incurred so the SAME counters work for
both rag_baseline.py and rag.py without putting timing code inside either of them:
  - chat model .invoke()          -> LLM calls, latency, input/output tokens (from usage_metadata)
  - embeddings .embed_documents() -> embedding calls, texts, characters, latency
  - embeddings .embed_query()     -> query-embedding calls
  - chosen module functions       -> per-stage wall time (split_pages, ask, ...)
"""
#LLM calls, embedding calls, tokens aur latency measure karna
import time
from collections import defaultdict


class Recorder:
    def __init__(self):
        self.reset()

    def reset(self):
        self.llm_calls = 0
        self.llm_seconds = 0.0
        self.input_tokens = 0
        self.output_tokens = 0
        self.embed_doc_calls = 0
        self.embed_doc_texts = 0
        self.embed_doc_chars = 0
        self.embed_query_calls = 0
        self.embed_seconds = 0.0
        self.stages = defaultdict(float)

    def snapshot(self):
        return {
            "llm_calls": self.llm_calls,
            "llm_seconds": round(self.llm_seconds, 4),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "embed_doc_calls": self.embed_doc_calls,
            "embed_doc_texts": self.embed_doc_texts,
            "embed_doc_chars": self.embed_doc_chars,
            "embed_query_calls": self.embed_query_calls,
            "embed_seconds": round(self.embed_seconds, 4),
            "stages": {k: round(v, 4) for k, v in self.stages.items()},
        }


REC = Recorder()
_patched = set()


def _patch(owner, name, wrapper_factory):
    if (id(owner), name) in _patched:
        return
    setattr(owner, name, wrapper_factory(getattr(owner, name)))
    _patched.add((id(owner), name))


def _llm_wrapper(original):
    def invoke(self, *args, **kwargs):
        start = time.perf_counter()
        REC.llm_calls += 1  # failed calls count too: they still hit the API
        try:
            result = original(self, *args, **kwargs)
        finally:
            REC.llm_seconds += time.perf_counter() - start
        usage = getattr(result, "usage_metadata", None) or {}
        REC.input_tokens += usage.get("input_tokens", 0)
        REC.output_tokens += usage.get("output_tokens", 0)
        return result
    return invoke


def _embed_docs_wrapper(original):
    def embed_documents(self, texts, *args, **kwargs):
        start = time.perf_counter()
        try:
            return original(self, texts, *args, **kwargs)
        finally:
            REC.embed_seconds += time.perf_counter() - start
            REC.embed_doc_calls += 1
            REC.embed_doc_texts += len(texts)
            REC.embed_doc_chars += sum(len(t) for t in texts)
    return embed_documents


def _embed_query_wrapper(original):
    def embed_query(self, text, *args, **kwargs):
        start = time.perf_counter()
        try:
            return original(self, text, *args, **kwargs)
        finally:
            REC.embed_seconds += time.perf_counter() - start
            REC.embed_query_calls += 1
    return embed_query


def install(chat_classes, embedding_classes):
    for cls in chat_classes:
        _patch(cls, "invoke", _llm_wrapper)
    for cls in embedding_classes:
        _patch(cls, "embed_documents", _embed_docs_wrapper)
        _patch(cls, "embed_query", _embed_query_wrapper)


def time_stages(module, names):
    """Accumulate wall time of module-level functions into REC.stages[name]."""
    for name in names:
        if not hasattr(module, name):
            continue

        def factory(original, name=name):
            def timed(*args, **kwargs):
                start = time.perf_counter()
                try:
                    return original(*args, **kwargs)
                finally:
                    REC.stages[name] += time.perf_counter() - start
            return timed

        _patch(module, name, factory)