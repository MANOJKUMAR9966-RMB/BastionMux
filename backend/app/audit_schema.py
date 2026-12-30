from datetime import datetime, timezone
from typing import Dict, List
import uuid

POLICY_VERSION = "BastionMux-airlock-v20.0"

def enrich_audit_events(
    raw_events: List[Dict],
    trace_id: str,
    tenant_id: str = "default",
) -> List[Dict]:
    """Attach trace/span IDs, tenant scope, policy version, and UTC timestamp to raw Airlock events."""
    now_iso = datetime.now(timezone.utc).isoformat()
    enriched = []
    for ev in raw_events:
        enriched.append({
            "event_id": str(uuid.uuid4())[:12],
            "trace_id": trace_id,
            "span_id": str(uuid.uuid4())[:8],
            "tenant_id": tenant_id,
            "policy_id": POLICY_VERSION,
            "timestamp_utc": now_iso,
            "direction": ev.get("direction", "request"),
            "entity_type": ev.get("entity_type", "unknown"),
            "mode": ev.get("mode", "FLAG"),
            "original_hash": ev.get("original_hash", ""),
            "engine": ev.get("engine", "unknown"),
        })
    return enriched
