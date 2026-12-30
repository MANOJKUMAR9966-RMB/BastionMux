import json
import os
import time
from typing import AsyncIterator, Optional

import httpx
from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.accounting import compute_request_cost, cost_ledger
from app.airlock import rehydrate_response, scan_and_sanitize
from app.audit_schema import enrich_audit_events
from app.cache import gateway_cache
from app.governance import resolve_key_and_alias
from app.ratelimit import estimate_tokens, rate_limiter
from app.router import decide_route
from app.telemetry import telemetry_store
from app.tracing import RequestTrace

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")

router = APIRouter()


class StreamAskRequest(BaseModel):
    prompt: str
    alias: str = "BastionMux/auto"


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("/ask/stream")
async def ask_stream(
    req: StreamAskRequest,
    x_BastionMux_key: Optional[str] = Header(default=None),
):
    trace = RequestTrace()

    # 1. Governance & Rate Limit (checked BEFORE opening SSE 200 stream)
    policy, resolved_alias, auth_err = resolve_key_and_alias(x_BastionMux_key, req.alias)
    if auth_err or policy is None or resolved_alias is None:
        raise HTTPException(status_code=403, detail=auth_err or "Forbidden")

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

    # 2. Request-side C++ Airlock (refuse BEFORE opening SSE 200 stream)
    air_in = scan_and_sanitize(req.prompt, direction="request")
    trace.record_stage("airlock_in_ms", air_in.airlock_ms)
    telemetry_store.record_audit_events(
        enrich_audit_events(air_in.audit_events, trace.trace_id, policy.tenant_id)
    )
    if air_in.should_refuse:
        raise HTTPException(
            status_code=422,
            detail={
                "trace_id": trace.trace_id,
                "reason": "AIRLOCK_REFUSED",
                "flags": air_in.flags,
                "sanitized_preview": air_in.sanitized_text,
            },
        )

    async def event_generator() -> AsyncIterator[str]:
        yield _sse("meta", {
            "trace_id": trace.trace_id,
            "tenant_id": policy.tenant_id,
            "alias": resolved_alias,
            "flags": air_in.flags,
            "injection_score": air_in.injection_score,
        })

        # 3. Cache check (skip for sensitive prompts)
        if not air_in.is_sensitive:
            c_res = gateway_cache.get(policy.tenant_id, resolved_alias, air_in.sanitized_text)
            trace.record_stage("cache_ms", c_res.cache_ms)
            if c_res.hit and c_res.value is not None:
                cached_text = c_res.value["response"]
                trace.record_stage("ttft_ms", c_res.cache_ms)
                cost = compute_request_cost(req.prompt, cached_text, route="cache", cache_hit=True)
                cost_ledger.record(cost, avoided_inference=True)
                trace_dict = trace.to_dict()
                yield _sse("token", {"text": cached_text})
                yield _sse("done", {
                    "trace_id": trace.trace_id,
                    "route": "cache",
                    "model": f"cache-{c_res.tier.lower()}",
                    "cache_tier": c_res.tier,
                    "cache_similarity": c_res.similarity,
                    "timings": trace_dict,
                    "cost": cost.__dict__,
                })
                telemetry_store.record_span({
                    "trace_id": trace.trace_id,
                    "tenant_id": policy.tenant_id,
                    "alias": resolved_alias,
                    "route": "cache",
                    "model": f"cache-{c_res.tier.lower()}",
                    "route_reason": f"Streamed from {c_res.tier} cache",
                    "cache_tier": c_res.tier,
                    "cache_similarity": c_res.similarity,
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
                return

        # 4. Route & stream from local Ollama
        decision = decide_route(
            prompt=air_in.sanitized_text,
            policy=policy,
            alias=resolved_alias,
            is_sensitive=air_in.is_sensitive,
            injection_score=air_in.injection_score,
            cloud_api_configured=False,  # streaming uses local Ollama first
        )
        t_inf = time.perf_counter()
        first_token_seen = False
        collected = []

        payload = {
            "model": decision.model,
            "prompt": air_in.sanitized_text,
            "stream": True, "keep_alive": "30m", "options": {"num_predict": policy.max_output_tokens},
        }
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream("POST", OLLAMA_URL, json=payload) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        chunk = json.loads(line)
                        piece = chunk.get("response", "")
                        if piece:
                            if not first_token_seen:
                                trace.mark_since("ttft_ms", t_inf)
                                first_token_seen = True
                            collected.append(piece)
                            yield _sse("token", {"text": piece})
        except Exception as exc:
            yield _sse("error", {"message": f"Stream error: {type(exc).__name__}: {exc}"})
            return

        trace.mark_since("inference_ms", t_inf)
        raw_full = "".join(collected).strip()

        # 5. Response-side Airlock + Rehydration + Cache write
        air_out = scan_and_sanitize(raw_full, direction="response")
        trace.record_stage("airlock_out_ms", air_out.airlock_ms)
        telemetry_store.record_audit_events(
            enrich_audit_events(air_out.audit_events, trace.trace_id, policy.tenant_id)
        )
        final_text = rehydrate_response(air_out.sanitized_text, air_in.vault)

        if not air_in.is_sensitive and not air_out.should_refuse and final_text:
            gateway_cache.set(policy.tenant_id, resolved_alias, air_in.sanitized_text, {"response": final_text})

        cost = compute_request_cost(req.prompt, final_text, route="local", cache_hit=False)
        cost_ledger.record(cost, avoided_inference=True)
        trace_dict = trace.to_dict()

        telemetry_store.record_span({
            "trace_id": trace.trace_id,
            "tenant_id": policy.tenant_id,
            "alias": resolved_alias,
            "route": "local",
            "model": decision.model,
            "route_reason": decision.route_reason,
            "cache_tier": "MISS",
            "cache_similarity": 0.0,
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
            "fallback_used": False,
        })

        yield _sse("done", {
            "trace_id": trace.trace_id,
            "route": "local",
            "model": decision.model,
            "route_reason": decision.route_reason,
            "cache_tier": "MISS",
            "timings": trace_dict,
            "cost": cost.__dict__,
        })

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"X-Trace-ID": trace.trace_id, "Cache-Control": "no-cache"},
    )

