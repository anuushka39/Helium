import os
# import requests
from dotenv import load_dotenv 

load_dotenv(override=False) 

# Redis configuration
REDIS_HOST = os.getenv("REDIS_HOST")
REDIS_PORT = int(os.getenv("REDIS_PORT"))
REDIS_USERNAME = os.getenv("REDIS_USERNAME")
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD")
REDIS_SSL = os.getenv("REDIS_SSL", "false").lower() == "true"

# Encryption
CHAT_ENCRYPTION_KEY = os.getenv("CHAT_ENCRYPTION_KEY")

if not CHAT_ENCRYPTION_KEY:
    raise ValueError("CHAT_ENCRYPTION_KEY is missing from .env")

# Chat configuration
MAX_HISTORY_MESSAGES = 10
CHAT_TTL_SECONDS = 30 * 24 * 3600

# Gemini
GEMINI_MODEL = os.getenv("GEMINI_LLM")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_LLM = os.getenv("GEMINI_LLM")
GEMINI_EMBEDDING = os.getenv("GEMINI_EMBEDDING")
# from google import genai
# client = genai.Client(api_key=GEMINI_API_KEY)
# evaluator_llm = llm_factory( GEMINI_LLM, provider="google", client=client)
# evaluator_embeddings = GoogleEmbeddings(client=client, model=GEMINI_EMBEDDING)

#cloudflare
# API_BASE_URL = ( "https://api.cloudflare.com/client/v4/accounts/" f"{os.getenv('CLOUDFLARE_ACCOUNT_ID')}/ai/run/")
# HEADERS = { "Authorization": f"Bearer {os.getenv('CLOUDFLARE_API_TOKEN')}", "Content-Type": "application/json"}
# cloudflare_LLM_MODEL = "@cf/zai-org/glm-4.7-flash"
# cloudflare_EMBED_MODEL = "@cf/baai/bge-m3"

# def run(model, inputs, api_key=None):
#     key = api_key or os.getenv("CLOUDFLARE_API_TOKEN")
#     headers = { "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
#     response = requests.post( f"{API_BASE_URL}{model}", headers=headers, json=inputs, timeout=120)
#     response.raise_for_status()
#     return response.json()

# def generate_answer(messages, api_key=None):
#     return run(cloudflare_LLM_MODEL, {"messages": messages}, api_key)

# def generate_embeddings(texts, api_key=None):
#     return run(cloudflare_EMBED_MODEL, {"text": texts}, api_key)

# from langchain_core.embeddings import Embeddings

# class CloudflareEmbeddings(Embeddings):
#     def __init__(self, api_key=None):
#         self.api_key = api_key

#     def embed_documents(self, texts):
#         result = generate_embeddings(texts, self.api_key)
#         if not result.get("success"):
#             raise RuntimeError(result)
#         return result["result"]["data"]

#     def embed_query(self, text):
#         result = generate_embeddings([text], self.api_key)
#         if not result.get("success"):
#             raise RuntimeError(result)
#         return result["result"]["data"][0]
#     #-----------


#ollama-- Offline RAGAS evaluation
# downlaod ollama, install it, then in terminal type ollama,- its things will be printed means workign fine
# 1 Download your evaluator model---ollama pull qwen2.5:3b
# 2 Test the model---ollama run qwen2.5:3b
# 3 Try asking:---Explain the difference between BFS and DFS.---To exit, type /bye.

# 4 Sentence Transformers — evaluator embeddings--pip install sentence-transformers

#                        Ollama	                Sentence Transformers
# Purpose	        Runs your evaluator LLM	    Generates text embeddings
# Used for	        Judging RAG answers    	    Measuring semantic similarity
# Model	            Qwen2.5-3B	                Multi-QA MiniLM
# Installation	    Windows application	        Python package

# from sentence_transformers import SentenceTransformer
# from langchain_ollama import ChatOllama
#----------uncomment if test evals
# from openai import OpenAI
# from ragas.llms import llm_factory
#------
# from ragas.embeddings import HuggingFaceEmbeddings

# Offline RAGAS evaluation
#--------------
# ST_LLM_PROVIDER = "ollama"
# ## ST_LLM_MODEL = "qwen2.5:3b"
# ST_LLM_MODEL = "qwen2.5-3b-8k"   # try a 7B variant built the same way if it fits your hardware
# OLLAMA_BASE_URL = "http://localhost:11434/v1"
#-----------------
# ST_LLM = ChatOllama( model=ST_LLM_MODEL, base_url=OLLAMA_BASE_URL, temperature=0)

# Modern RAGAS LLM interface
#----------
# ollama_client = OpenAI( api_key="ollama", base_url=OLLAMA_BASE_URL)
# ST_LLM = llm_factory( ST_LLM_MODEL, provider="openai", client=ollama_client, temperature=0)

# ST_EMBEDDING_PROVIDER = "sentence-transformers"
# ST_EMBEDDING_MODEL = ("sentence-transformers/multi-qa-MiniLM-L6-cos-v1")
#---------------
# ST_EMBEDDING = SentenceTransformer(ST_EMBEDDING_MODEL)

# LangchainEmbeddingsWrapper expects a LangChain-compatible embeddings object. A raw SentenceTransformer instance does not directly implement that interface.
# For this particular RAGAS script, use HuggingFaceEmbeddings, which uses Sentence Transformers underneath.
#---------
# from langchain_huggingface import HuggingFaceEmbeddings
# # #ST_EMBEDDING = HuggingFaceEmbeddings(model=ST_EMBEDDING_MODEL, device="cpu")
# ST_EMBEDDING = HuggingFaceEmbeddings(
#     model_name=ST_EMBEDDING_MODEL,
#     model_kwargs={"device": "cpu"}
# )
