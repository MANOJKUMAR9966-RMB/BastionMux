from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# Logical model aliases decoupled from physical model names
MODEL_ALIASES: Dict[str, Dict[str, str]] = {
    "BastionMux/auto": {
        "local": "qwen2.5:3b",
        "cloud": "gemini-3.5-flash-lite",
        "description": "Smart routing between local GPU and cloud based on complexity and privacy.",
    },
    "BastionMux/private": {
        "local": "qwen2.5:3b",
        "cloud": "",
        "description": "Strict local-only execution. Never escalates to cloud.",
    },
    "BastionMux/flagship": {
        "local": "qwen2.5:3b",
        "cloud": "gemini-3.5-flash-lite",
        "description": "Prefers cloud reasoning when safe and available; falls back to local.",
    },
}


@dataclass
class VirtualKeyPolicy:
    key: str
    tenant_id: str
    allowed_aliases: List[str]
    allow_cloud: bool
    rpm_limit: int
    tpm_limit: int
    max_output_tokens: int


# Scoped virtual keys for the BastionMux Control Plane
VIRTUAL_KEYS: Dict[str, VirtualKeyPolicy] = {
    "dev-student-key": VirtualKeyPolicy(
        key="dev-student-key",
        tenant_id="dev-student",
        allowed_aliases=["BastionMux/auto", "BastionMux/private", "BastionMux/flagship"],
        allow_cloud=True,
        rpm_limit=30,
        tpm_limit=20000,
        max_output_tokens=1024,
    ),
    "strict-private-key": VirtualKeyPolicy(
        key="strict-private-key",
        tenant_id="strict-private",
        allowed_aliases=["BastionMux/private"],
        allow_cloud=False,
        rpm_limit=20,
        tpm_limit=12000,
        max_output_tokens=512,
    ),
    "guest-demo-key": VirtualKeyPolicy(
        key="guest-demo-key",
        tenant_id="guest-demo",
        allowed_aliases=["BastionMux/auto", "BastionMux/private"],
        allow_cloud=False,
        rpm_limit=10,
        tpm_limit=5000,
        max_output_tokens=256,
    ),
}


def resolve_key_and_alias(
    api_key: Optional[str],
    requested_alias: str = "BastionMux/auto",
) -> Tuple[Optional[VirtualKeyPolicy], Optional[str], Optional[str]]:
    """
    Validate a virtual API key and requested alias.
    Returns (policy, resolved_alias, error_message).
    """
    key = api_key or "dev-student-key"
    policy = VIRTUAL_KEYS.get(key)
    if policy is None:
        return None, None, f"Invalid X-BastionMux-Key: '{key}'"

    if requested_alias not in MODEL_ALIASES:
        return None, None, f"Unknown model alias: '{requested_alias}'"

    if requested_alias not in policy.allowed_aliases:
        return None, None, (
            f"Key '{key}' (tenant={policy.tenant_id}) is not permitted to use alias '{requested_alias}'"
        )

    return policy, requested_alias, None

