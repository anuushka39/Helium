import os

from dotenv import load_dotenv 
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import chat, auth

app = FastAPI(title="Helium API")

# FIX: was allow_origins=["*"], which let ANY website read /history (decrypted chats)
# from https://helium-6cnm.onrender.com in the user's browser.
# Set EXTENSION_ID in .env (chrome://extensions -> Helium -> ID) to allow only your
# extension. If it is unset, any chrome-extension:// origin is allowed (dev fallback);
# normal websites are never allowed.
EXTENSION_ID = os.getenv("EXTENSION_ID")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[f"chrome-extension://{EXTENSION_ID}"] if EXTENSION_ID else [],
    allow_origin_regex=None if EXTENSION_ID else r"^chrome-extension://[a-z]{32}$",
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)
# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=["*"],
#     allow_methods=["*"],
#     allow_headers=["*"],
# )

@app.get("/")
def home():
    return {"message": "Helium API is running!"}


app.include_router(chat.router)
app.include_router(auth.router)