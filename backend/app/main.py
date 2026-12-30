from app.ratelimit import limiter
from fastapi.responses import JSONResponse
import os
import time
from typing import Any, Dict, Optional

import httpx
from fastapi import FastAPI, Header, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.accounting import compute_request_cost, cost_ledger
from app.airlock import CPP_BIN, rehydrate_response, scan_and_sanitize
from app.audit_schema import enrich_audit_events
from app.cache import gateway_cache
from app.governance import MODEL_ALIASES, resolve_key_and_alias
from app.ratelimit import estimate_tokens, rate_limiter
from app.resilience import cloud_breaker
from app.router import decide_route
from app.telemetry import telemetry_store
from app.tracing import RequestTrace

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

app = FastAPI(title="BastionMux v20.0 Control Plane", version="20.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AskRequest(BaseModel):
    prompt: str
    alias: str = "BastionMux/auto"


async def _call_ollama(model: str, prompt: str, max_tokens: int) -> str:
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False, "keep_alive": "30m", "options": {"num_predict": max_tokens},
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(OLLAMA_URL, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return str(data.get("response", "")).strip()


async def _call_gemini(model: str, prompt: str, max_tokens: int) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": max_tokens},
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates", [])
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts).strip()


@app.get("/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "cpp_airlock_ready": CPP_BIN.exists(),
        "cloud_configured": bool(GEMINI_API_KEY),
        "circuit": cloud_breaker.status(),
        "simulate_cloud_failure": SIMULATE_CLOUD_FAILURE,
    }


@app.get("/status/circuit")
def status_circuit() -> Dict[str, Any]:
    return cloud_breaker.status()


@app.get("/status/aliases")
def status_aliases() -> Dict[str, Any]:
    return {"aliases": MODEL_ALIASES}


@app.get("/analytics")
def get_analytics() -> Dict[str, Any]:
    data = telemetry_store.get_analytics()
    data["cache_live"] = gateway_cache.stats()
    data["circuit"] = cloud_breaker.status()
    return data


@app.get("/history")
def get_history(
    limit: int = Query(default=50, ge=1, le=500),
    route: Optional[str] = Query(default=None),
    cache_tier: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    rows = telemetry_store.get_history(limit=limit, route=route, cache_tier=cache_tier)
    return {"count": len(rows), "items": rows}


@app.get("/audit/redactions")
def get_redactions(limit: int = Query(default=50, ge=1, le=500)) -> Dict[str, Any]:
    rows = telemetry_store.get_redactions(limit=limit)
    return {"count": len(rows), "items": rows}


@app.post("/ask")
async def ask(
    req: AskRequest,
    response: Response,
    x_BastionMux_key: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    trace = RequestTrace()
    response.headers["X-Trace-ID"] = trace.trace_id

    # 1. Governance: Virtual Key + Alias check
    policy, resolved_alias, auth_err = resolve_key_and_alias(x_BastionMux_key, req.alias)
    if auth_err or policy is None or resolved_alias is None:
        raise HTTPException(status_code=403, detail=auth_err or "Forbidden")

    # 2. Dual RPM + TPM Rate Limiter
    est_tokens = estimate_tokens(req.prompt) + min(256, policy.max_output_tokens)
    rl = rate_limiter.check_and_consume(
        tenant_id=policy.tenant_id,
        estimated_tokens=est_tokens,
        rpm_limit=policy.rpm_limit,
        tpm_limit=policy.tpm_limit,
    )
    if not rl.allowed:
        raise HTTPException(
            status_code=429,
            detail={"reason": rl.reason, "retry_after_s": rl.retry_after_s},
            headers={"Retry-After": str(rl.retry_after_s)},
        )

    # 3. Request-side C++ Airlock
    air_in = scan_and_sanitize(req.prompt, direction="request")
    trace.record_stage("airlock_in_ms", air_in.airlock_ms)

    in_events = enrich_audit_events(air_in.audit_events, trace.trace_id, policy.tenant_id)
    telemetry_store.record_audit_events(in_events)

    if air_in.should_refuse:
        cost = compute_request_cost(req.prompt, "", route="local", cache_hit=False)
        cost_ledger.record(cost, avoided_inference=True)
        span = {
            "trace_id": trace.trace_id,
            "tenant_id": policy.tenant_id,
            "alias": resolved_alias,
            "route": "local",
            "model": "blocked-by-airlock",
            "route_reason": f"Airlock refused request: {', '.join(air_in.flags)}",
            "cache_tier": "MISS",
            "cache_similarity": 0.0,
            "complexity_score": 0,
            "injection_score": air_in.injection_score,
            "is_sensitive": air_in.is_sensitive,
            "airlock_refused": True,
            "prompt_preview": air_in.sanitized_text,
            "prompt_tokens": cost.prompt_tokens,
            "completion_tokens": 0,
            "total_tokens": cost.total_tokens,
            "hypothetical_cloud_usd": cost.hypothetical_cloud_usd,
            "actual_usd": 0.0,
            "saved_usd": cost.saved_usd,
            **trace.to_dict(),
            "fallback_used": False,
        }
        telemetry_store.record_span(span)
        raise HTTPException(
            status_code=422,
            detail={
                "trace_id": trace.trace_id,
                "reason": "AIRLOCK_REFUSED",
                "flags": air_in.flags,
                "sanitized_preview": air_in.sanitized_text,
            },
        )

    # 4. Two-Tier Tenant-Scoped Cache (skip caching for sensitive prompts)
    cache_tier = "MISS"
    cache_sim = 0.0
    if not air_in.is_sensitive:
        c_res = gateway_cache.get(policy.tenant_id, resolved_alias, air_in.sanitized_text)
        trace.record_stage("cache_ms", c_res.cache_ms)
        cache_tier = c_res.tier
        cache_sim = c_res.similarity
        if c_res.hit and c_res.value is not None:
            cached_text = c_res.value["response"]
            cost = compute_request_cost(req.prompt, cached_text, route="cache", cache_hit=True)
            cost_ledger.record(cost, avoided_inference=True)
            trace_dict = trace.to_dict()
            telemetry_store.record_span({
                "trace_id": trace.trace_id,
                "tenant_id": policy.tenant_id,
                "alias": resolved_alias,
                "route": "cache",
                "model": f"cache-{cache_tier.lower()}",
                "route_reason": f"Served from tenant-scoped {cache_tier} cache (sim={cache_sim})",
                "cache_tier": cache_tier,
                "cache_similarity": cache_sim,
                "complexity_score": 0,
                "injection_score": air_in.injection_score,
                "is_sensitive": False,
                "airlock_refused": False,
                "prompt_preview": air_in.sanitized_text,
                "prompt_tokens": cost.prompt_tokens,
                "completion_tokens": cost.completion_tokens,
                "total_tokens": cost.total_tokens,
                "hypothetical_cloud_usd": cost.hypothetical_cloud_usd,
                "actual_usd": 0.0,
                "saved_usd": cost.saved_usd,
                **trace_dict,
                "fallback_used": False,
            })
            return {
                "trace_id": trace.trace_id,
                "response": cached_text,
                "route": "cache",
                "model": f"cache-{cache_tier.lower()}",
                "route_reason": f"Served from tenant-scoped {cache_tier} cache (sim={cache_sim})",
                "cache_tier": cache_tier,
                "cache_similarity": cache_sim, "complexity_score": 0, "latency_ms": trace_dict["total_ms"], "answer": cached_text, "flags": air_in.flags,
                "injection_score": air_in.injection_score,
                "timings": trace_dict,
                "cost": cost.__dict__,
            }

    # 5. Routing Decision
    decision = decide_route(
        prompt=air_in.sanitized_text,
        policy=policy,
        alias=resolved_alias,
        is_sensitive=air_in.is_sensitive,
        injection_score=air_in.injection_score,
        cloud_api_configured=bool(GEMINI_API_KEY),
    )

    # 6. Inference with Cloud -> Local Failover & Circuit Breaker
    t_inf = time.perf_counter()
    fallback_used = False
    used_route = decision.route
    used_model = decision.model
    used_reason = decision.route_reason
    raw_answer = ""

    if decision.route == "cloud":
        try:
            if SIMULATE_CLOUD_FAILURE:
                raise RuntimeError("Simulated cloud outage enabled via ControlBar")
            raw_answer = await _call_gemini(decision.model, air_in.sanitized_text, policy.max_output_tokens)
            cloud_breaker.record_success()
        except Exception as exc:
            cloud_breaker.record_failure()
            fallback_used = True
            used_route = "local"
            used_model = decision.fallback_model
            used_reason = f"Fallback to local after cloud error ({type(exc).__name__})"
            raw_answer = await _call_ollama(used_model, air_in.sanitized_text, policy.max_output_tokens)
    else:
        raw_answer = await _call_ollama(used_model, air_in.sanitized_text, policy.max_output_tokens)

    trace.mark_since("inference_ms", t_inf)

    # 7. Response-side C++ Airlock + Vault Rehydration
    air_out = scan_and_sanitize(raw_answer, direction="response")
    trace.record_stage("airlock_out_ms", air_out.airlock_ms)
    out_events = enrich_audit_events(air_out.audit_events, trace.trace_id, policy.tenant_id)
    telemetry_store.record_audit_events(out_events)

    final_answer = rehydrate_response(air_out.sanitized_text, air_in.vault)

    # Cache clean responses for future L1/L2 hits
    if not air_in.is_sensitive and not air_out.should_refuse and final_answer:
        gateway_cache.set(policy.tenant_id, resolved_alias, air_in.sanitized_text, {"response": final_answer})

    # 8. Cost Accounting & DuckDB Span Record
    cost = compute_request_cost(req.prompt, final_answer, route=used_route, cache_hit=False)
    cost_ledger.record(cost, avoided_inference=(used_route == "local"))
    trace_dict = trace.to_dict()

    telemetry_store.record_span({
        "trace_id": trace.trace_id,
        "tenant_id": policy.tenant_id,
        "alias": resolved_alias,
        "route": used_route,
        "model": used_model,
        "route_reason": used_reason,
        "cache_tier": cache_tier,
        "cache_similarity": cache_sim,
        "complexity_score": decision.complexity_score,
        "injection_score": air_in.injection_score,
        "is_sensitive": air_in.is_sensitive,
        "airlock_refused": False,
        "prompt_preview": air_in.sanitized_text,
        "prompt_tokens": cost.prompt_tokens,
        "completion_tokens": cost.completion_tokens,
        "total_tokens": cost.total_tokens,
        "hypothetical_cloud_usd": cost.hypothetical_cloud_usd,
        "actual_usd": cost.actual_usd,
        "saved_usd": cost.saved_usd,
        **trace_dict,
        "fallback_used": fallback_used,
    })

    return {
        "trace_id": trace.trace_id,
        "response": final_answer,
        "route": used_route,
        "model": used_model,
        "route_reason": used_reason,
        "cache_tier": cache_tier,
        "cache_similarity": cache_sim,
        "flags": sorted(set(air_in.flags + air_out.flags)),
        "injection_score": air_in.injection_score,
        "fallback_used": fallback_used, "complexity_score": decision.complexity_score, "latency_ms": trace_dict["total_ms"], "answer": final_answer, "timings": trace_dict,
        "cost": cost.__dict__,
    }

from app.streaming import router as streaming_router
app.include_router(streaming_router)


@app.get("/telemetry")
def get_telemetry() -> Dict[str, Any]:
    data = telemetry_store.get_analytics()
    return {
        "total_requests": data["total_requests"],
        "cache_hits": data["cache"]["l1_hits"] + data["cache"]["l2_hits"],
        "local_calls": data["routes"]["local"],
        "cloud_calls": data["routes"]["cloud"],
        "airlock_blocks": data["security"]["refused_requests"],
        "avg_latency_ms": data["latency_ms"]["avg"],
        "p50_ms": data["latency_ms"]["p50"],
        "p95_ms": data["latency_ms"]["p95"],
        "saved_usd": data["cost"]["saved_usd"],
    }



SIMULATE_CLOUD_FAILURE: bool = False

@app.post("/admin/simulate-cloud-failure")
def set_simulate_cloud_failure(enabled: bool):
    global SIMULATE_CLOUD_FAILURE
    SIMULATE_CLOUD_FAILURE = enabled
    return {"simulate_cloud_failure": SIMULATE_CLOUD_FAILURE}


@app.middleware("http")
async def tenant_rate_limit_middleware(request, call_next):
    if request.url.path in ("/ask", "/ask/stream") and request.method == "POST":
        tenant_id = request.headers.get("X-API-Key") or request.headers.get("x-virtual-key") or (request.client.host if request.client else "anon")
        allowed, retry_after, remaining = limiter.allow(tenant_id)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "error": "rate_limit_exceeded",
                    "detail": f"Rate limit exceeded for tenant. Retry after {retry_after:.1f}s.",
                    "retry_after_sec": round(retry_after, 2),
                },
                headers={
                    "Retry-After": str(max(1, int(round(retry_after)))),
                    "X-RateLimit-Remaining": "0",
                },
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
    return await call_next(request)

