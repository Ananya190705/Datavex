import re

SECRET_PATTERNS: list[tuple[re.Pattern, str]] = [
    # OpenAI / Anthropic / Google AI / GitHub / Slack style tokens
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{16,})\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(AIza[0-9A-Za-z\-_]{20,})\b"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9_]{20,})\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\b(xox[baprs]-[A-Za-z0-9-]{10,})\b"), "[REDACTED_SLACK_TOKEN]"),
    # Bearer tokens & basic auth URLs
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/=]{12,}", re.IGNORECASE), r"\1[REDACTED_BEARER_TOKEN]"),
    (re.compile(r"(https?://)([^:\s/@]+):([^@\s/]+)@"), r"\1\2:[REDACTED_PASSWORD]@"),
    # Key/password/secret assignments in code or config
    (
        re.compile(
            r"""(?i)\b(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|pwd|private[_-]?key)\b\s*[:=]\s*(['"`])([^'"`\r\n]{4,})\2"""
        ),
        r"\1=\2[REDACTED_SECRET]\2",
    ),
]


def redact_secrets(text: str) -> str:
    redacted = text
    for pattern, replacement in SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted