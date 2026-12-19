"""Owner PIN hashing (pure, no I/O; CONTRACT FILE). Never log, echo or return a PIN (ARCHITECTURE 4.4, P-8)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets

from oneshelf.settings import defaults

_DIGIT_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_PIN_RE = re.compile(r"^[0-9]{%d,%d}$" % (defaults.PIN_MIN_DIGITS, defaults.PIN_MAX_DIGITS))


def normalize_pin(raw: str) -> str:
    """Arabic-Indic / Persian digits -> ASCII; must be 4-8 digits. The error never contains the value."""
    s = raw.translate(_DIGIT_MAP)
    if not _PIN_RE.fullmatch(s):
        raise ValueError(f"PIN must be {defaults.PIN_MIN_DIGITS}-{defaults.PIN_MAX_DIGITS} digits")
    return s


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _derive(pin: str, salt: bytes, log2_n: int, r: int, p: int, dklen: int) -> bytes:
    return hashlib.scrypt(
        pin.encode(), salt=salt, n=1 << log2_n, r=r, p=p, dklen=dklen, maxmem=defaults.PIN_SCRYPT_MAXMEM
    )


def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(defaults.PIN_SALT_BYTES)
    log2_n, r, p = defaults.PIN_SCRYPT_LOG2_N, defaults.PIN_SCRYPT_R, defaults.PIN_SCRYPT_P
    digest = _derive(pin, salt, log2_n, r, p, defaults.PIN_SCRYPT_DKLEN)
    return f"scrypt${log2_n}${r}${p}${_b64(salt)}${_b64(digest)}"


def _parse(stored: str) -> tuple[int, int, int, bytes, bytes] | None:
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return None
    try:
        log2_n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        return log2_n, r, p, _unb64(parts[4]), _unb64(parts[5])
    except ValueError:
        return None


def verify_pin(pin: str, stored: str) -> bool:
    parsed = _parse(stored)
    if parsed is None:
        return False
    log2_n, r, p, salt, want = parsed
    try:
        got = _derive(pin, salt, log2_n, r, p, len(want))
    except ValueError:
        return False
    return hmac.compare_digest(got, want)


def needs_rehash(stored: str) -> bool:
    parsed = _parse(stored)
    if parsed is None:
        return True
    log2_n, r, p, _, digest = parsed
    return (log2_n, r, p, len(digest)) != (
        defaults.PIN_SCRYPT_LOG2_N,
        defaults.PIN_SCRYPT_R,
        defaults.PIN_SCRYPT_P,
        defaults.PIN_SCRYPT_DKLEN,
    )
