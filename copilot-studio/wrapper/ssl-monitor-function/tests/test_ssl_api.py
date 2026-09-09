"""
Unit tests for the wrapper's request handling.

check_domain() is patched throughout — these tests cover parsing, validation,
and concurrency, not TLS. A test that opens real sockets is a test that fails
on a plane.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ssl_api  # noqa: E402
from ssl_api import ValidationError, check_many, check_one, normalize_domain, parse_port  # noqa: E402


# --- normalize_domain -------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("example.com", "example.com"),
    ("  example.com  ", "example.com"),
    ("EXAMPLE.COM", "example.com"),
    ("https://example.com", "example.com"),
    ("http://example.com", "example.com"),
    ("https://example.com/login?next=/x", "example.com"),
    ("https://example.com:8443/path", "example.com"),
    ("user:pw@example.com", "example.com"),
    ("example.com.", "example.com"),
    ("portal.eu.example.com", "portal.eu.example.com"),
    ("xn--80ak6aa92e.com", "xn--80ak6aa92e.com"),
])
def test_normalize_accepts(raw, expected):
    assert normalize_domain(raw) == expected


@pytest.mark.parametrize("raw", [
    "", "   ", None,
    "not a domain",
    "localhost",          # single label, no dot
    "-leading.example.com",
    "trailing-.example.com",
    "exa mple.com",
    "example..com",
    "a" * 64 + ".com",    # label over 63 chars
    ("a." * 130) + "com",  # over 253 chars total
])
def test_normalize_rejects(raw):
    with pytest.raises(ValidationError):
        normalize_domain(raw)


def test_allowlist_blocks_outside_domains(monkeypatch):
    monkeypatch.setattr(ssl_api, "_ALLOWLIST", ["example.com"])
    assert normalize_domain("portal.example.com") == "portal.example.com"
    assert normalize_domain("example.com") == "example.com"
    with pytest.raises(ValidationError, match="allowlist"):
        normalize_domain("evil.test")
    # Suffix match must not be a bare substring match.
    with pytest.raises(ValidationError, match="allowlist"):
        normalize_domain("notexample.com")


# --- parse_port -------------------------------------------------------------

def test_port_defaults_to_443():
    assert parse_port(None) == 443
    assert parse_port("") == 443


def test_port_accepts_valid():
    assert parse_port("8443") == 8443
    assert parse_port(443) == 443


@pytest.mark.parametrize("bad", ["abc", "0", "65536", "-1"])
def test_port_rejects_invalid(bad):
    with pytest.raises(ValidationError):
        parse_port(bad)


# --- check_one --------------------------------------------------------------

def _fake_result(domain, port=443):
    return {
        "domain": domain, "status": "OK", "days_left": 90,
        "expiry": "2026-12-01", "message": f"OK — {domain}",
    }


def test_check_one_normalizes_before_calling():
    with patch.object(ssl_api, "check_domain", side_effect=_fake_result) as m:
        result = check_one("https://Example.COM/login")
    m.assert_called_once_with("example.com", 443)
    assert result["status"] == "OK"


def test_check_one_passes_port_through():
    with patch.object(ssl_api, "check_domain", side_effect=_fake_result) as m:
        check_one("example.com", "8443")
    m.assert_called_once_with("example.com", 8443)


def test_check_one_returns_error_shape_untouched():
    """The ERROR shape must reach the agent unmodified — it branches on it."""
    err = {"domain": "example.com", "status": "ERROR", "days_left": None,
           "expiry": None, "message": "ERROR: example.com — could not retrieve certificate"}
    with patch.object(ssl_api, "check_domain", return_value=err):
        assert check_one("example.com") == err


# --- check_many -------------------------------------------------------------

def test_check_many_returns_input_order():
    """
    Order must match the request. Callers pair results with their own input
    list positionally, so a reordered response silently mislabels every row.
    """
    domains = [f"host{i}.example.com" for i in range(12)]
    with patch.object(ssl_api, "check_domain", side_effect=_fake_result):
        results = check_many(domains)
    assert [r["domain"] for r in results] == domains


def test_check_many_rejects_oversized_batch(monkeypatch):
    monkeypatch.setattr(ssl_api, "MAX_BATCH", 3)
    with pytest.raises(ValidationError, match="too many domains"):
        check_many(["a.example.com"] * 4)


def test_check_many_rejects_empty_and_non_list():
    with pytest.raises(ValidationError):
        check_many([])
    with pytest.raises(ValidationError):
        check_many("example.com")


def test_check_many_validates_all_before_any_network_call():
    """
    One bad entry must fail the whole request before any socket opens.
    A half-completed batch is worse than a rejected one: the caller cannot
    tell which domains were actually checked.
    """
    with patch.object(ssl_api, "check_domain", side_effect=_fake_result) as m:
        with pytest.raises(ValidationError):
            check_many(["good.example.com", "not a domain", "also.example.com"])
    m.assert_not_called()
