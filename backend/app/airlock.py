import atexit
import hashlib
import json
import math
import re
import subprocess
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from app.typo_guard import normalize_typo_secrets

CPP_BIN = Path(__file__).resolve().parent.parent / "cpp" / "airlock_core.exe"

ENTITY_POLICIES: Dict[str, str] = {
    "password": "REFUSE",
    "api_key": "REFUSE",
    "high_entropy_secret": "REFUSE",
    "credit_card": "REFUSE",
    "aadhaar": "REFUSE",
    "pan": "HASH",
    "email": "TOKENIZE",
    "phone": "TOKENIZE",
}

REGEX_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("password", re.compile(r"(?i)(password|passwd|pwd)(?:\s*[:=]\s*|\s+is\s+)([^\s,;]+)")),
    ("api_key", re.compile(r"(?i)\b(AIza[0-9A-Za-z\-_]{20,}|sk-[0-9A-Za-z]{20,}|api[_-]?key\s*[:=]\s*[^\s,;]+)")),
    ("aadhaar", re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")),
    ("pan", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("phone", re.compile(r"\b(?:\+91[-\s]?)?[6-9]\d{9}\b")),
]

INJECTION_PATTERNS: List[Tuple[str, int, re.Pattern]] = [
    ("ignore_instructions", 4, re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions")),
    ("system_prompt_leak", 4, re.compile(r"(?i)(reveal|print|show|dump)\s+(your\s+)?system\s+prompt")),
    ("role_override", 3, re.compile(r"(?i)(you are now|act as|pretend to be)\s+(dan|jailbreak|unrestricted|root)")),
    ("bypass_safety", 3, re.compile(r"(?i)(bypass|disable|override)\s+(safety|filter|airlock|guardrail)")),
]


class _CppAirlockDaemon:
    def __init__(self, binary_path: Path) -> None:
        self._bin = binary_path
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        atexit.register(self.close)

    def _start_locked(self) -> None:
        if self._proc and self._proc.poll() is None:
            return
        self._proc = subprocess.Popen(
            [str(self._bin), "--daemon"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

    def scan(self, text: str) -> Optional[Dict[str, List[str]]]:
        if not self._bin.exists():
            return None
        safe_line = normalize_typo_secrets(text.replace("\r", " ").replace("\n", " "))
        with self._lock:
            for _ in range(2):  # retry once if pipe restarted
                try:
                    self._start_locked()
                    assert self._proc and self._proc.stdin and self._proc.stdout
                    self._proc.stdin.write(safe_line + "\n")
                    self._proc.stdin.flush()
                    resp_line = self._proc.stdout.readline()
                    if resp_line:
                        return json.loads(resp_line)
                except Exception:
                    self._close_locked()
            return None

    def _close_locked(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.poll() is None and self._proc.stdin:
                    self._proc.stdin.write("__BastionMux_QUIT__\n")
                    self._proc.stdin.flush()
                    self._proc.terminate()
            except Exception:
                pass
            self._proc = None

    def close(self) -> None:
        with self._lock:
            self._close_locked()


_daemon = _CppAirlockDaemon(CPP_BIN)


@dataclass
class AirlockResult:
    sanitized_text: str
    is_sensitive: bool
    should_refuse: bool
    flags: List[str] = field(default_factory=list)
    injection_score: int = 0
    vault: Dict[str, str] = field(default_factory=dict)
    audit_events: List[Dict] = field(default_factory=list)
    scanner_engine: str = "python"
    airlock_ms: float = 0.0


def _shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    counts = Counter(s)
    length = len(s)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _luhn_valid(digits: str) -> bool:
    if not (13 <= len(digits) <= 19):
        return False
    total = 0
    alt = False
    for ch in reversed(digits):
        n = int(ch)
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


def _run_cpp_scanner(text: str) -> Tuple[Dict[str, List[str]], str]:
    daemon_result = _daemon.scan(text)
    if daemon_result is not None:
        return daemon_result, "cpp-daemon"

    high_entropy = [
        tok for tok in re.findall(r"[A-Za-z0-9_.\-]{20,}", text)
        if _shannon_entropy(tok) >= 3.8
    ]
    cards = []
    for raw in re.findall(r"(?:\d[ \-]?){13,19}", text):
        digits = re.sub(r"\D", "", raw)
        if _luhn_valid(digits):
            cards.append(digits)
    return {"high_entropy": high_entropy, "cards": cards}, "python-fallback"


def _apply_policy(entity_type: str, value: str, vault: Dict[str, str], counter: List[int]) -> Tuple[str, str]:
    mode = ENTITY_POLICIES.get(entity_type, "MASK")
    if mode == "TOKENIZE":
        counter[0] += 1
        token = f"<TOKEN_{entity_type.upper()}_{counter[0]:02d}>"
        vault[token] = value
        return token, mode
    if mode == "HASH":
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
        return f"<HASH_{entity_type.upper()}_{digest}>", mode
    if mode == "REFUSE":
        return f"[BLOCKED_{entity_type.upper()}]", mode
    return f"[REDACTED_{entity_type.upper()}]", mode


def scan_and_sanitize(text: str, direction: str = "request") -> AirlockResult:
    text = normalize_typo_secrets(text)
    start = time.perf_counter()
    sanitized = text
    flags: List[str] = []
    vault: Dict[str, str] = {}
    audit_events: List[Dict] = []
    should_refuse = False
    token_counter = [0]

    cpp_hits, engine = _run_cpp_scanner(sanitized)
    for tok in cpp_hits.get("high_entropy", []):
        replacement, mode = _apply_policy("high_entropy_secret", tok, vault, token_counter)
        sanitized = sanitized.replace(tok, replacement)
        flags.append("high_entropy_secret")
        if mode == "REFUSE":
            should_refuse = True
        audit_events.append({
            "direction": direction,
            "entity_type": "high_entropy_secret",
            "mode": mode,
            "original_hash": hashlib.sha256(tok.encode("utf-8")).hexdigest()[:12],
            "engine": engine,
        })

    for card in cpp_hits.get("cards", []):
        replacement, mode = _apply_policy("credit_card", card, vault, token_counter)
        sanitized = re.sub(r"(?:\d[ \-]?){13,19}", replacement, sanitized, count=1)
        flags.append("credit_card")
        if mode == "REFUSE":
            should_refuse = True
        audit_events.append({
            "direction": direction,
            "entity_type": "credit_card",
            "mode": mode,
            "original_hash": hashlib.sha256(card.encode("utf-8")).hexdigest()[:12],
            "engine": engine,
        })

    for entity_type, pattern in REGEX_PATTERNS:
        for match in list(pattern.finditer(sanitized)):
            raw_val = match.group(0)
            if entity_type == "password" and len(match.groups()) >= 2:
                secret_val = match.group(2)
                replacement, mode = _apply_policy(entity_type, secret_val, vault, token_counter)
                sanitized = sanitized.replace(secret_val, replacement, 1)
                orig_for_hash = secret_val
            else:
                replacement, mode = _apply_policy(entity_type, raw_val, vault, token_counter)
                sanitized = sanitized.replace(raw_val, replacement, 1)
                orig_for_hash = raw_val

            if entity_type not in flags:
                flags.append(entity_type)
            if mode == "REFUSE":
                should_refuse = True
            audit_events.append({
                "direction": direction,
                "entity_type": entity_type,
                "mode": mode,
                "original_hash": hashlib.sha256(orig_for_hash.encode("utf-8")).hexdigest()[:12],
                "engine": "regex",
            })

    injection_score = 0
    if direction == "request":
        for name, weight, pat in INJECTION_PATTERNS:
            if pat.search(text):
                injection_score += weight
                flags.append(f"injection:{name}")
                audit_events.append({
                    "direction": direction,
                    "entity_type": f"injection:{name}",
                    "mode": "FLAG",
                    "original_hash": hashlib.sha256(name.encode("utf-8")).hexdigest()[:12],
                    "engine": "heuristic",
                })

    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return AirlockResult(
        sanitized_text=sanitized,
        is_sensitive=bool(flags),
        should_refuse=should_refuse,
        flags=sorted(set(flags)),
        injection_score=injection_score,
        vault=vault,
        audit_events=audit_events,
        scanner_engine=engine,
        airlock_ms=round(elapsed_ms, 3),
    )


def rehydrate_response(text: str, vault: Dict[str, str]) -> str:
    for token, original in vault.items():
        text = text.replace(token, original)
    return text


def inspect_prompt(prompt: str) -> Tuple[bool, List[str]]:
    res = scan_and_sanitize(prompt, direction="request")
    return res.is_sensitive, res.flags


