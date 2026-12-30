import re
from dataclasses import dataclass
from typing import Optional

from app.governance import MODEL_ALIASES, VirtualKeyPolicy
from app.resilience import CircuitBreaker, cloud_breaker

HIGH_COMPLEXITY_KEYWORDS = re.compile(
    r"(?i)\b(design|architect|distributed|system\s+design|prove|theorem|derive|"
    r"optimize|algorithm|complexity|refactor|debug|microservice|kubernetes|"
    r"concurrency|deadlock|neural|transformer|backprop|dynamic\s+programming)\b"
)


@dataclass
class RouteDecision:
    route: str              # "local" or "cloud"
    model: str              # physical model name
    fallback_model: str     # backup model if primary fails
    alias: str              # logical alias requested
    complexity_score: int   # 0-10
    route_reason: str       # human-readable explanation


def score_complexity(prompt: str) -> int:
    """Heuristic 0-10 complexity scorer."""
    score = 0
    length = len(prompt)
    if length > 120:
        score += 2
    if length > 300:
        score += 2
    if "```" in prompt or "def " in prompt or "class " in prompt:
        score += 2
    if HIGH_COMPLEXITY_KEYWORDS.search(prompt):
        score += 3
    if prompt.count("?") >= 2 or "\n" in prompt:
        score += 1
    return min(10, score)


def decide_route(
    prompt: str,
    policy: VirtualKeyPolicy,
    alias: str = "BastionMux/auto",
    is_sensitive: bool = False,
    injection_score: int = 0,
    cloud_api_configured: bool = False,
    breaker: Optional[CircuitBreaker] = None,
) -> RouteDecision:
    """Determine physical model, fallback, and explainable route_reason."""
    cb = breaker or cloud_breaker
    alias_cfg = MODEL_ALIASES.get(alias, MODEL_ALIASES["BastionMux/auto"])
    local_model = alias_cfg["local"]
    cloud_model = alias_cfg["cloud"]
    complexity = score_complexity(prompt)

    # 1. Hard privacy / alias / key gates -> always local
    if alias == "BastionMux/private" or not cloud_model:
        return RouteDecision("local", local_model, local_model, alias, complexity,
                             "Forced local: private alias requested")
    if not policy.allow_cloud:
        return RouteDecision("local", local_model, local_model, alias, complexity,
                             f"Forced local: tenant '{policy.tenant_id}' disallows cloud")
    if is_sensitive or injection_score >= 3:
        return RouteDecision("local", local_model, local_model, alias, complexity,
                             "Forced local: sensitive data or prompt injection detected")
    if not cloud_api_configured:
        return RouteDecision("local", local_model, local_model, alias, complexity,
                             "Routed local: no cloud API key configured")

    # 2. Check if cloud is warranted (flagship always prefers cloud; auto escalates at >= 5)
    wants_cloud = (alias == "BastionMux/flagship") or (complexity >= 5)
    if wants_cloud:
        if cb.allow_request():
            reason = (
                f"Escalated to cloud: flagship alias requested (score {complexity}/10)"
                if alias == "BastionMux/flagship"
                else f"Escalated to cloud: high-complexity prompt (score {complexity}/10)"
            )
            return RouteDecision("cloud", cloud_model, local_model, alias, complexity, reason)
        return RouteDecision("local", local_model, local_model, alias, complexity,
                             "Failover to local: cloud circuit breaker OPEN")

    return RouteDecision("local", local_model, local_model, alias, complexity,
                         f"Routed local: low-complexity prompt (score {complexity}/10)")
