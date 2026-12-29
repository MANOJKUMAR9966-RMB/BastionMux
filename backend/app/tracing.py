import time
import uuid
from dataclasses import dataclass, field
from typing import Dict


@dataclass
class RequestTrace:
    """Lightweight OpenTelemetry-style per-request span tracker."""
    trace_id: str = field(default_factory=lambda: f"tr-{uuid.uuid4().hex[:16]}")
    started_at: float = field(default_factory=time.perf_counter)
    stages_ms: Dict[str, float] = field(default_factory=dict)

    def record_stage(self, name: str, elapsed_ms: float) -> None:
        self.stages_ms[name] = round(max(0.0, elapsed_ms), 3)

    def mark_since(self, name: str, stage_start: float) -> float:
        elapsed_ms = (time.perf_counter() - stage_start) * 1000.0
        self.record_stage(name, elapsed_ms)
        return self.stages_ms[name]

    def total_ms(self) -> float:
        return round((time.perf_counter() - self.started_at) * 1000.0, 3)

    def to_dict(self) -> Dict:
        return {
            "trace_id": self.trace_id,
            "airlock_in_ms": self.stages_ms.get("airlock_in_ms", 0.0),
            "cache_ms": self.stages_ms.get("cache_ms", 0.0),
            "inference_ms": self.stages_ms.get("inference_ms", 0.0),
            "airlock_out_ms": self.stages_ms.get("airlock_out_ms", 0.0),
            "ttft_ms": self.stages_ms.get("ttft_ms", 0.0),
            "total_ms": self.total_ms(),
        }
