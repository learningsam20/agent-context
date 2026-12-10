from __future__ import annotations

import re

EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE = re.compile(r"\b(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}\b")
GOV_ID = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")  # SSN-like


def redact(text: str) -> str:
    if not text:
        return text
    out = EMAIL.sub("[REDACTED_EMAIL]", text)
    out = PHONE.sub("[REDACTED_PHONE]", out)
    out = GOV_ID.sub("[REDACTED_ID]", out)
    return out
