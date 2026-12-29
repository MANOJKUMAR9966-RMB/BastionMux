import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, Tuple


@dataclass
class RateLimitResult:
    allowed: bool
    reason: str
    retry_after_s: int
    rpm_used: int
    rpm_limit: int
    tpm_used: int
    tpm_limit: int


class DualRateLimiter:
    """Thread-safe sliding-window RPM + TPM limiter scoped per tenant."""

    def __init__(self, window_s: int = 60):
        self.window_s = window_s
        self._lock = threading.Lock()
        self._requests: Dict[str, Deque[float]] = {}
        self._tokens: Dict[str, Deque[Tuple[float, int]]] = {}

    def _prune(self, tenant_id: str, now: float) -> None:
        cutoff = now - self.window_s
        rq = self._requests.setdefault(tenant_id, deque())
        while rq and rq[0] <= cutoff:
            rq.popleft()
        tq = self._tokens.setdefault(tenant_id, deque())
        while tq and tq[0][0] <= cutoff:
            tq.popleft()

    def check_and_consume(
        self,
        tenant_id: str,
        estimated_tokens: int,
        rpm_limit: int,
        tpm_limit: int,
    ) -> RateLimitResult:
        now = time.monotonic()
        with self._lock:
            self._prune(tenant_id, now)
            rq = self._requests[tenant_id]
            tq = self._tokens[tenant_id]

            rpm_used = len(rq)
            tpm_used = sum(cnt for _, cnt in tq)

            if rpm_used + 1 > rpm_limit:
                oldest = rq[0] if rq else now
                retry_after = max(1, int(self.window_s - (now - oldest)) + 1)
                return RateLimitResult(
                    allowed=False,
                    reason="RPM_LIMIT_EXCEEDED",
                    retry_after_s=retry_after,
                    rpm_used=rpm_used,
                    rpm_limit=rpm_limit,
                    tpm_used=tpm_used,
                    tpm_limit=tpm_limit,
                )

            if tpm_used + estimated_tokens > tpm_limit:
                oldest = tq[0][0] if tq else now
                retry_after = max(1, int(self.window_s - (now - oldest)) + 1)
                return RateLimitResult(
                    allowed=False,
                    reason="TPM_LIMIT_EXCEEDED",
                    retry_after_s=retry_after,
                    rpm_used=rpm_used,
                    rpm_limit=rpm_limit,
                    tpm_used=tpm_used,
                    tpm_limit=tpm_limit,
                )

            rq.append(now)
            tq.append((now, max(1, estimated_tokens)))
            return RateLimitResult(
                allowed=True,
                reason="OK",
                retry_after_s=0,
                rpm_used=rpm_used + 1,
                rpm_limit=rpm_limit,
                tpm_used=tpm_used + max(1, estimated_tokens),
                tpm_limit=tpm_limit,
            )


def estimate_tokens(text: str) -> int:
    """Fast heuristic token estimate (~4 chars per token)."""
    return max(1, len(text) // 4)


# Shared gateway singleton
rate_limiter = DualRateLimiter(window_s=60)
