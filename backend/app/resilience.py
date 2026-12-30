import threading
import time
from typing import Dict


class CircuitBreaker:
    """Thread-safe CLOSED -> OPEN -> HALF_OPEN circuit breaker for cloud providers."""

    def __init__(
        self,
        name: str = "gemini",
        failure_threshold: int = 3,
        recovery_timeout_s: float = 30.0,
    ):
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout_s = recovery_timeout_s
        self._lock = threading.Lock()
        self.state = "CLOSED"
        self.consecutive_failures = 0
        self.total_failures = 0
        self.total_trips = 0
        self.opened_at = 0.0

    def allow_request(self) -> bool:
        with self._lock:
            if self.state == "CLOSED":
                return True
            if self.state == "OPEN":
                if (time.monotonic() - self.opened_at) >= self.recovery_timeout_s:
                    self.state = "HALF_OPEN"
                    return True
                return False
            # HALF_OPEN: allow one probe request
            return True

    def record_success(self) -> None:
        with self._lock:
            self.consecutive_failures = 0
            self.state = "CLOSED"

    def record_failure(self) -> None:
        with self._lock:
            self.consecutive_failures += 1
            self.total_failures += 1
            if self.state == "HALF_OPEN" or self.consecutive_failures >= self.failure_threshold:
                if self.state != "OPEN":
                    self.total_trips += 1
                self.state = "OPEN"
                self.opened_at = time.monotonic()

    def status(self) -> Dict:
        with self._lock:
            remaining = 0.0
            if self.state == "OPEN":
                remaining = max(0.0, self.recovery_timeout_s - (time.monotonic() - self.opened_at))
            return {
                "provider": self.name,
                "state": self.state,
                "consecutive_failures": self.consecutive_failures,
                "total_failures": self.total_failures,
                "total_trips": self.total_trips,
                "retry_in_s": round(remaining, 1),
            }


# Shared gateway singleton for Cloud Gemini
cloud_breaker = CircuitBreaker(name="gemini-3.5-flash-lite", failure_threshold=3, recovery_timeout_s=30.0)

