import os
import requests
from dotenv import load_dotenv

load_dotenv()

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
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_LLM = os.getenv("GEMINI_LLM")
GEMINI_EMBEDDING = os.getenv("GEMINI_EMBEDDING")

#cloudflare
API_BASE_URL = (
    "https://api.cloudflare.com/client/v4/accounts/"
    f"{os.getenv('CLOUDFLARE_ACCOUNT_ID')}/ai/run/"
)

HEADERS = {
    "Authorization": f"Bearer {os.getenv('CLOUDFLARE_API_TOKEN')}",
    "Content-Type": "application/json"
}

LLM_MODEL = "@cf/zai-org/glm-4.7-flash"
EMBED_MODEL = "@cf/baai/bge-m3"


def run(model, inputs, api_key=None):
    key = api_key or os.getenv("CLOUDFLARE_API_TOKEN")
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json"
    }

    response = requests.post(
        f"{API_BASE_URL}{model}",
        headers=HEADERS,
        json=inputs,
        timeout=120
    )
    response.raise_for_status()
    return response.json()


def generate_answer(messages, api_key=None):
    return run(LLM_MODEL, {"messages": messages}, api_key)


def generate_embeddings(texts, api_key=None):
    return run(EMBED_MODEL, {"text": texts}, api_key)

from langchain_core.embeddings import Embeddings

class CloudflareEmbeddings(Embeddings):
    def __init__(self, api_key=None):
        self.api_key = api_key

    def embed_documents(self, texts):
        result = generate_embeddings(texts, self.api_key)
        if not result.get("success"):
            raise RuntimeError(result)
        return result["result"]["data"]

    def embed_query(self, text):
        result = generate_embeddings([text], self.api_key)
        if not result.get("success"):
            raise RuntimeError(result)
        return result["result"]["data"][0]