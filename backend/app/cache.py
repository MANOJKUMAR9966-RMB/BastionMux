import hashlib
import time
from collections import OrderedDict
from typing import Any, Dict, Optional

class TTLCache:
    def __init__(self, ttl_seconds: int = 300, max_size: int = 500):
        self.ttl_seconds = ttl_seconds
        self.max_size = max_size
        self._store: OrderedDict[str, Dict[str, Any]] = OrderedDict()

    def _make_key(self, prompt: str) -> str:
        # Normalize whitespace and casing for higher cache hit rates
        normalized = " ".join(prompt.strip().lower().split())
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    def get(self, prompt: str) -> Optional[Dict[str, Any]]:
        key = self._make_key(prompt)
        entry = self._store.get(key)
        if not entry:
            return None

        if time.time() > entry["expires_at"]:
            del self._store[key]
            return None

        # Mark as recently used
        self._store.move_to_end(key)
        return entry["value"]

    def set(self, prompt: str, value: Dict[str, Any]) -> None:
        key = self._make_key(prompt)
        if key in self._store:
            self._store.move_to_end(key)
        elif len(self._store) >= self.max_size:
            self._store.popitem(last=False)

        self._store[key] = {
            "value": value,
            "expires_at": time.time() + self.ttl_seconds
        }

    def stats(self) -> Dict[str, int]:
        return {
            "entries": len(self._store),
            "max_size": self.max_size,
            "ttl_seconds": self.ttl_seconds
        }

cache = TTLCache(ttl_seconds=300, max_size=500)
