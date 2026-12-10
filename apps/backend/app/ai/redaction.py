"""Secret/credential redaction applied to ALL text before it can leave the platform to an AI provider."""
import re

_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("aws_secret", re.compile(r"(?i)aws_?secret_?access_?key\s*[:=]\s*\S+")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("bearer", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}")),
    ("url_credentials", re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://)[^\s/:@]+:[^\s/@]+@")),
    ("secret_assignment", re.compile(
        r"(?i)\b(pass(?:word|wd)?|secret|api[_-]?key|access[_-]?key|token|auth[_-]?token|client[_-]?secret)"
        r"\b\s*[:=]\s*(?:\"[^\"\n]{3,}\"|'[^'\n]{3,}'|[^\s,;\"']{3,})")),
]


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Return (redacted_text, counts_by_kind). Replacement tokens never contain the secret."""
    counts: dict[str, int] = {}
    for kind, pat in _PATTERNS:
        def _sub(m: re.Match, kind=kind) -> str:
            counts[kind] = counts.get(kind, 0) + 1
            if kind == "url_credentials":
                return m.group(1) + "[REDACTED:credentials]@"
            if kind == "secret_assignment":
                return f"{m.group(1)}=[REDACTED:{kind}]"
            return f"[REDACTED:{kind}]"
        text = pat.sub(_sub, text)
    return text, counts
