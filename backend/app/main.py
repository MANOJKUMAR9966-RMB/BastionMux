import time
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.airlock import airlock
from app.cache import cache
from app.router import decide_route, execute_route, score_complexity
from app.telemetry import telemetry

app = FastAPI(title="Aegis Engine", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class AskRequest(BaseModel):
    prompt: str

@app.get("/health")
def health():
    return {"status": "online", "engine": "Aegis Engine v1.0"}

@app.get("/telemetry")
def get_telemetry():
    return {
        "telemetry": telemetry.summary(),
        "cache": cache.stats()
    }

@app.post("/ask")
async def ask(req: AskRequest):
    t0 = time.perf_counter()
    prompt = req.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")

    inspection = airlock.inspect(prompt)
    is_sensitive = inspection["is_sensitive"]
    flags = inspection["flags"]

    complexity = score_complexity(prompt)

    cached = cache.get(prompt)
    if cached:
        latency_ms = (time.perf_counter() - t0) * 1000
        telemetry.log_async(
            route=cached["route"],
            model=cached["model"],
            cache_hit=True,
            is_sensitive=is_sensitive,
            flags=flags,
            latency_ms=latency_ms,
            complexity_score=complexity
        )
        return {
            "answer": cached["answer"],
            "route": cached["route"],
            "model": cached["model"],
            "cache_hit": True,
            "is_sensitive": is_sensitive,
            "flags": flags,
            "complexity_score": complexity,
            "latency_ms": round(latency_ms, 3)
        }

    route, model = decide_route(is_sensitive, complexity)
    try:
        result = await execute_route(prompt, route, model)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Inference failed: {repr(e)}")

    cache.set(prompt, {
        "answer": result["answer"],
        "route": result["route"],
        "model": result["model"]
    })

    latency_ms = (time.perf_counter() - t0) * 1000

    telemetry.log_async(
        route=result["route"],
        model=result["model"],
        cache_hit=False,
        is_sensitive=is_sensitive,
        flags=flags,
        latency_ms=latency_ms,
        complexity_score=complexity
    )

    return {
        "answer": result["answer"],
        "route": result["route"],
        "model": result["model"],
        "cache_hit": False,
        "is_sensitive": is_sensitive,
        "flags": flags,
        "complexity_score": complexity,
        "latency_ms": round(latency_ms, 3)
    }
