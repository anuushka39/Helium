"""Offline before/after checks for two fix-first items. Needs NO API key and no network.

  python evals/verify_fixes.py

 1. Retrieval isolation: the original build_retriever() put every request's chunks into one shared
    Chroma collection (duplicates + other pages' chunks). Deterministic fake embeddings are used, so
    the result depends only on Chroma's behaviour, not on any model.
 2. Error handling in ask(): how many LLM attempts, how much backoff sleep, and whether a failure
    string is returned as if it were an answer.
"""
import contextlib
import io
import time

from common import Baseline, Document, Improved, install_fakes
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

quiet = lambda: contextlib.redirect_stdout(io.StringIO())  # noqa: E731


def page_text(name, n=40):
    return "\n".join(f"{name} paragraph {i}: unique fact {i * 37} about subject {name}-{i}, "
                     f"stated in a sentence long enough to matter." for i in range(n))


def check_isolation(impls):
    print("== 1. Retrieval isolation (top-4 chunks per query) ==")
    a_text, b_text = page_text("PAGE-A"), page_text("PAGE-B")
    # A fixed query = an exact passage of the page, so the right chunk is the nearest neighbour.
    steps = [("page A, 1st question", "https://t/a", a_text, a_text[1500:1900]),
             ("page A, 2nd question", "https://t/a", a_text, a_text[1500:1900]),
             ("page B, 1st question", "https://t/b", b_text, b_text[1500:1900])]
    print(f"{'implementation':<15}{'step':<24}{'distinct chunks':>16}{'chunks from other pages':>26}")
    for impl in impls:
        impl.reset()
        for label, url, text, query in steps:
            with quiet():
                docs = impl.retrieve(url, text, query, "key", 4)
            distinct = len({d.page_content for d in docs})
            foreign = sum(d.metadata.get("source") != url for d in docs)
            print(f"{impl.name:<15}{label:<24}{distinct:>10} / 4{foreign:>20} / 4")
    print()


class FakeRetriever:
    def invoke(self, query):
        return [Document(page_content="chunk", metadata={"source": "u"})]


def check_errors(impls):
    print("== 2. ask() error handling ==")
    scenarios = [("invalid key (permanent)", "API_KEY_INVALID: API key not valid", 99),
                 ("quota 429 (permanent)", "429 RESOURCE_EXHAUSTED: quota exceeded", 99),
                 ("503 UNAVAILABLE x2, then OK", "503 UNAVAILABLE: model overloaded", 2)]
    print(f"{'implementation':<15}{'scenario':<32}{'LLM attempts':>13}{'backoff sleep':>15}  outcome")
    real_sleep = time.sleep
    for impl in impls:
        for label, message, fail_times in scenarios:
            state = {"calls": 0, "slept": 0.0}

            def fn(_, state=state, message=message, fail_times=fail_times):
                state["calls"] += 1
                if state["calls"] <= fail_times:
                    raise Exception(message)
                return AIMessage(content="ok answer")

            time.sleep = lambda s, state=state: state.__setitem__("slept", state["slept"] + s)
            try:
                with quiet():
                    result = impl.m.ask("q?", FakeRetriever(), RunnableLambda(fn), "(none)", None)
                text = result[0] if isinstance(result, tuple) else result
                outcome = f"RETURNED text: {text[:38]!r}"
            except Exception as e:
                outcome = f"raised {type(e).__name__} (mapped by handle_rag_error)"
            finally:
                time.sleep = real_sleep
            print(f"{impl.name:<15}{label:<32}{state['calls']:>13}{state['slept']:>14.0f}s  {outcome}")
    print("\nA RETURNED failure string is what the old server saved to Redis as a real assistant message.\n")


if __name__ == "__main__":
    impls = [Baseline(), Improved()]
    install_fakes([i.m for i in impls])
    check_isolation(impls)
    check_errors(impls)