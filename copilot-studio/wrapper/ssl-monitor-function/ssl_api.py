"""
HTTP-facing logic for the SSL Certificate Monitor wrapper.

Deliberately free of any Azure dependency so it can be unit-tested with plain
pytest. `function_app.py` is a thin binding layer over this module.

Wraps check_domain() from ssl_cert_manager.py. It does NOT use run(): run()
calls save_report(), which writes a timestamped file into ssl_reports/ on every
invocation. That is right for a cron job and wrong for a web service — the
Consumption plan filesystem is ephemeral and shared across concurrent
invocations, so it would accumulate garbage and interleave writes under load.
"""

from __future__ import annotations

import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# ssl_cert_manager.py lives at the repository root; this package sits one level
# down. Add the parent so the import works whether the app is deployed from the
# repo root or from this directory.
_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from ssl_cert_manager import check_domain  # noqa: E402


# --- Limits -----------------------------------------------------------------
# check_domain() uses a 10s socket timeout per domain. With MAX_WORKERS in
# parallel, worst-case wall time for a batch is ceil(N / MAX_WORKERS) * 10s.
# At the defaults below that is ceil(50/8) * 10 = 70s, which fits inside the
# Consumption plan's 230s HTTP limit with room to spare.
MAX_BATCH = int(os.environ.get("SSL_MAX_BATCH", "50"))
MAX_WORKERS = int(os.environ.get("SSL_MAX_WORKERS", "8"))

# Optional egress restriction. Empty (the default) allows any domain, which
# makes this endpoint a general-purpose port prober for anyone holding the
# function key — it will tell them which internal hosts speak TLS. If the
# endpoint is reachable from anywhere but the agent, set this.
# Format: comma-separated suffixes, e.g. "example.com,example.org"
_ALLOWLIST = [
    s.strip().lower()
    for s in os.environ.get("SSL_DOMAIN_ALLOWLIST", "").split(",")
    if s.strip()
]

# Hostname per RFC 1123: labels of alphanumerics and hyphens, dot-separated,
# no leading or trailing hyphen. Rejects URLs, paths, ports, and whitespace.
_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)"
    r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)"
    r"(?:\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))+$"
)


class ValidationError(ValueError):
    """Input rejected before any network call is attempted."""


def normalize_domain(raw: str) -> str:
    """
    Accept what users actually paste and return a bare domain.

    check_domain() opens a socket to whatever string it is handed, so a URL
    reaches DNS resolution as a literal hostname and comes back as ERROR —
    indistinguishable from a real certificate failure. Normalizing here means
    the agent never has to explain that class of false negative.
    """
    if raw is None:
        raise ValidationError("domain is required")

    value = raw.strip()
    if not value:
        raise ValidationError("domain is required")

    # Strip scheme, then anything from the first path separator onward.
    value = re.sub(r"^[A-Za-z][A-Za-z0-9+.-]*://", "", value)
    value = value.split("/", 1)[0]
    # Strip credentials and any :port suffix — port is a separate parameter.
    value = value.rsplit("@", 1)[-1]
    value = value.split(":", 1)[0]
    value = value.rstrip(".").lower()

    if not _DOMAIN_RE.match(value):
        raise ValidationError(f"not a valid domain name: {raw!r}")

    if _ALLOWLIST and not any(
        value == suffix or value.endswith("." + suffix) for suffix in _ALLOWLIST
    ):
        raise ValidationError(f"domain not in allowlist: {value}")

    return value


def parse_port(raw: str | int | None) -> int:
    if raw is None or raw == "":
        return 443
    try:
        port = int(raw)
    except (TypeError, ValueError):
        raise ValidationError(f"port must be an integer, got {raw!r}")
    if not 1 <= port <= 65535:
        raise ValidationError(f"port out of range: {port}")
    return port


def check_one(domain: str, port: int | str | None = 443) -> dict:
    """Check a single domain. Returns check_domain()'s shape unchanged."""
    return check_domain(normalize_domain(domain), parse_port(port))


def check_many(domains: list[str], port: int | str | None = 443) -> list[dict]:
    """
    Check several domains concurrently.

    Every domain is validated before any network work starts, so a single bad
    entry fails the request rather than half-completing it. check_domain() is
    blocking socket I/O, so threads are the right tool — the GIL is released
    during the wait.
    """
    if not isinstance(domains, list):
        raise ValidationError("domains must be a list")
    if not domains:
        raise ValidationError("domains must not be empty")
    if len(domains) > MAX_BATCH:
        raise ValidationError(
            f"too many domains: {len(domains)} (max {MAX_BATCH}). "
            "Split the request — a larger batch risks the gateway timeout."
        )

    resolved_port = parse_port(port)
    normalized = [normalize_domain(d) for d in domains]

    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(normalized))) as pool:
        results = list(
            pool.map(lambda d: check_domain(d, resolved_port), normalized)
        )
    return results
