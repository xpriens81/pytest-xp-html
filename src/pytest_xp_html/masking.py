"""Best-effort masking of secrets before anything is written to a report."""
import os
import re
from typing import Iterable

MASK = "****"
_NAMES = r"(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|authorization|cookie|credential)"
_SENSITIVE = re.compile(_NAMES, re.I)

_PATTERNS = (
    # Authorization headers
    (re.compile(r"\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}", re.I), r"\1 " + MASK),
    # user:password@host
    (re.compile(r"(://)[^/\s:@]+:[^/\s@]+@"), r"\1" + MASK + "@"),
    # password=..., "api_key": "...", ?access_token=...
    (re.compile(r"([\w-]*" + _NAMES + r"""[\w-]*["']?\s*[:=]\s*)("[^"]*"|'[^']*'|[^\s,;&"'})<]+)""", re.I),
     r"\1" + MASK),
    # signed URL parameters
    (re.compile(r"([?&](?:key|sig|signature|auth|code)=)[^&\s#]+", re.I), r"\1" + MASK),
    # JWTs and common token prefixes
    (re.compile(r"\b(?:eyJ[\w-]+\.[\w-]+\.[\w-]+|gh[pousr]_\w{20,}|pypi-[\w-]{20,}|AKIA[A-Z0-9]{16})"), MASK),
)


def is_sensitive(name: object) -> bool:
    return bool(_SENSITIVE.search(str(name)))


def env_secrets() -> set:
    """Values of environment variables whose names look secret."""
    secrets = {v for k, v in os.environ.items() if is_sensitive(k) and len(v) >= 6}
    # Mask a short SMTP password too.
    password = os.environ.get("XP_SMTP_PASSWORD", "")
    if len(password) >= 3:
        secrets.add(password)
    return secrets


def mask_text(text: str, secrets: Iterable[str] = ()) -> str:
    # Longest first, so a secret containing another is fully replaced.
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, MASK)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text
