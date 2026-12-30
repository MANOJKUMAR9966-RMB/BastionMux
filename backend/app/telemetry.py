import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "BastionMux_v20.duckdb"


class TelemetryStore:
    """Thread-safe DuckDB telemetry store for spans, percentiles, and redaction audit events."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = duckdb.connect(str(self.db_path))
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS request_spans (
                    trace_id VARCHAR PRIMARY KEY,
                    timestamp_utc VARCHAR,
                    tenant_id VARCHAR,
                    alias VARCHAR,
                    route VARCHAR,
                    model VARCHAR,
                    route_reason VARCHAR,
                    cache_tier VARCHAR,
                    cache_similarity DOUBLE,
                    complexity_score INTEGER,
                    injection_score INTEGER,
                    is_sensitive BOOLEAN,
                    airlock_refused BOOLEAN,
                    prompt_preview VARCHAR,
                    prompt_tokens INTEGER,
                    completion_tokens INTEGER,
                    total_tokens INTEGER,
                    hypothetical_cloud_usd DOUBLE,
                    actual_usd DOUBLE,
                    saved_usd DOUBLE,
                    airlock_in_ms DOUBLE,
                    cache_ms DOUBLE,
                    inference_ms DOUBLE,
                    airlock_out_ms DOUBLE,
                    ttft_ms DOUBLE,
                    total_ms DOUBLE,
                    fallback_used BOOLEAN
                )
            """)
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS redaction_audit (
                    event_id VARCHAR PRIMARY KEY,
                    trace_id VARCHAR,
                    span_id VARCHAR,
                    tenant_id VARCHAR,
                    policy_id VARCHAR,
                    timestamp_utc VARCHAR,
                    direction VARCHAR,
                    entity_type VARCHAR,
                    mode VARCHAR,
                    original_hash VARCHAR,
                    engine VARCHAR
                )
            """)

    def record_span(self, span: Dict[str, Any]) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute("""
                INSERT OR REPLACE INTO request_spans VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
            """, [
                span["trace_id"],
                span.get("timestamp_utc", now_iso),
                span.get("tenant_id", "default"),
                span.get("alias", "BastionMux/auto"),
                span.get("route", "local"),
                span.get("model", "qwen2.5:3b"),
                span.get("route_reason", ""),
                span.get("cache_tier", "MISS"),
                float(span.get("cache_similarity", 0.0)),
                int(span.get("complexity_score", 0)),
                int(span.get("injection_score", 0)),
                bool(span.get("is_sensitive", False)),
                bool(span.get("airlock_refused", False)),
                str(span.get("prompt_preview", ""))[:180],
                int(span.get("prompt_tokens", 0)),
                int(span.get("completion_tokens", 0)),
                int(span.get("total_tokens", 0)),
                float(span.get("hypothetical_cloud_usd", 0.0)),
                float(span.get("actual_usd", 0.0)),
                float(span.get("saved_usd", 0.0)),
                float(span.get("airlock_in_ms", 0.0)),
                float(span.get("cache_ms", 0.0)),
                float(span.get("inference_ms", 0.0)),
                float(span.get("airlock_out_ms", 0.0)),
                float(span.get("ttft_ms", 0.0)),
                float(span.get("total_ms", 0.0)),
                bool(span.get("fallback_used", False)),
            ])

    def record_audit_events(self, events: List[Dict[str, Any]]) -> None:
        if not events:
            return
        with self._lock:
            for ev in events:
                self._conn.execute("""
                    INSERT OR REPLACE INTO redaction_audit VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                """, [
                    ev["event_id"],
                    ev["trace_id"],
                    ev["span_id"],
                    ev["tenant_id"],
                    ev["policy_id"],
                    ev["timestamp_utc"],
                    ev["direction"],
                    ev["entity_type"],
                    ev["mode"],
                    ev["original_hash"],
                    ev["engine"],
                ])

    def get_analytics(self) -> Dict[str, Any]:
        with self._lock:
            row = self._conn.execute("""
                SELECT
                    COUNT(*) AS total_requests,
                    COALESCE(QUANTILE_CONT(total_ms, 0.50), 0.0) AS p50_ms,
                    COALESCE(QUANTILE_CONT(total_ms, 0.95), 0.0) AS p95_ms,
                    COALESCE(QUANTILE_CONT(total_ms, 0.99), 0.0) AS p99_ms,
                    COALESCE(AVG(total_ms), 0.0) AS avg_ms,
                    COALESCE(SUM(CASE WHEN cache_tier = 'L1' THEN 1 ELSE 0 END), 0) AS l1_hits,
                    COALESCE(SUM(CASE WHEN cache_tier = 'L2' THEN 1 ELSE 0 END), 0) AS l2_hits,
                    COALESCE(SUM(CASE WHEN route = 'local' THEN 1 ELSE 0 END), 0) AS local_count,
                    COALESCE(SUM(CASE WHEN route = 'cloud' THEN 1 ELSE 0 END), 0) AS cloud_count,
                    COALESCE(SUM(CASE WHEN airlock_refused THEN 1 ELSE 0 END), 0) AS refused_count,
                    COALESCE(SUM(CASE WHEN fallback_used THEN 1 ELSE 0 END), 0) AS fallback_count,
                    COALESCE(SUM(total_tokens), 0) AS total_tokens,
                    COALESCE(SUM(hypothetical_cloud_usd), 0.0) AS hypothetical_cloud_usd,
                    COALESCE(SUM(actual_usd), 0.0) AS actual_usd,
                    COALESCE(SUM(saved_usd), 0.0) AS saved_usd
                FROM request_spans
            """).fetchone()

            audit_count = self._conn.execute("SELECT COUNT(*) FROM redaction_audit").fetchone()[0]
            total_req = int(row[0])
            l1 = int(row[5])
            l2 = int(row[6])
            hit_rate = round(((l1 + l2) / total_req) * 100.0, 2) if total_req else 0.0
            hypo = float(row[12])
            saved = float(row[14])
            savings_pct = round((saved / hypo) * 100.0, 2) if hypo > 0 else 0.0

            return {
                "total_requests": total_req,
                "latency_ms": {
                    "p50": round(float(row[1]), 2),
                    "p95": round(float(row[2]), 2),
                    "p99": round(float(row[3]), 2),
                    "avg": round(float(row[4]), 2),
                },
                "cache": {
                    "l1_hits": l1,
                    "l2_hits": l2,
                    "hit_rate_pct": hit_rate,
                },
                "routes": {
                    "local": int(row[7]),
                    "cloud": int(row[8]),
                    "fallback_used": int(row[10]),
                },
                "security": {
                    "refused_requests": int(row[9]),
                    "redaction_events": int(audit_count),
                },
                "cost": {
                    "total_tokens": int(row[11]),
                    "hypothetical_cloud_usd": round(hypo, 6),
                    "actual_usd": round(float(row[13]), 6),
                    "saved_usd": round(saved, 6),
                    "savings_pct": savings_pct,
                },
            }

    def get_history(
        self,
        limit: int = 50,
        route: Optional[str] = None,
        cache_tier: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        clauses = []
        params: List[Any] = []
        if route:
            clauses.append("route = ?")
            params.append(route)
        if cache_tier:
            clauses.append("cache_tier = ?")
            params.append(cache_tier)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(int(limit))

        with self._lock:
            cur = self._conn.execute(
                f"SELECT * FROM request_spans {where} ORDER BY timestamp_utc DESC LIMIT ?",
                params,
            )
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def get_redactions(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM redaction_audit ORDER BY timestamp_utc DESC LIMIT ?",
                [int(limit)],
            )
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]


# Shared gateway singleton
telemetry_store = TelemetryStore()
