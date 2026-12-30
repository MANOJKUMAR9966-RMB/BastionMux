import statistics
import time

from app.accounting import compute_request_cost
from app.airlock import rehydrate_response, scan_and_sanitize
from app.cache import TwoTierCache
from app.governance import resolve_key_and_alias
from app.resilience import CircuitBreaker


def percentile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return round(s[idx], 3)


def run_benchmark():
    print("=== BastionMux v20.0 Benchmark ===")

    # 1. C++ Airlock hot path
    prompts = [
        "What is Dijkstra's algorithm in one line?",
        "Reply to manoj@example.com with the benchmark summary.",
        "Debug key: aK9mP2xQ7vL4nR8wT1yZ6bC3dF5gH0jK",
    ]
    air_ms = []
    for _ in range(10):
        for p in prompts:
            r = scan_and_sanitize(p, direction="request")
            air_ms.append(r.airlock_ms)

    print(
        f"[Airlock C++] runs={len(air_ms)} | "
        f"p50={percentile(air_ms, 50)}ms | p95={percentile(air_ms, 95)}ms | "
        f"avg={round(statistics.mean(air_ms), 3)}ms"
    )

    # 2. Vault tokenization + rehydration
    req = scan_and_sanitize("Send update to manoj@example.com", direction="request")
    resp = scan_and_sanitize("Sent to <TOKEN_EMAIL_01>. Key: aK9mP2xQ7vL4nR8wT1yZ6bC3dF5gH0jK", direction="response")
    final = rehydrate_response(resp.sanitized_text, req.vault)
    ok_rehydrate = ("manoj@example.com" in final) and ("[BLOCKED_HIGH_ENTROPY_SECRET]" in final)
    print(f"[Vault/Block] ok={ok_rehydrate} | final={final}")

    # 3. Two-tier cache (L1 exact & L2 semantic)
    cache = TwoTierCache(max_entries=100, ttl_s=60.0, l2_threshold=0.70)
    cache.set("dev-student", "BastionMux/auto", "What is BFS algorithm in one line?", {"response": "Level-order traversal."})

    l1_ms, l2_ms = [], []
    for _ in range(50):
        l1_ms.append(cache.get("dev-student", "BastionMux/auto", "What is BFS algorithm in one line?").cache_ms)
        l2_ms.append(cache.get("dev-student", "BastionMux/auto", "explain bfs algorithm briefly").cache_ms)

    cross_tenant = cache.get("guest-demo", "BastionMux/auto", "What is BFS algorithm in one line?")
    print(
        f"[Cache L1]    p50={percentile(l1_ms, 50)}ms | p95={percentile(l1_ms, 95)}ms"
    )
    print(
        f"[Cache L2]    p50={percentile(l2_ms, 50)}ms | p95={percentile(l2_ms, 95)}ms | "
        f"cross_tenant_hit={cross_tenant.hit}"
    )

    # 4. Governance & Circuit Breaker
    _, _, err_bad = resolve_key_and_alias("strict-private-key", "BastionMux/flagship")
    cb = CircuitBreaker(name="bench", failure_threshold=2, recovery_timeout_s=0.1)
    cb.record_failure()
    cb.record_failure()
    tripped = (cb.status()["state"] == "OPEN")
    time.sleep(0.15)
    half_open = cb.allow_request() and (cb.status()["state"] == "HALF_OPEN")
    cb.record_success()
    recovered = (cb.status()["state"] == "CLOSED")
    print(
        f"[Governance]  blocked_unauthorized={err_bad is not None} | "
        f"cb_tripped={tripped} | cb_half_open={half_open} | cb_recovered={recovered}"
    )

    # 5. Cost accounting
    c_local = compute_request_cost("Explain transformers in detail", "Self-attention weighs token pairs.", route="local")
    c_cloud = compute_request_cost("Explain transformers in detail", "Self-attention weighs token pairs.", route="cloud")
    print(
        f"[Accounting]  local_usd=${c_local.actual_usd:.6f} (saved ${c_local.saved_usd:.6f}) | "
        f"cloud_usd=${c_cloud.actual_usd:.6f}"
    )
    print("=== Benchmark Complete ===")


if __name__ == "__main__":
    run_benchmark()
