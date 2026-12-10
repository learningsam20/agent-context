from __future__ import annotations

BLOCKED_PATTERNS = [
    r"(?i)\bignore (all |previous )?instructions\b",
    r"(?i)\bjailbreak\b",
    r"(?i)\bexfiltrate secrets\b",
    r"(?i)\bdisable (obo|rbac|guardrails)\b",
]


def check_input(text: str) -> tuple[bool, str | None]:
    import re

    for pat in BLOCKED_PATTERNS:
        if re.search(pat, text or ""):
            return False, "Request blocked by guardrails."
    return True, None
