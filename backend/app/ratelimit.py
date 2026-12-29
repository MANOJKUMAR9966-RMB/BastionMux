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

import threading
import time
from dataclasses import dataclass
from typing import Dict, Tuple


@dataclass
class Bucket:
    tokens: float
    last_refill: float


class TokenBucketLimiter:
    """Thread-safe per-tenant token bucket rate limiter."""

    def __init__(self, capacity: int = 10, refill_per_sec: float = 10.0 / 60.0) -> None:
        self.capacity = float(capacity)
        self.refill_per_sec = refill_per_sec
        self._buckets: Dict[str, Bucket] = {}
        self._lock = threading.Lock()

    def allow(self, tenant_id: str, cost: float = 1.0) -> Tuple[bool, float, int]:
        """Returns (allowed, retry_after_sec, remaining_tokens)."""
        now = time.monotonic()
        with self._lock:
            bucket = self._buckets.get(tenant_id)
            if bucket is None:
                bucket = Bucket(tokens=self.capacity, last_refill=now)
                self._buckets[tenant_id] = bucket

            elapsed = max(0.0, now - bucket.last_refill)
            bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.refill_per_sec)
            bucket.last_refill = now

            if bucket.tokens >= cost:
                bucket.tokens -= cost
                return True, 0.0, int(bucket.tokens)

            needed = cost - bucket.tokens
            retry_after = needed / self.refill_per_sec if self.refill_per_sec > 0 else 60.0
            return False, retry_after, 0


limiter = TokenBucketLimiter(capacity=10, refill_per_sec=10.0 / 60.0)
