"""Shared helpers for the Helium evaluation scripts."""
#Baseline aur improved RAG ko common interface se run karna
import importlib.metadata as md
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

EVALS = Path(__file__).resolve().parent
ROOT = EVALS.parent
for p in (str(ROOT), str(EVALS)):
    if p not in sys.path:
        sys.path.insert(0, p)

from langchain_core.documents import Document  # noqa: E402
import instrument  # noqa: E402

# ---------------------------------------------------------------- golden set
def norm(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def load_golden(path):
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    base = Path(path).resolve().parent
    problems = []
    for n, item in enumerate(items, 1):
        page_file = base / item["page"]
        if not page_file.exists():
            problems.append(f"#{n}: page file not found: {page_file}")
            continue
        item["text"] = page_file.read_text(encoding="utf-8")
        item["url"] = f"https://eval.local/{Path(item['page']).stem}"
        ev = item["evidence"] if isinstance(item["evidence"], list) else [item["evidence"]]
        item["evidence_list"] = ev
        if not any(norm(e) in norm(item["text"]) for e in ev):
            problems.append(f"#{n}: evidence not found verbatim in {item['page']}: {ev[0][:60]!r}")
    if problems:
        sys.exit("Golden set problems:\n  " + "\n  ".join(problems))
    return items


def evidence_in(chunk_text, evidence_list):
    c = norm(chunk_text)
    return any(norm(e) in c for e in evidence_list)


def answer_correct(answer, answer_contains):
    """All terms must appear (case-insensitive). 'a|b' means a OR b."""
    a = norm(answer)
    return all(any(norm(alt) in a for alt in term.split("|")) for term in answer_contains)


# ------------------------------------------------------------ implementations
class Baseline:
    """Frozen copy of the ORIGINAL rag.py (evals/rag_baseline.py)."""
    name = "baseline"
    stage_names = ["split_pages", "build_retriever", "rewrite_question", "ask", "final_answer"]

    def __init__(self):
        import rag_baseline
        self.m = rag_baseline

    def reset(self):
        pass

    def retrieve(self, url, text, question, api_key, k):
        # Same work the original server did per question: split, embed, build, search.
        docs = [Document(page_content=text, metadata={"source": url})]
        retriever = self.m.build_retriever(self.m.split_pages(docs), api_key)
        return retriever.vectorstore.similarity_search(question, k=k)

    def answer(self, url, text, question, api_key, history):
        ans = self.m.answer_from_page(url=url, question=question, api_key=api_key,
                                      history=history, page_content=text)
        return {"answer": ans, "cache_hit": None, "grounded": None}


class Improved:
    """Current rag.py (cache + isolated collections + sources)."""
    name = "improved"
    stage_names = ["get_page_index", "rewrite_question", "ask", "final_answer"]

    def __init__(self):
        import rag
        self.m = rag

    def reset(self):
        self.m.index_cache.clear()

    def retrieve(self, url, text, question, api_key, k):
        index, _ = self.m.get_page_index(url, api_key, text)
        return index.retriever.vectorstore.similarity_search(question, k=k)

    def answer(self, url, text, question, api_key, history):
        return self.m.answer_with_sources(url=url, question=question, api_key=api_key,
                                          history=history, page_content=text)


def get_impls(which, fake):
    impls = [c() for c in (Baseline, Improved) if which in ("both", c.name)]
    if fake:
        install_fakes([i.m for i in impls])
        instrument.install([FakeChat], [FakeEmbeddings])
    else:
        from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
        from langchain_openai import ChatOpenAI
        from app.core.config import CloudflareEmbeddings
        instrument.install(
            [ChatGoogleGenerativeAI, ChatOpenAI],
            [GoogleGenerativeAIEmbeddings, CloudflareEmbeddings]
        )
    for i in impls:
        instrument.time_stages(i.m, i.stage_names)
    return impls


def get_api_key(fake):
    if fake:
        return "fake-key"
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    key = os.getenv("CLOUDFLARE_API_TOKEN")
    if not key:
        sys.exit("Set CLOUDFLARE_API_TOKEN (env var or .env) to run against the real Gemini API, "
                 "or pass --fake for a smoke test with no API.")
    return key


# ------------------------------------------------------- offline fakes (smoke tests)
from langchain_core.embeddings import DeterministicFakeEmbedding  # noqa: E402
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402


class FakeEmbeddings(DeterministicFakeEmbedding):
    def __init__(self, model=None, google_api_key=None, **kwargs):
        super().__init__(size=64)


class FakeChat(BaseChatModel):
    @property
    def _llm_type(self):
        return "fake"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        text = str(messages[-1].content)
        if "Evaluate whether" in text:
            out = "SUFFICIENT"
        elif "Rewrite the user's last question" in text:
            out = "standalone question"
        else:
            out = "Fake answer. " + text[-80:]
        usage = {"input_tokens": len(text) // 4, "output_tokens": len(out) // 4,
                 "total_tokens": (len(text) + len(out)) // 4}
        msg = AIMessage(content=out, usage_metadata=usage)
        return ChatResult(generations=[ChatGeneration(message=msg)])


def install_fakes(modules):
    for m in modules:
        m.GoogleGenerativeAIEmbeddings = FakeEmbeddings
        m.build_llm = lambda api_key=None: FakeChat()


# ------------------------------------------------------------------- reporting
def environment_info(impls):
    info = {"date": time.strftime("%Y-%m-%d %H:%M:%S"), "python": sys.version.split()[0]}
    for pkg in ("langchain-core", "langchain-chroma", "chromadb", "langchain-google-genai"):
        try:
            info[pkg] = md.version(pkg)
        except md.PackageNotFoundError:
            pass
    for i in impls:
        info[f"{i.name}_model"] = getattr(i.m, "MODEL_NAME", None)
    return info


def percentile(values, pct):
    if not values:
        return None
    s = sorted(values)
    idx = min(len(s) - 1, max(0, round(pct / 100 * (len(s) - 1))))
    return s[idx]


def median(values):
    return statistics.median(values) if values else None


def mean(values):
    return sum(values) / len(values) if values else None


def fmt(x, digits=2):
    return "n/a" if x is None else (f"{x:.{digits}f}" if isinstance(x, float) else str(x))