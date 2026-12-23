from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlparse
from typing import Optional, Tuple

CIN_REGEX = re.compile(r"^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$")
GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$")

GST_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

FREE_EMAIL_PROVIDERS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "ymail.com",
    "outlook.com", "hotmail.com", "live.com", "msn.com", "icloud.com",
    "me.com", "proton.me", "protonmail.com", "aol.com", "zoho.com",
    "rediffmail.com", "gmx.com", "mail.com", "yandex.com",
}

URL_SHORTENERS = {
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd",
    "buff.ly", "rebrand.ly", "cutt.ly", "rb.gy", "shorturl.at",
}


def validate_cin(cin: Optional[str]) -> Tuple[bool, str]:
    if not cin:
        return False, "No CIN provided"
    cleaned = cin.strip().upper()
    if not CIN_REGEX.match(cleaned):
        return False, f"CIN '{cleaned}' does not match India MCA 21-character format ([L|U] + 5 digits + 2 state letters + 4 year digits + 3 type letters + 6 digits)"
    state_code = cleaned[6:8]
    year = int(cleaned[8:12])
    if year < 1850 or year > 2030:
        return False, f"CIN '{cleaned}' contains implausible incorporation year {year}"
    return True, f"Valid CIN structural format (State: {state_code}, Year: {year})"


def validate_gstin(gstin: Optional[str]) -> Tuple[bool, str]:
    if not gstin:
        return False, "No GSTIN provided"
    cleaned = gstin.strip().upper()
    if not GSTIN_REGEX.match(cleaned):
        return False, f"GSTIN '{cleaned}' does not match 15-character GSTIN format"
    state_code = int(cleaned[:2])
    if state_code < 1 or state_code > 38:
        return False, f"GSTIN '{cleaned}' has invalid Indian state code {state_code:02d}"
    # Verify GSTIN Luhn mod-36 check digit
    total = 0
    for idx, ch in enumerate(cleaned[:14]):
        code_point = GST_CHARSET.index(ch)
        factor = 1 if idx % 2 == 0 else 2
        product = code_point * factor
        quotient, remainder = divmod(product, 36)
        total += quotient + remainder
    check_code_point = (36 - (total % 36)) % 36
    expected_check = GST_CHARSET[check_code_point]
    if cleaned[14] != expected_check:
        return False, f"GSTIN '{cleaned}' failed check-digit validation (expected '{expected_check}', got '{cleaned[14]}')"
    return True, f"Valid 15-character GSTIN with verified check digit (State code {state_code:02d})"


def validate_email_syntax(email: Optional[str]) -> Tuple[bool, str]:
    if not email:
        return False, "No email provided"
    cleaned = email.strip()
    if not EMAIL_REGEX.match(cleaned):
        return False, f"'{cleaned}' is not a valid email address"
    return True, "Valid RFC-like email syntax"


def is_safe_public_url(url: str) -> Tuple[bool, str]:
    """SSRF protection: allows only http/https public hosts and blocks private/loopback/link-local IPs."""
    candidate = url.strip()
    if candidate.lower().startswith("www."):
        candidate = f"https://{candidate}"
    try:
        parsed = urlparse(candidate)
    except Exception:
        return False, "Malformed URL"

    if parsed.scheme not in {"http", "https"}:
        return False, f"Unsupported scheme '{parsed.scheme}'"

    hostname = parsed.hostname
    if not hostname:
        return False, "Missing hostname"

    lowered = hostname.lower()
    if lowered in {"localhost", "127.0.0.1", "::1", "0.0.0.0"} or lowered.endswith(".local") or lowered.endswith(".internal"):
        return False, f"Blocked local/internal host '{hostname}'"

    try:
        ip_obj = ipaddress.ip_address(hostname)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
            return False, f"Blocked non-public IP address '{hostname}'"
        return True, "Safe public IP"
    except ValueError:
        pass

    try:
        addr_info = socket.getaddrinfo(hostname, None)
        for item in addr_info:
            ip_str = item[4][0]
            ip_obj = ipaddress.ip_address(ip_str)
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
                return False, f"Hostname '{hostname}' resolved to restricted IP '{ip_str}'"
    except socket.gaierror:
        # DNS resolution failure will be surfaced cleanly by website/domain verification
        return True, "Hostname format valid (DNS unresolved yet)"

    return True, "Safe public hostname"


def normalize_domain(url_or_domain: Optional[str]) -> Optional[str]:
    if not url_or_domain:
        return None
    raw = url_or_domain.strip().lower()
    if not raw:
        return None
    if "@" in raw and "://" not in raw:
        raw = raw.split("@", 1)[1]
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host or None
