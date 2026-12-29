import hashlib
import math
import re
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "of", "to",
    "for", "with", "by", "from", "about", "what", "how", "why", "explain", "tell",
    "me", "give", "one", "line", "briefly", "short", "please", "can", "you",
}


def _tokenize(text: str) -> Counter:
    words = re.findall(r"[a-z0-9]+", text.lower())
    filtered = [w for w in words if w not in STOPWORDS]
    # Fallback to all words if prompt was only stopwords
    return Counter(filtered if filtered else words)


def _cosine_similarity(c1: Counter, c2: Counter) -> float:
    if not c1 or not c2:
        return 0.0
    common = set(c1.keys()) & set(c2.keys())
    if not common:
        return 0.0
    dot = sum(c1[k] * c2[k] for k in common)
    mag1 = math.sqrt(sum(v * v for v in c1.values()))
    mag2 = math.sqrt(sum(v * v for v in c2.values()))
    if mag1 == 0.0 or mag2 == 0.0:
        return 0.0
    return dot / (mag1 * mag2)


@dataclass
class CacheLookupResult:
    hit: bool
    tier: str              # "L1", "L2", or "MISS"
    value: Optional[Dict[str, Any]]
    similarity: float      # 1.0 for L1 exact hit, 0.70-0.99 for L2, 0.0 for miss
    cache_ms: float


class TwoTierCache:
    """Thread-safe tenant-scoped L1 exact TTL cache + L2 semantic cosine cache."""

    def __init__(
        self,
        max_entries: int = 512,
        ttl_s: float = 300.0,
        l2_threshold: float = 0.70,
    ):
        self.max_entries = max_entries
        self.ttl_s = ttl_s
        self.l2_threshold = l2_threshold
        self._lock = threading.Lock()
        self._l1: "OrderedDict[str, Tuple[float, Dict[str, Any]]]" = OrderedDict()
        # Scoped by (tenant_id, alias) -> list of (expires_at, token_counter, payload)
        self._l2: Dict[Tuple[str, str], List[Tuple[float, Counter, Dict[str, Any]]]] = {}
        self.l1_hits = 0
        self.l2_hits = 0
        self.misses = 0

    @staticmethod
    def _make_l1_key(tenant_id: str, alias: str, prompt: str) -> str:
        norm = " ".join(prompt.strip().lower().split())
        raw = f"{tenant_id}|{alias}|{norm}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, tenant_id: str, alias: str, prompt: str) -> CacheLookupResult:
        start = time.perf_counter()
        key = self._make_l1_key(tenant_id, alias, prompt)
        now = time.monotonic()

        with self._lock:
            # 1. L1 Exact Match
            entry = self._l1.get(key)
            if entry is not None:
                expires_at, payload = entry
                if now < expires_at:
                    self._l1.move_to_end(key)
                    self.l1_hits += 1
                    elapsed = (time.perf_counter() - start) * 1000.0
                    return CacheLookupResult(True, "L1", payload, 1.0, round(elapsed, 4))
                del self._l1[key]

            # 2. L2 Semantic Match (strictly within same tenant_id + alias)
            scope = (tenant_id, alias)
            bucket = self._l2.get(scope, [])
            alive = [item for item in bucket if now < item[0]]
            if len(alive) != len(bucket):
                self._l2[scope] = alive

            if alive:
                q_vec = _tokenize(prompt)
                best_sim = 0.0
                best_payload = None
                for _, c_vec, payload in alive:
                    sim = _cosine_similarity(q_vec, c_vec)
                    if sim > best_sim:
                        best_sim = sim
                        best_payload = payload

                if best_payload is not None and best_sim >= self.l2_threshold:
                    self.l2_hits += 1
                    elapsed = (time.perf_counter() - start) * 1000.0
                    return CacheLookupResult(True, "L2", best_payload, round(best_sim, 3), round(elapsed, 4))

            self.misses += 1
            elapsed = (time.perf_counter() - start) * 1000.0
            return CacheLookupResult(False, "MISS", None, 0.0, round(elapsed, 4))

    def set(self, tenant_id: str, alias: str, prompt: str, payload: Dict[str, Any]) -> None:
        key = self._make_l1_key(tenant_id, alias, prompt)
        expires_at = time.monotonic() + self.ttl_s
        scope = (tenant_id, alias)
        vec = _tokenize(prompt)

        with self._lock:
            self._l1[key] = (expires_at, payload)
            self._l1.move_to_end(key)
            while len(self._l1) > self.max_entries:
                self._l1.popitem(last=False)

            bucket = self._l2.setdefault(scope, [])
            bucket.append((expires_at, vec, payload))
            if len(bucket) > self.max_entries:
                self._l2[scope] = bucket[-self.max_entries:]

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            total = self.l1_hits + self.l2_hits + self.misses
            hit_rate = round(((self.l1_hits + self.l2_hits) / total) * 100.0, 2) if total else 0.0
            return {
                "l1_entries": len(self._l1),
                "l1_hits": self.l1_hits,
                "l2_hits": self.l2_hits,
                "misses": self.misses,
                "hit_rate_pct": hit_rate,
            }


# Shared gateway singleton
gateway_cache = TwoTierCache(max_entries=512, ttl_s=300.0, l2_threshold=0.70)
