"""Hard-coded secret detection. Only well-known token shapes and secret-looking field names."""

from __future__ import annotations

import re

# (label, pattern). Shapes are public formats of each vendor's tokens.
TOKEN_PATTERNS: list[tuple[str, re.Pattern]] = [(label, re.compile(p)) for label, p in [
    ("OpenAI-style API key", r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}"),
    ("Anthropic API key", r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}"),
    ("AWS access key id", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("Slack webhook URL", r"hooks\.slack\.com/services/T[A-Za-z0-9]+/B[A-Za-z0-9]+/[A-Za-z0-9]{20,}"),
    ("Stripe secret key", r"\b[rs]k_(?:live|test)_[A-Za-z0-9]{20,}"),
    ("SendGrid API key", r"\bSG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}"),
    ("Telegram bot token", r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    ("JSON Web Token", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("private key block", r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
    ("npm token", r"\bnpm_[A-Za-z0-9]{36}\b"),
    ("URL with password", r"\b[a-z][a-z0-9+.-]*://[^\s/:@=]+:[^\s/@={]{3,}@[^\s/]+"),
]]
BEARER = re.compile(r"\bBearer\s+([A-Za-z0-9._~+/=-]{16,})")

SECRET_NAME = re.compile(r"(?:^|[-_ .])(?:api[-_ ]?key|apikey|x[-_]api[-_]key|authorization|auth[-_]?token|access[-_]?token|"
                         r"refresh[-_]?token|client[-_]?secret|secret|password|passwd|token|private[-_]?key)(?:$|[-_ .])", re.I)
# Parameter names that hold a secret directly in node parameters.
DIRECT_NAMES = {"apikey", "api_key", "password", "token", "accesstoken", "access_token", "secret", "clientsecret", "client_secret", "authtoken", "bearertoken"}
PLACEHOLDER = re.compile(r"your|<[^>]*>|x{4,}|\*{3,}|example|changeme|change_me|replace|placeholder|todo|insert|dummy|sample|fake|"
                         r"here\b|^\s*$|^[{}\s.]+$|\{\{|enter[-_ ]|(?-i:^(?:Bearer\s+)?[A-Z0-9]+(?:_[A-Z0-9]+)+$)", re.I)


def mask(value: str) -> str:
    v = value.strip()
    return v[:4] + "***" if len(v) > 8 else "***"


def mask_value(value: str) -> str:
    """Mask a header value but keep an auth scheme word ("Bearer abcd***")."""
    v = value.strip()
    m = re.match(r"(Bearer|Basic|Token|Key|Bot)\s+(\S+)$", v, re.I)
    return f"{m.group(1)} {mask(m.group(2))}" if m else mask(v)


def is_placeholder(value: str) -> bool:
    return bool(PLACEHOLDER.search(value))


def find_in_text(text: str) -> list[tuple[str, str]]:
    """Known token shapes inside free text: [(label, masked match)]."""
    out = []
    for label, rx in TOKEN_PATTERNS:
        for m in rx.finditer(text):
            frag = m.group(0)
            if label == "URL with password":
                password = frag.split("://", 1)[1].split("@", 1)[0].split(":", 1)[1]
                if is_placeholder(password) or password.lower() in {"password", "pass", "secret", "user", "username"}:
                    continue
                frag = frag.split("://", 1)[0] + "://***"
            out.append((label, mask(frag) if label != "URL with password" else frag))
    for m in BEARER.finditer(text):
        if not is_placeholder(m.group(1)):
            out.append(("Bearer token", "Bearer " + mask(m.group(1))))
    return out


def plausible_secret(value: str) -> bool:
    """A literal that could be a real secret: not an expression, not a placeholder, long enough."""
    lit = value.strip()
    if not lit or lit.startswith("=") or is_placeholder(lit):
        return False
    m = re.match(r"(?:Bearer|Basic|Token|Key|Bot)\s+(\S+)$", lit, re.I)
    rest = m.group(1) if m else lit
    return len(rest) >= 8 and rest[0] not in "$[{<(%@"
