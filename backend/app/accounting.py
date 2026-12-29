import threading
from dataclasses import dataclass
from typing import Dict

# Reference cloud pricing (USD per 1M tokens) for hypothetical cloud-only baseline
DEFAULT_INPUT_USD_PER_1M = 0.30
DEFAULT_OUTPUT_USD_PER_1M = 2.50


@dataclass
class RequestCost:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    hypothetical_cloud_usd: float
    actual_usd: float
    saved_usd: float


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


def compute_request_cost(
    prompt: str,
    response: str,
    route: str,          # "local", "cloud", or "cache"
    cache_hit: bool = False,
) -> RequestCost:
    in_tok = estimate_tokens(prompt)
    out_tok = estimate_tokens(response)
    total_tok = in_tok + out_tok

    hypo_usd = (
        (in_tok / 1_000_000.0) * DEFAULT_INPUT_USD_PER_1M
        + (out_tok / 1_000_000.0) * DEFAULT_OUTPUT_USD_PER_1M
    )

    if cache_hit or route in ("local", "cache"):
        actual_usd = 0.0
    else:
        actual_usd = hypo_usd

    saved_usd = max(0.0, hypo_usd - actual_usd)
    return RequestCost(
        prompt_tokens=in_tok,
        completion_tokens=out_tok,
        total_tokens=total_tok,
        hypothetical_cloud_usd=round(hypo_usd, 6),
        actual_usd=round(actual_usd, 6),
        saved_usd=round(saved_usd, 6),
    )


class CostLedger:
    """Thread-safe running totals for tokens avoided and USD saved."""

    def __init__(self):
        self._lock = threading.Lock()
        self.total_requests = 0
        self.tokens_total = 0
        self.tokens_saved = 0
        self.hypothetical_cloud_usd = 0.0
        self.actual_usd = 0.0
        self.saved_usd = 0.0

    def record(self, cost: RequestCost, avoided_inference: bool) -> None:
        with self._lock:
            self.total_requests += 1
            self.tokens_total += cost.total_tokens
            if avoided_inference:
                self.tokens_saved += cost.total_tokens
            self.hypothetical_cloud_usd += cost.hypothetical_cloud_usd
            self.actual_usd += cost.actual_usd
            self.saved_usd += cost.saved_usd

    def summary(self) -> Dict:
        with self._lock:
            savings_pct = (
                round((self.saved_usd / self.hypothetical_cloud_usd) * 100.0, 2)
                if self.hypothetical_cloud_usd > 0
                else 0.0
            )
            return {
                "total_requests": self.total_requests,
                "tokens_total": self.tokens_total,
                "tokens_saved": self.tokens_saved,
                "hypothetical_cloud_usd": round(self.hypothetical_cloud_usd, 6),
                "actual_usd": round(self.actual_usd, 6),
                "saved_usd": round(self.saved_usd, 6),
                "savings_pct": savings_pct,
            }


# Shared gateway singleton
cost_ledger = CostLedger()
