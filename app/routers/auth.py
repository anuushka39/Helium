from fastapi import APIRouter, HTTPException
from google import genai

from app.models.schemas import VerifyKeyRequest
from app.core.config import GEMINI_LLM

router = APIRouter()


@router.post("/verify-key")
def verify_key(data: VerifyKeyRequest):

    try:
        test_client = genai.Client(api_key=data.api_key)

        response = test_client.models.generate_content(
            model=GEMINI_LLM,
            contents="Reply with OK."
        )

        if not response.text:
            raise HTTPException(
                status_code=400,
                detail="API key verification failed."
            )

        return {"valid": True}

    except HTTPException:
        raise

    except Exception as e:
        print("Gemini verification error:", repr(e))
        raise HTTPException(
            status_code=500,
            detail=f"Gemini verification failed: {str(e)}"
        )