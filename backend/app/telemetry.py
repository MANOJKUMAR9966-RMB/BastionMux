import duckdb
import threading
import time
from typing import Any, Dict, List

class TelemetryLogger:
    def __init__(self, db_path: str = "aegis_telemetry.duckdb"):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _init_db(self):
        with self._lock:
            con = duckdb.connect(self.db_path)
            con.execute("""
                CREATE TABLE IF NOT EXISTS requests (
                    timestamp DOUBLE,
                    route VARCHAR,
                    model VARCHAR,
                    cache_hit BOOLEAN,
                    is_sensitive BOOLEAN,
                    flags VARCHAR,
                    latency_ms DOUBLE,
                    complexity_score INT
                )
            """)
            con.close()

    def _write(self, record: Dict[str, Any]):
        with self._lock:
            con = duckdb.connect(self.db_path)
            con.execute("""
                INSERT INTO requests VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, [
                record["timestamp"],
                record["route"],
                record["model"],
                record["cache_hit"],
                record["is_sensitive"],
                ",".join(record["flags"]),
                record["latency_ms"],
                record["complexity_score"]
            ])
            con.close()

    def log_async(
        self,
        route: str,
        model: str,
        cache_hit: bool,
        is_sensitive: bool,
        flags: List[str],
        latency_ms: float,
        complexity_score: int
    ):
        record = {
            "timestamp": time.time(),
            "route": route,
            "model": model,
            "cache_hit": cache_hit,
            "is_sensitive": is_sensitive,
            "flags": flags,
            "latency_ms": round(latency_ms, 3),
            "complexity_score": complexity_score
        }
        t = threading.Thread(target=self._write, args=(record,), daemon=True)
        t.start()

    def summary(self) -> Dict[str, Any]:
        with self._lock:
            con = duckdb.connect(self.db_path)
            row = con.execute("""
                SELECT
                    COUNT(*) AS total_requests,
                    SUM(CASE WHEN cache_hit THEN 1 ELSE 0 END) AS cache_hits,
                    SUM(CASE WHEN route = 'local' THEN 1 ELSE 0 END) AS local_calls,
                    SUM(CASE WHEN route = 'cloud' THEN 1 ELSE 0 END) AS cloud_calls,
                    SUM(CASE WHEN is_sensitive THEN 1 ELSE 0 END) AS airlock_blocks,
                    AVG(latency_ms) AS avg_latency_ms
                FROM requests
            """).fetchone()
            con.close()

        return {
            "total_requests": row[0] or 0,
            "cache_hits": row[1] or 0,
            "local_calls": row[2] or 0,
            "cloud_calls": row[3] or 0,
            "airlock_blocks": row[4] or 0,
            "avg_latency_ms": round(row[5] or 0.0, 2)
        }

telemetry = TelemetryLogger()
