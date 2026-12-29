import os
import httpx
from typing import Dict, Tuple
from dotenv import load_dotenv

load_dotenv()

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
LOCAL_MODEL = os.getenv("LOCAL_MODEL", "qwen2.5:3b")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
CLOUD_MODEL = os.getenv("CLOUD_MODEL", "gemini-2.5-flash")

HIGH_COMPLEXITY_KEYWORDS = [
    "debug", "optimize", "architecture", "multi-threaded", "distributed",
    "system design", "prove", "derive", "analyze", "refactor", "algorithm",
    "benchmark", "compare", "trade-off", "explain in detail"
]

def score_complexity(prompt: str) -> int:
    score = 0
    words = prompt.split()

    # Length factor
    if len(words) > 25:
        score += 2
    if len(words) > 60:
        score += 2

    # Code / technical structure factor
    if "`" in prompt or "def " in prompt or "class " in prompt or "#include" in prompt:
        score += 2

    # Reasoning keyword factor
    lower = prompt.lower()
    hits = sum(1 for kw in HIGH_COMPLEXITY_KEYWORDS if kw in lower)
    score += min(hits, 4)

    return score

def decide_route(is_sensitive: bool, complexity_score: int, threshold: int = 3) -> Tuple[str, str]:
    if is_sensitive:
        return "local", LOCAL_MODEL
    if complexity_score >= threshold and GEMINI_API_KEY:
        return "cloud", CLOUD_MODEL
    return "local", LOCAL_MODEL

async def call_local_ollama(prompt: str, model: str = LOCAL_MODEL) -> str:
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(OLLAMA_URL, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return data.get("response", "").strip()

async def call_cloud_gemini(prompt: str, model: str = CLOUD_MODEL) -> str:
    from google import genai
    client = genai.Client(api_key=GEMINI_API_KEY)
    response = client.models.generate_content(
        model=model,
        contents=prompt
    )
    return (response.text or "").strip()

async def execute_route(prompt: str, route: str, model: str) -> Dict[str, str]:
    if route == "cloud":
        try:
            answer = await call_cloud_gemini(prompt, model)
            return {"answer": answer, "route": "cloud", "model": model}
        except Exception as e:
            # Safe fallback to local Ollama if cloud fails
            answer = await call_local_ollama(prompt, LOCAL_MODEL)
            return {
                "answer": answer,
                "route": "local",
                "model": LOCAL_MODEL,
                "note": f"Cloud fallback triggered: {str(e)}"
            }
    else:
        answer = await call_local_ollama(prompt, model)
        return {"answer": answer, "route": "local", "model": model}
