import re
from typing import Dict, List

class PrivacyAirlock:
    def __init__(self):
        # Regex patterns for sensitive credentials and PII
        self.patterns = {
            "api_key": r"(?i)(sk-[a-zA-Z0-9]{20,}|AIza[0-9A-Za-z\-_]{35}|ghp_[a-zA-Z0-9]{36}|api[_-]?key\s*[:=]\s*['\"]?\S+)",
            "email": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
            "phone": r"\b(?:\+91[-\s]?)?[6-9]\d{9}\b",
            "password": r"(?i)(password|passwd|pwd)\s*[:=]\s*\S+",
            "bearer_token": r"(?i)bearer\s+[a-zA-Z0-9\-\._~\+\/]+=*",
        }
        # Keywords that suggest private local context
        self.private_keywords = [
            "my notes", "private", "confidential", "secret",
            "my resume", "bank", "otp", "pan card", "aadhaar"
        ]

    def inspect(self, prompt: str) -> Dict:
        flags: List[str] = []

        for label, pattern in self.patterns.items():
            if re.search(pattern, prompt):
                flags.append(label)

        lower_prompt = prompt.lower()
        for kw in self.private_keywords:
            if kw in lower_prompt:
                flags.append(f"keyword:{kw}")

        return {
            "is_sensitive": len(flags) > 0,
            "flags": flags
        }

airlock = PrivacyAirlock()
